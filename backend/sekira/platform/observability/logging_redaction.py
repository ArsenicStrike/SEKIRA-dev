"""Logging filter that redacts secrets at the source (issue #36).

Attached to app loggers in the composition root so tokens/passwords/cookies
never reach access logs, error logs, or exception tracebacks.
"""

from __future__ import annotations

import logging
import traceback
from typing import Any

from sekira.platform.security.redaction import redact_sensitive_data, redact_text

_STANDARD_FIELDS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
    }
)


class RedactingLogFilter(logging.Filter):
    """Sanitizes the rendered message, extra fields, and exception text."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_text(rendered)
        record.args = ()

        if record.exc_info:
            try:
                formatted = "".join(traceback.format_exception(*record.exc_info))
            except Exception:
                formatted = str(record.exc_info[1])
            record.exc_text = redact_text(formatted)
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact_text(record.exc_text)

        for key, value in list(record.__dict__.items()):
            if key in _STANDARD_FIELDS:
                continue
            record.__dict__[key] = _redact_extra(value)
        return True


def _redact_extra(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return redact_sensitive_data(value)
    if isinstance(value, (list, tuple)):
        return [_redact_extra(item) for item in value]
    return value


def install_redacting_filter(logger: logging.Logger) -> None:
    if not any(isinstance(item, RedactingLogFilter) for item in logger.filters):
        logger.addFilter(RedactingLogFilter())
