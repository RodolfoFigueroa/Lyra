"""Structured logging configuration for application processes."""

import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from lyra.contracts.config import LyraConfig


class JsonLineFormatter(logging.Formatter):
    """Render application records as one machine-readable JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a log record and optional structured fields as compact JSON.

        Returns:
            A single-line JSON object containing the normalized log record.
        """
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        fields = getattr(record, "structured_fields", None)
        if isinstance(fields, dict):
            payload["fields"] = fields
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, separators=(",", ":"), default=str)


def _build_log_handler(log_file: Path | None) -> logging.Handler:
    if log_file is None:
        return logging.StreamHandler(sys.stdout)

    log_file.parent.mkdir(parents=True, exist_ok=True)

    return logging.FileHandler(log_file, encoding="utf-8")


def _logging_config(config: LyraConfig) -> tuple[str, Path | None]:
    return config.logging.level, config.logging.file


def configure_logging(config: LyraConfig) -> logging.Logger:
    """Configure the application logger once for JSON console or file output.

    Returns:
        The configured ``lyra.server`` logger.
    """
    logger = logging.getLogger("lyra.server")
    level, log_file = _logging_config(config)
    logger.setLevel(level.upper())

    if logger.handlers:
        return logger

    handler = _build_log_handler(log_file)
    handler.setFormatter(JsonLineFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger
