"""Mask individual contact details or scan free text."""

import re

_PHONE = r"(?P<prefix>\+86)?(?P<number>1[3-9][0-9]{9})"
_ATOM = r"[A-Za-z0-9_%+-]+"
_LOCAL = rf"{_ATOM}(?:\.{_ATOM})*"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_DOMAIN = rf"(?:{_LABEL}\.)+[A-Za-z]{{2,}}"
_EMAIL = rf"(?P<local>{_LOCAL})@(?P<domain>{_DOMAIN})"

_END = r"(?![A-Za-z0-9_-]|\.[A-Za-z0-9])"
# Look ahead without consuming subsequent contacts or the closing marker.
_CLOSE = (
    r"(?=(?:[^*]|\*{3,6}(?=@)|(?<=\d)\*{4}(?=\d))*"
    r"(?<![\s*])(?P=marker)(?![*@]))"
)
_CONTACT = re.compile(
    # A one-character local part merges its mask with any opening stars.
    rf"[A-Za-z0-9_%+-]?\*{{3,6}}@{_DOMAIN}{_END}"
    r"|(?:(?<!\*)(?P<marker>\*{1,3})|(?<![A-Za-z0-9._%+*-]))"
    rf"{_EMAIL}{_END}(?(marker){_CLOSE})"
    rf"|(?<!\d){_PHONE}(?!\d)"
)


def _check(value: str) -> None:
    if not isinstance(value, str):
        raise TypeError("expected a string")


def _replace(match: re.Match[str]) -> str:
    groups = match.groupdict()
    if number := groups.get("number"):
        return (match["prefix"] or "") + number[:3] + "****" + number[-4:]
    if local := groups.get("local"):
        first = local[0] if len(local) > 1 else ""
        marker = groups.get("marker") or ""
        return marker + first + "***@" + match["domain"]
    return match[0]


def mask_phone(value: str) -> str:
    """Mask a complete mainland Chinese mobile number."""
    _check(value)
    match = re.fullmatch(_PHONE, value)
    return _replace(match) if match else value


def mask_email(value: str) -> str:
    """Mask a complete email address."""
    _check(value)
    match = re.fullmatch(_EMAIL, value)
    return _replace(match) if match else value


def mask_text(value: str) -> str:
    """Mask all recognized contacts, giving whole addresses priority."""
    _check(value)
    return _CONTACT.sub(_replace, value)
