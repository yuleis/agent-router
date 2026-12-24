"""Bounded API review attachments. Persist only the coverage record."""
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat

EXTENSIONS = set(".py .java .js .ts .jsx .tsx .kt .go .cs .rs .c .cpp .h .vue .sql .md".split())
MAX_BYTES = 24000
TOTAL_BYTES = 48000
SENSITIVE = re.compile(
    r"(?i)-----BEGIN [\w ]*PRIVATE KEY|(?:api[_-]?key|secret|password|passwd|token|authorization|access[_-]?key)"
    r"""["']?\s*[:=]|bearer\s+\S+|(?:sk-|ghp_|AKIA)[a-zA-Z0-9_-]{12,}|://[^/\s]+:[^/\s]+@"""
)


def read_source(root: Path, name: str, expected: str | None = None):
    p = Path(name)
    if (not p.parts or p.anchor or PureWindowsPath(name).anchor or "\\" in name or ":" in name
            or any(ord(c)<32 for c in name) or p.suffix.lower() not in EXTENSIONS
            or any(part.startswith(".") or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
                   for part in p.parts)
            or re.search(r"(?i)(credential|secret|password|private.key|^config\.|^settings\.)", p.name)):
        return None, "excluded"
    try:
        path = root / p
        if path.resolve() != path or not path.resolve().is_relative_to(root):
            return None, "outside_or_link"
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            return None, "not_regular"
        if st.st_size > MAX_BYTES:
            return None, "too_large"
        with path.open("rb") as f:
            if not os.path.samestat(st, os.fstat(f.fileno())) or path.resolve() != path:
                return None, "file_changed"
            data = f.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES or b"\0" in data:
            return None, "binary_or_large"
        if expected is not None and sha256(data).hexdigest() != expected:
            return None, "file_changed"
        text = data.decode("utf-8-sig")
        if SENSITIVE.search(text):
            return None, "possible_secret"
        if not text.strip():
            return None, "empty"
        return text, None
    except (OSError, ValueError, RuntimeError):
        return None, "unreadable"


def capture(root: Path, paths: list[str], fingerprints: dict):
    """Only for the immediate review. Never store this mapping on a workflow."""
    return {p: read_source(root, p, fingerprints[p]) if p in fingerprints else (None, "untracked")
            for p in paths}


def _patch(old, new):
    # Keep line endings significant, including the final newline.
    lines = unified_diff(old.splitlines(True), new.splitlines(True), "before", "after", n=2)
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                   for line in lines)


def collect(root: Path, approved: list[str], changed: list[str], checks: dict, baseline=None, expected=None):
    included, skipped, payload = [], {}, []
    current = {}
    required = set(changed) | {n for n, status in checks.items() if status in ("created","modified","deleted")}
    for name in dict.fromkeys(approved):
        text, error = read_source(root, name, (expected or {}).get(name))
        if error:
            skipped[name] = error
            continue
        entry = {"path": name, "change": checks.get(name,"reported_only"),
                 "source": "\n".join(f"{i}: {line}" for i,line in enumerate(text.splitlines(),1))}
        if len(json.dumps(payload+[entry],ensure_ascii=False).encode()) > TOTAL_BYTES:
            skipped[name] = "budget"
            continue
        payload.append(entry)
        current[name] = text
        included.append(name)
    missing = sorted(required.difference(included))
    meta = {"included":included, "skipped":skipped, "uncovered":missing,
            "complete":bool(required and included and not missing and not skipped)}
    if baseline:
        # Reserve space for current snapshots before adding optional historical lines.
        diffs, omitted, line_counts = [], {}, {}
        entries = {entry["path"]: entry for entry in payload}
        for name, (old, error) in baseline.items():
            if name not in entries:
                omitted[name] = "no_current_source"
            elif checks.get(name) in ("created", "unchanged"):
                omitted[name] = checks[name]
            elif error or checks.get(name) != "modified":
                omitted[name] = error or "unverified"
            else:
                entry = entries[name]
                entry["diff"] = _patch(old, current[name])
                if not entry["diff"]:
                    omitted[name] = "no_text_change"
                elif len(json.dumps(payload, ensure_ascii=False).encode()) > TOTAL_BYTES:
                    omitted[name] = "budget"
                else:
                    diffs.append(name)
                    # Skip only the two file headers. Changed lines may themselves start with +++ or ---.
                    lines = entry["diff"].split("\n")[2:]
                    line_counts[name] = {"added": sum(line.startswith("+") for line in lines),
                                         "removed": sum(line.startswith("-") for line in lines)}
                    continue
                del entry["diff"]
        meta["diff"] = {"included": diffs, "skipped": omitted, "line_counts": line_counts,
                        "complete": all(v in ("created","unchanged") for v in omitted.values())}
    return meta, json.dumps(payload,ensure_ascii=False) if payload else ""
