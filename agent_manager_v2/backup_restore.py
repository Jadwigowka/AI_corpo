from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Mapping


class BackupError(ValueError):
    pass


def _safe_relative_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or not value or "\\" in value or any(part in ("", ".", "..") for part in value.split("/")):
        raise BackupError(f"Unsafe backup path: {value!r}.")
    return path


def build_backup_bundle(files: Mapping[str, str], commit_sha: str) -> bytes:
    if len(commit_sha) != 40 or any(char not in "0123456789abcdef" for char in commit_sha):
        raise BackupError("A full Git commit SHA is required.")
    entries = {}
    for path, content in sorted(files.items()):
        _safe_relative_path(path)
        if not isinstance(content, str):
            raise BackupError("Backup supports UTF-8 text files only.")
        entries[path] = {
            "content": content,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }
    payload = {"format": "AI_CORPO_BACKUP_V1", "commit_sha": commit_sha, "files": entries}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_backup_bundle(bundle: bytes) -> dict:
    try:
        payload = json.loads(bundle.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError("Backup is not valid UTF-8 JSON.") from exc
    if not isinstance(payload, dict):
        raise BackupError("Backup root must be a JSON object.")
    if payload.get("format") != "AI_CORPO_BACKUP_V1":
        raise BackupError("Unsupported backup format.")
    commit_sha = payload.get("commit_sha")
    if (
        not isinstance(commit_sha, str)
        or len(commit_sha) != 40
        or any(char not in "0123456789abcdef" for char in commit_sha)
    ):
        raise BackupError("Backup manifest must contain a full lowercase Git commit SHA.")
    if not isinstance(payload.get("files"), dict):
        raise BackupError("Backup file manifest is missing.")
    _safe_relative_path("manifest.json")
    for path, entry in payload["files"].items():
        _safe_relative_path(path)
        if not isinstance(entry, dict) or not isinstance(entry.get("content"), str):
            raise BackupError(f"Invalid backup entry for {path!r}.")
        expected = entry.get("sha256")
        if (
            not isinstance(expected, str)
            or len(expected) != 64
            or any(char not in "0123456789abcdef" for char in expected)
        ):
            raise BackupError(f"Invalid checksum for {path!r}.")
        actual = hashlib.sha256(entry["content"].encode("utf-8")).hexdigest()
        if actual != expected:
            raise BackupError(f"Checksum mismatch for {path!r}.")
    return payload


def restore_backup_bundle(bundle: bytes, destination: str | Path) -> tuple[str, ...]:
    payload = verify_backup_bundle(bundle)
    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise BackupError("Restore destination must be empty.")
    written = []
    for relative, entry in sorted(payload["files"].items()):
        safe = _safe_relative_path(relative)
        target = root.joinpath(safe)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(entry["content"], encoding="utf-8", newline="")
        written.append(relative)
    return tuple(written)
