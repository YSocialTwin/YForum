# Provenance: adapted from YDating YDating/YServer/logging_utils.py (commit 7279981).
# Changes: docstring does not cite the requirement id FR-D-22; otherwise identical
"""JSON logging helpers of the server, in the format YSocial reads."""

import functools
import gzip
import inspect
import json
import logging
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE_MAX_BYTES = 10 * 1024 * 1024
LOG_FILE_BACKUP_COUNT = 5


def compress_rotated_log(source: str, dest: str) -> None:
    """Compress a rotated log file with gzip and remove the original."""
    with open(source, "rb") as f_in:
        with gzip.open(dest, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
    os.remove(source)


class JsonFormatter(logging.Formatter):
    """One JSON object per record, with the optional ``extra_data`` merged in."""

    def format(self, record: logging.LogRecord) -> str:
        data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }
        if hasattr(record, "execution_time"):
            data["execution_time_ms"] = record.execution_time
        if hasattr(record, "extra_data"):
            data.update(record.extra_data)
        return json.dumps(data)


class RawFormatter(logging.Formatter):
    """The message as it is (already JSON), one per line."""

    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


def rotating_handler(path: Path, formatter: logging.Formatter) -> RotatingFileHandler:
    handler = RotatingFileHandler(
        path, maxBytes=LOG_FILE_MAX_BYTES, backupCount=LOG_FILE_BACKUP_COUNT
    )
    handler.rotator = compress_rotated_log
    handler.namer = lambda name: name + ".gz"
    handler.setFormatter(formatter)
    return handler


def log_server_request(func):
    """Log each server method call to ``_server.log``: request id, client, path, status, duration, round, day, slot."""

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        request_id = f"{time.time()}-{uuid.uuid4().hex[:10]}"
        client_name = kwargs.get("client_id")
        if not client_name and args:
            try:
                names = list(inspect.signature(func).parameters)
                if len(names) > 1 and names[1] == "client_id" and isinstance(args[0], str):
                    client_name = args[0]
            except (ValueError, TypeError):
                pass
        client_name = client_name or "unknown"
        start = time.time()
        status_code, error = 200, None
        try:
            return func(self, *args, **kwargs)
        except Exception as exc:
            status_code, error = 500, str(exc)
            raise
        finally:
            try:
                request_logger = getattr(self, "server_request_logger", None)
                if request_logger:
                    entry = {
                        "request_id": request_id,
                        "client_name": client_name,
                        "path": func.__name__,
                        "status_code": status_code,
                        "duration": time.time() - start,
                        "time": datetime.now(timezone.utc).isoformat(),
                        "tid": getattr(self, "current_round_id", None),
                        "day": getattr(self, "day", None),
                        "hour": getattr(self, "slot", None),
                    }
                    if error:
                        entry["error"] = error
                    request_logger.info(json.dumps(entry))
            except Exception as log_error:  # logging must never break the server
                self.logger.error(f"Server request logging failed: {log_error}")

    return wrapper
