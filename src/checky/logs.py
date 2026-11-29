"""The log file of Checky: what every command did, with the full error of every run that broke.

Every command writes to ``<data dir>/logs/checky.log`` (``CHECKY_LOG_FILE`` sets another file), rotated at 10 MB,
five files kept. A line has the time in UTC, the level, the process, the command and the repo. The output of a
command on the terminal stays as it is: the log is for finding out afterwards what went wrong (docs/adr/0293).
``CHECKY_LOG_LEVEL`` sets the level, INFO by default.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from checky.config import data_dir

FORMAT = "%(asctime)sZ %(levelname)-7s pid=%(process)d %(command)s %(name)s: %(message)s"


class _Context(logging.Filter):
    """Adds the command line to every record, so the lines of two commands that run at once can be told apart."""

    def __init__(self, command: str):
        super().__init__()
        self.command = command

    def filter(self, record: logging.LogRecord) -> bool:
        record.command = self.command
        return True


def log_path() -> Path:
    return Path(os.environ.get("CHECKY_LOG_FILE") or data_dir() / "logs" / "checky.log").expanduser()


def setup(argv: list[str] | None = None) -> None:
    """Send the log of this process to the log file. A file that cannot be written leaves the command running."""
    root = logging.getLogger("checky")
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return
    root.setLevel(os.environ.get("CHECKY_LOG_LEVEL", "INFO").upper())
    root.propagate = False
    command = " ".join(["checky", *(argv if argv is not None else sys.argv[1:3])])
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5, encoding="utf-8")
    except OSError as err:
        print(f"the log file cannot be written, logging goes to stderr: {err}", file=sys.stderr)
        handler = logging.StreamHandler(sys.stderr)
    formatter = logging.Formatter(FORMAT, "%Y-%m-%dT%H:%M:%S")
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    handler.addFilter(_Context(command))
    root.addHandler(handler)
