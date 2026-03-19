"""
monitoring/logger.py — Centralised logger for the forex bot.

Writes to both stdout (INFO+) and a date-stamped rotating file (DEBUG+).
Import anywhere with:
    from monitoring.logger import logger
"""

import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler

LOG_DIR  = os.path.join(os.path.dirname(__file__), '..', 'logs')
os.makedirs(LOG_DIR, exist_ok=True)

# Pattern A — date-stamped file name
LOG_FILE = os.path.join(LOG_DIR, f'bot_{datetime.now().strftime("%Y%m%d")}.log')

# ── Formatter ─────────────────────────────────────────────────────────────────
_fmt = logging.Formatter(
    fmt   = '%(asctime)s  %(levelname)-8s  %(name)s — %(message)s',
    datefmt = '%Y-%m-%d %H:%M:%S',
)

# ── Handlers ──────────────────────────────────────────────────────────────────
_console = logging.StreamHandler()
_console.setLevel(logging.INFO)
_console.setFormatter(_fmt)

_file = RotatingFileHandler(
    LOG_FILE,
    maxBytes    = 5 * 1024 * 1024,  # 5 MB
    backupCount = 5,
    encoding    = 'utf-8',
)
_file.setLevel(logging.DEBUG)
_file.setFormatter(_fmt)

# ── Root bot logger ───────────────────────────────────────────────────────────
logger = logging.getLogger('forex_bot')
logger.setLevel(logging.DEBUG)

if not logger.handlers:
    logger.addHandler(_console)
    logger.addHandler(_file)
