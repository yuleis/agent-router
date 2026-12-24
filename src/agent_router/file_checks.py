"""Bounded in-memory comparison of explicitly named project files."""

from hashlib import sha256
from pathlib import Path
import stat


def fingerprint(root: Path, name: str) -> str:
    path = Path(name)
    if (not path.parts or path.anchor or ".." in path.parts or ":" in name
            or any(c in name for c in "\r\n\x00") or path.is_reserved()
            or any(part.startswith(".") or part.lower() == "providers.json" for part in path.parts)):
        return "skipped"
    try:
        target = (root / path).resolve()
        if not target.is_relative_to(root) or target != root / path:
            return "skipped"
        info = target.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 2_000_000:
            return "skipped"
        with target.open("rb") as stream:
            data = stream.read(2_000_001)
        return sha256(data).hexdigest() if len(data) <= 2_000_000 else "skipped"
    except FileNotFoundError:
        return "missing"
    except (OSError, RuntimeError, ValueError):
        return "skipped"


def compare(root: Path, before: dict[str, str]) -> dict[str, str]:
    return compare_snapshots(before, {name: fingerprint(root, name) for name in before})


def compare_snapshots(before: dict[str, str], after: dict[str, str]) -> dict[str, str]:
    checks = {}
    for name, old in before.items():
        new = after[name]
        if "skipped" in (old, new):
            status = "skipped"
        elif new == old:
            status = "missing" if old == "missing" else "unchanged"
        elif new == "missing":
            status = "deleted"
        elif old == "missing":
            status = "created"
        else:
            status = "modified"
        checks[name] = status
    return checks
