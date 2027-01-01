from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .usage import UsageBudgetError, UsageTracker

PROVIDERS: dict[str, dict[str, str]] = {
    "openrouter": {
        "label": "OpenRouter",
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "key_env": "OPENROUTER_API_KEY",
        "default_model": "google/gemma-4-31b-it:free",
    },
    "alibaba": {
        "label": "Alibaba Qwen",
        "url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions",
        "key_env": "ALIBABA_API_KEY",
        "default_model": "qwen-plus",
    },
    "groq": {
        "label": "Groq",
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "key_env": "GROQ_API_KEY",
        "default_model": "llama-3.3-70b-versatile",
    },
    "gemini": {
        "label": "Google Gemini",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "key_env": "GEMINI_API_KEY",
        "default_model": "gemini-3.5-flash-lite",
    },
    "deepseek": {
        "label": "DeepSeek",
        "url": "https://api.deepseek.com/chat/completions",
        "key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-flash",
    },
    "ajax": {
        "label": "Ajax (local)",
        "url": "http://127.0.0.1:8000/v1/chat/completions",
        "key_env": "AJAX_API_KEY",
        "default_model": "ajax",
    },
}


class ProviderError(RuntimeError):
    pass


def load_env_file(root: Path) -> None:
    path = Path(root) / ".env"
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class ModelAssignments:
    """Local provider configuration; API keys are never written to this file."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.path = self.root / "agent_manager_data" / "model_assignments.json"

    def load(self) -> dict[str, Any]:
        default = {"default": {}, "departments": {}, "employees": {}}
        if not self.path.is_file():
            return default
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("configuration root must be an object")
            for key in default:
                if not isinstance(value.get(key, {}), dict):
                    raise ValueError(f"{key} must be an object")
                default[key] = value.get(key, {})
            return default
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise ProviderError(f"Cannot read model assignments: {exc}") from exc

    def save(self, value: dict[str, Any]) -> None:
        normalized = {"default": {}, "departments": {}, "employees": {}}
        for key in normalized:
            part = value.get(key, {})
            if not isinstance(part, dict):
                raise ProviderError(f"{key} must be an object")
            normalized[key] = part
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def resolve(self, employee_id: str | None = None, department: str | None = None) -> dict[str, str]:
        data = self.load()
        config = dict(data["default"])
        if department:
            config.update(data["departments"].get(department, {}))
        if employee_id:
            config.update(data["employees"].get(employee_id, {}))
        provider = config.get("provider", "openrouter")
        if provider not in PROVIDERS:
            raise ProviderError(f"Unsupported provider: {provider}")
        model = str(config.get("model") or PROVIDERS[provider]["default_model"]).strip()
        if not model or len(model) > 160:
            raise ProviderError("Model identifier must contain 1-160 characters.")
        return {"provider": provider, "model": model}

    def assign_default(self, provider: str, model: str) -> None:
        self._validate(provider, model)
        data = self.load()
        data["default"] = {"provider": provider, "model": model}
        self.save(data)

    def assign_department(self, department: str, provider: str, model: str) -> None:
        self._validate(provider, model)
        if not department.strip():
            raise ProviderError("Department cannot be empty.")
        data = self.load()
        data["departments"][department] = {"provider": provider, "model": model}
        self.save(data)

    def assign_employee(self, employee_id: str, provider: str, model: str) -> None:
        self._validate(provider, model)
        if not employee_id.strip():
            raise ProviderError("Agent ID cannot be empty.")
        data = self.load()
        data["employees"][employee_id] = {"provider": provider, "model": model}
        self.save(data)

    def clear_department(self, department: str) -> None:
        data = self.load()
        data["departments"].pop(department, None)
        self.save(data)

    def clear_employee(self, employee_id: str) -> None:
        data = self.load()
        data["employees"].pop(employee_id, None)
        self.save(data)

    @staticmethod
    def _validate(provider: str, model: str) -> None:
        if provider not in PROVIDERS:
            raise ProviderError(f"Unsupported provider: {provider}")
        if not model.strip() or len(model.strip()) > 160:
            raise ProviderError("Model identifier must contain 1-160 characters.")


class ChatCompletionClient:
    def __init__(self, root: Path, assignments: ModelAssignments):
        self.root = Path(root).resolve()
        self.assignments = assignments
        self.usage = UsageTracker(self.root)

    def complete(
        self,
        messages: list[dict[str, str]],
        employee_id: str | None = None,
        department: str | None = None,
        timeout: int = 120,
        max_tokens: int | None = None,
    ) -> tuple[str, str]:
        load_env_file(self.root)
        config = self.assignments.resolve(employee_id, department)
        provider = PROVIDERS[config["provider"]]
        api_key = os.getenv(provider["key_env"], "").strip()
        if config["provider"] == "ajax":
            endpoint = os.getenv("AJAX_BASE_URL", provider["url"]).strip()
            if not endpoint.startswith(("http://", "https://")):
                raise ProviderError("AJAX_BASE_URL must be an HTTP(S) URL.")
            provider = {**provider, "url": endpoint}
        elif not api_key:
            raise ProviderError(f"Missing {provider['key_env']}. Add the key to the local .env file.")
        if max_tokens is None:
            try:
                max_tokens = int(os.getenv("AI_MAX_OUTPUT_TOKENS", "1800"))
            except ValueError as exc:
                raise ProviderError("AI_MAX_OUTPUT_TOKENS must be an integer.") from exc
        if not 64 <= max_tokens <= 32768:
            raise ProviderError("max_tokens must be between 64 and 32768.")
        try:
            self.usage.check_budget(config["provider"], config["model"], messages, max_tokens)
        except UsageBudgetError as exc:
            raise ProviderError(str(exc)) from exc

        payload = json.dumps({
            "model": config["model"],
            "messages": messages,
            "temperature": 0.8,
            "max_tokens": max_tokens,
        }).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "AI-Society-Agent-Manager-v2",
        }
        if config["provider"] == "openrouter":
            headers["X-Title"] = "AI Society Agent Manager"
        request = urllib.request.Request(provider["url"], data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise ProviderError(f'{provider["label"]} HTTP {exc.code}: {details[:1000]}') from exc
        except urllib.error.URLError as exc:
            raise ProviderError(f'Connection to {provider["label"]} failed: {exc.reason}') from exc
        except (TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError(f'{provider["label"]}: timeout or invalid JSON response.') from exc
        self.usage.record(config["provider"], result.get("model", config["model"]), employee_id, result.get("usage"), messages)
        try:
            answer = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f'{provider["label"]} returned an unexpected response structure.') from exc
        if isinstance(answer, list):
            answer = "".join(part.get("text", "") for part in answer if isinstance(part, dict))
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError(f'{provider["label"]} returned an empty answer.')
        return answer.strip(), f'{provider["label"]} / {result.get("model", config["model"])}'
