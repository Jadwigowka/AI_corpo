from __future__ import annotations

import json
import math
import os
import threading
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

class UsageBudgetError(RuntimeError):
    pass

DEEPSEEK_PRICING = {
    "flash": {
        "off_peak": {"cache_hit": 0.003, "cache_miss": 0.15, "output": 0.60},
        "peak": {"cache_hit": 0.006, "cache_miss": 0.30, "output": 1.20},
    },
    "pro": {
        "off_peak": {"cache_hit": 0.022, "cache_miss": 0.66, "output": 1.98},
        "peak": {"cache_hit": 0.044, "cache_miss": 1.32, "output": 3.96},
    },
}
PRICE_REFERENCE_DATE = "2026-12-28"

def is_peak_utc(moment: datetime | None = None) -> bool:
    current = (moment or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return current.weekday() < 5 and (1 <= current.hour < 4 or 6 <= current.hour < 10)

def deepseek_cost_usd(
    model: str, cache_hit_tokens: int, cache_miss_tokens: int,
    output_tokens: int, moment: datetime | None = None,
) -> float:
    tier = "pro" if "pro" in model.lower() else "flash"
    period = "peak" if is_peak_utc(moment) else "off_peak"
    rates = DEEPSEEK_PRICING[tier][period]
    return (
        cache_hit_tokens * rates["cache_hit"]
        + cache_miss_tokens * rates["cache_miss"]
        + output_tokens * rates["output"]
    ) / 1_000_000

def estimate_prompt_tokens(messages: list[dict[str, str]]) -> int:
    text = "\n".join(str(item.get("content", "")) for item in messages)
    return max(1, math.ceil(len(text.encode("utf-8")) / 2.0) + 8 * len(messages))

def _integer(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0

class UsageTracker:
    """Local token/cost telemetry and an optional DeepSeek preflight budget guard."""
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.path = self.root / "agent_manager_data" / "usage" / "api_usage.jsonl"
        self._lock = threading.Lock()

    def _records(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        rows = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    rows.append(value)
        except OSError:
            return []
        return rows

    def _budget_value(self, name: str) -> float:
        try:
            value = float(os.getenv(name, "0").strip() or "0")
        except ValueError as exc:
            raise UsageBudgetError(f"{name} must be a non-negative USD amount.") from exc
        if not math.isfinite(value) or value < 0:
            raise UsageBudgetError(f"{name} must be a non-negative USD amount.")
        return value

    def check_budget(self, provider: str, model: str, messages: list[dict[str, str]], max_output_tokens: int) -> None:
        daily_limit = self._budget_value("AI_DAILY_BUDGET_USD")
        monthly_limit = self._budget_value("AI_MONTHLY_BUDGET_USD")
        if daily_limit == 0 and monthly_limit == 0:
            return
        if provider != "deepseek":
            raise UsageBudgetError(
                "A USD budget is enabled, but this provider has no configured local price table. "
                "Assign DeepSeek or disable the budget guard."
            )
        now = datetime.now(timezone.utc)
        projected_input = estimate_prompt_tokens(messages)
        projected_cost = deepseek_cost_usd(model, 0, projected_input, max_output_tokens, now)
        today = now.date().isoformat()
        month = now.strftime("%Y-%m")
        daily_spend = 0.0
        monthly_spend = 0.0
        for row in self._records():
            value = row.get("estimated_cost_usd")
            stamp = str(row.get("timestamp", ""))
            if not isinstance(value, (int, float)):
                continue
            if stamp[:10] == today:
                daily_spend += float(value)
            if stamp[:7] == month:
                monthly_spend += float(value)
        if daily_limit and daily_spend + projected_cost > daily_limit:
            raise UsageBudgetError(
                f"Daily DeepSeek budget would be exceeded: spent {daily_spend:.6f} USD, "
                f"next-call upper estimate {projected_cost:.6f} USD, limit {daily_limit:.6f} USD."
            )
        if monthly_limit and monthly_spend + projected_cost > monthly_limit:
            raise UsageBudgetError(
                f"Monthly DeepSeek budget would be exceeded: spent {monthly_spend:.6f} USD, "
                f"next-call upper estimate {projected_cost:.6f} USD, limit {monthly_limit:.6f} USD."
            )

    def record(
        self, provider: str, model: str, agent_id: str | None,
        usage: dict[str, Any] | None, messages: list[dict[str, str]],
        requested_at: datetime | None = None,
    ) -> dict[str, Any]:
        stats = usage if isinstance(usage, dict) else {}
        prompt_tokens = _integer(stats.get("prompt_tokens"))
        output_tokens = _integer(stats.get("completion_tokens"))
        cache_hit = _integer(stats.get("prompt_cache_hit_tokens"))
        cache_miss_raw = stats.get("prompt_cache_miss_tokens")
        cache_miss = _integer(cache_miss_raw) if cache_miss_raw is not None else max(0, prompt_tokens - cache_hit)
        if prompt_tokens == 0 and output_tokens == 0:
            prompt_tokens = estimate_prompt_tokens(messages)
            cache_miss = max(0, prompt_tokens - cache_hit)
        estimated_cost = (
            deepseek_cost_usd(model, cache_hit, cache_miss, output_tokens, requested_at)
            if provider == "deepseek" else None
        )
        entry = {
            "timestamp": (requested_at or datetime.now(timezone.utc)).isoformat(),
            "provider": provider, "model": model, "agent_id": agent_id or "",
            "input_tokens": prompt_tokens, "cache_hit_tokens": cache_hit,
            "cache_miss_tokens": cache_miss, "output_tokens": output_tokens,
            "estimated_cost_usd": round(estimated_cost, 10) if estimated_cost is not None else None,
            "price_reference_date": PRICE_REFERENCE_DATE if provider == "deepseek" else None,
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            encoded = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
            with self._lock:
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(encoded)
        except OSError:
            pass
        return entry

    def summary(self) -> dict[str, Any]:
        records = self._records()
        grouped: dict[str, dict[str, Any]] = defaultdict(lambda: {
            "calls": 0, "input_tokens": 0, "cache_hit_tokens": 0,
            "cache_miss_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0,
        })
        total = {
            "calls": 0, "input_tokens": 0, "cache_hit_tokens": 0,
            "cache_miss_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0,
        }
        for row in records:
            key = f"{row.get('provider', 'unknown')}/{row.get('model', 'unknown')}"
            bucket = grouped[key]
            for field in ("calls", "input_tokens", "cache_hit_tokens", "cache_miss_tokens", "output_tokens"):
                amount = 1 if field == "calls" else _integer(row.get(field))
                bucket[field] += amount
                total[field] += amount
            cost = row.get("estimated_cost_usd")
            if isinstance(cost, (int, float)):
                bucket["estimated_cost_usd"] += float(cost)
                total["estimated_cost_usd"] += float(cost)
        for bucket in grouped.values():
            bucket["estimated_cost_usd"] = round(bucket["estimated_cost_usd"], 8)
        total["estimated_cost_usd"] = round(total["estimated_cost_usd"], 8)
        hits = total["cache_hit_tokens"]
        cached_tokens = hits + total["cache_miss_tokens"]
        return {
            "records": len(records), "totals": total,
            "cache_hit_ratio": round(hits / cached_tokens, 4) if cached_tokens else None,
            "by_provider_model": dict(grouped),
            "note": "DeepSeek cost is estimated from API usage and the locally versioned price table. Other providers are token-counted but have no local price estimate.",
        }
