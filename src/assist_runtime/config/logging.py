"""Idempotent logging setup with private, rotating local log files."""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler


_SECRET_PATTERN = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|password|secret)\s*([:=])\s*([^\s,;]+)"
)


class RedactionFilter(logging.Filter):
    """Redact common credential assignments before records reach handlers."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            record.msg = _SECRET_PATTERN.sub(r"\1\2[REDACTED]", rendered)
            record.args = ()
        except Exception:
            record.msg = "[log message redacted after formatting failure]"
            record.args = ()
        return True


def setup_logging(debug_mode: bool = False) -> None:
    """Configure one console handler and one bounded file handler per process."""
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG if debug_mode else logging.INFO)
    if getattr(root_logger, "_jarvis_logging_configured", False):
        return

    from assist_runtime.config.settings import RuntimeSettings, ensure_private_directory

    log_directory = RuntimeSettings.from_environment().data_dir / "logs"
    ensure_private_directory(log_directory)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = RedactionFilter()

    file_handler = RotatingFileHandler(
        log_directory / "jarvis.log",
        maxBytes=5_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redactor)
    root_logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(
        logging.Formatter("%(levelname)s: %(message)s" if not debug_mode else formatter._fmt)
    )
    console_handler.setLevel(logging.DEBUG if debug_mode else logging.WARNING)
    console_handler.addFilter(RedactionFilter())
    root_logger.addHandler(console_handler)
    setattr(root_logger, "_jarvis_logging_configured", True)
