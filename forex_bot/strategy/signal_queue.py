"""
strategy/signal_queue.py — Thread-safe signal queue with priority ordering (Prompt 12).

Producer: signal_engine pushes validated signals
Consumer: execution loop pops and processes

Priority: higher signal strength = higher priority (pops first).
Uses stdlib queue.PriorityQueue — safe for multi-threaded use.
"""

import queue
import threading
import logging

logger = logging.getLogger(__name__)

# ── Internal queue ─────────────────────────────────────────────────────────────
# PriorityQueue pops the LOWEST value first.
# We negate signal strength so strong signals pop before weak ones.
_queue: queue.PriorityQueue = queue.PriorityQueue()
_lock  = threading.Lock()
_seq   = 0  # tiebreaker to preserve insertion order for equal strengths


def push_signal(signal: dict) -> None:
    """
    Adds a validated signal to the queue.
    Higher strength = higher priority.
    """
    global _seq
    with _lock:
        _seq += 1
        priority = -signal.get('strength', 0)  # negate for max-priority semantics
        _queue.put((priority, _seq, signal))
        logger.debug(
            f'SignalQueue: pushed {signal["symbol"]} {signal["direction"]} '
            f'strength={signal.get("strength")} — queue size={_queue.qsize()}'
        )


def pop_signal(timeout: float = 0.1) -> dict | None:
    """
    Pops the highest-priority signal from the queue.
    Returns None if empty or timeout reached.
    """
    try:
        _, _, signal = _queue.get(timeout=timeout)
        return signal
    except queue.Empty:
        return None


def is_empty() -> bool:
    return _queue.empty()


def queue_size() -> int:
    return _queue.qsize()


def clear() -> None:
    """Drain the queue (for testing / reset)."""
    while not _queue.empty():
        try:
            _queue.get_nowait()
        except queue.Empty:
            break
