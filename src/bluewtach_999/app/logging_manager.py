"""structlog-based logging configuration.

One-time ``configure_logging`` call at app startup wires:

- a console renderer (ISO timestamps, log level, module, event, kwargs)
- an optional JSONL file sink in ``user_log_dir``/bluewatch-999.log

Modules obtain loggers with ``get_logger(__name__)``.
"""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

import structlog
from platformdirs import user_log_dir

_APP_NAME = "bluewatch-999"

_configured = False


def _log_path() -> Path:
    directory = Path(user_log_dir(_APP_NAME))
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "bluewatch-999.log"


def configure_logging(level: int = logging.INFO, *, file_logging: bool = True) -> None:
    global _configured
    if _configured:
        return

    timestamper = structlog.processors.TimeStamper(fmt="iso")
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    console_formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.dev.ConsoleRenderer(colors=True),
        foreign_pre_chain=shared_processors,
    )

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    console = logging.StreamHandler()
    console.setFormatter(console_formatter)
    root.addHandler(console)

    if file_logging:
        file_formatter = structlog.stdlib.ProcessorFormatter(
            processor=structlog.processors.JSONRenderer(),
            foreign_pre_chain=shared_processors,
        )
        file_handler = logging.handlers.RotatingFileHandler(
            _log_path(), maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(file_formatter)
        root.addHandler(file_handler)

    _configured = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    if not _configured:
        configure_logging()
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
