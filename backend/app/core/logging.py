"""Logging configuration (plain human-readable in dev; JSON via LOG_LEVEL=JSON)."""

import logging
import sys

from app.core.config import settings

_CONFIGURED = False

_JSON_FORMAT = (
    '{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","module":"%(module)s",'
    '"func":"%(funcName)s","line":%(lineno)d,"message":%(message)s}'
)
_PLAIN_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


class _JsonMessageFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        record.message = record.getMessage().replace("\\", "\\\\").replace('"', '\\"')
        return _JSON_FORMAT % {
            "asctime": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "levelname": record.levelname,
            "name": record.name,
            "module": record.module,
            "funcName": record.funcName,
            "lineno": record.lineno,
            "message": record.message,
        }


def configure_logging() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return
    handler = logging.StreamHandler(sys.stdout)
    if settings.LOG_LEVEL.upper() == "JSON":
        handler.setFormatter(_JsonMessageFormatter())
    else:
        handler.setFormatter(logging.Formatter(_PLAIN_FORMAT))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.LOG_LEVEL.upper() if settings.LOG_LEVEL.upper() != "JSON" else "INFO")
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)
