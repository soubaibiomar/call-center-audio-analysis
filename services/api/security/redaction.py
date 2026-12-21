"""Remove credentials and personal data from every log record (STEP_38).

Installed once per process by changing the log record factory, so it applies to every
logger, including libraries, before any handler formats the message.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.security.pii_redactor import redact_pii

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Authorization headers and bare bearer tokens.
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [REDACTED_TOKEN]"),
    # JSON Web Tokens: three base64url parts, the first starting with '{"' encoded.
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*"), "[REDACTED_JWT]"),
    # user:password@ in connection strings.
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1[REDACTED_CREDENTIALS]@"),
    # key=value or "key": "value" for secret-looking names (also query strings).
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|token|api[_-]?key|access[_-]?key|ticket|signing[_-]?key)"
            r"(\"?\s*[:=]\s*\"?)[^\s\"&,;]+"
        ),
        r"\1\2[REDACTED]",
    ),
]

_installed = False


def redact_secrets(text: str) -> str:
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_text(text: str) -> str:
    """Secrets first (they can contain digit runs), then personal data."""
    return redact_pii(redact_secrets(text)).redacted_text


def _message(record: logging.LogRecord) -> str:
    try:
        return record.getMessage()
    except Exception:  # a broken format string must not hide the record
        return f"{record.msg!r} {record.args!r}"


_SENSITIVE_QUERY_KEYS = frozenset(
    {
        "ticket",
        "token",
        "access_token",
        "id_token",
        "key",
        "api_key",
        "secret",
        "password",
        "passwd",
    }
)


def _redact_path(full_path: str) -> str:
    """Redact sensitive query params and PII from an HTTP request target."""
    parsed = urlsplit(full_path)
    query = parsed.query
    if query:
        items = parse_qsl(query, keep_blank_values=True)
        cleaned = [
            (k, "[REDACTED]" if k.lower() in _SENSITIVE_QUERY_KEYS else redact_text(v))
            for k, v in items
        ]
        query = urlencode(cleaned, safe="[]")
    safe_path = redact_text(parsed.path)
    return urlunsplit(("", "", safe_path, query, ""))


def install_log_redaction() -> None:
    """Idempotent. Exceptions are rendered and redacted too."""
    global _installed
    if _installed:
        return
    previous = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        if (
            record.name == "uvicorn.access"
            and isinstance(record.args, tuple)
            and len(record.args) == 5
        ):
            client_addr, method, full_path, http_version, status_code = record.args
            safe_path = _redact_path(full_path) if isinstance(full_path, str) else full_path
            record.args = (client_addr, method, safe_path, http_version, status_code)
        else:
            record.msg = redact_text(_message(record))
            record.args = None
        if record.exc_info and record.exc_info[1] is not None:
            error = record.exc_info[1]
            record.msg = f"{record.msg} | " + redact_text(f"{type(error).__name__}: {error}")
            record.exc_info = None  # the traceback can hold local values
            record.exc_text = None
        return record

    logging.setLogRecordFactory(factory)
    _installed = True
