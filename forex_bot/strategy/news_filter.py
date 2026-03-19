"""
strategy/news_filter.py — Economic news event filter (Prompt 4).

Uses the free Forex Factory JSON calendar feed to detect high-impact news events
and block trading in the 30 minutes before and after each event.

Exposes:
    is_news_blocked(symbol, current_time) -> bool
    get_upcoming_events()                 -> list[dict]

Cache: refreshed every CACHE_TTL_SECONDS (1 hour). No Selenium required.
"""

import requests
import logging
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

# ── Cache ─────────────────────────────────────────────────────────────────────
_NEWS_CACHE: list = []
_CACHE_FETCHED_AT: datetime | None = None
CACHE_TTL_SECONDS = 60 * 60   # 1 hour

# Forex Factory free JSON feed (no auth required)
FF_URL = 'https://nfs.faireconomy.media/ff_calendar_thisweek.json'

# Only block on High-impact events
HIGH_IMPACT = {'High'}

# Block window around each event
BLOCK_MINUTES_BEFORE = 30
BLOCK_MINUTES_AFTER  = 30


# ── Currency extraction ───────────────────────────────────────────────────────

def _currencies_in_symbol(symbol: str) -> set[str]:
    """
    Extracts 3-letter currency codes from a symbol name.
    EURUSD → {'EUR', 'USD'}
    EURUSDm → {'EUR', 'USD'}
    XAUUSD → {'XAU', 'USD'}
    """
    # Strip micro/mini suffix
    s = symbol.replace('m', '') if symbol.endswith('m') else symbol
    s = s.upper()
    if len(s) >= 6:
        return {s[:3], s[3:6]}
    return set()


# ── Feed fetcher ──────────────────────────────────────────────────────────────

def _fetch_events() -> list:
    """Fetches and parses the Forex Factory weekly calendar JSON."""
    global _NEWS_CACHE, _CACHE_FETCHED_AT

    try:
        response = requests.get(FF_URL, timeout=15,
                                headers={'User-Agent': 'ForexBot/1.0'})
        response.raise_for_status()
        raw_events = response.json()
    except Exception as e:
        logger.warning(f'News feed fetch failed: {e} — using cached data')
        return _NEWS_CACHE

    events = []
    for ev in raw_events:
        try:
            # Parse event time — FF returns ISO-8601 UTC
            date_str  = ev.get('date', '')
            # The feed uses format like "2025-03-18T13:30:00-0500"
            ev_time   = datetime.fromisoformat(date_str).astimezone(timezone.utc)
            currency  = ev.get('country', '').upper()
            impact    = ev.get('impact', '').capitalize()
            title     = ev.get('title', '')

            if impact in HIGH_IMPACT and currency:
                events.append({
                    'time':     ev_time,
                    'currency': currency,
                    'impact':   impact,
                    'title':    title,
                })
        except Exception:
            continue

    _NEWS_CACHE = events
    _CACHE_FETCHED_AT = datetime.now(timezone.utc)
    logger.info(f'News filter: cached {len(events)} high-impact events')
    return events


def _get_events() -> list:
    """Returns cached events, refreshing if older than TTL."""
    global _CACHE_FETCHED_AT

    if _CACHE_FETCHED_AT is None:
        return _fetch_events()

    age = (datetime.now(timezone.utc) - _CACHE_FETCHED_AT).total_seconds()
    if age > CACHE_TTL_SECONDS:
        return _fetch_events()

    return _NEWS_CACHE


# ── Public API ────────────────────────────────────────────────────────────────

def is_news_blocked(symbol: str, current_time: datetime | None = None) -> bool:
    """
    Returns True if any high-impact news event for this symbol's currencies
    is within the block window (30 min before or after event time).

    symbol:       MT5 symbol name (e.g. 'EURUSDm')
    current_time: UTC datetime (defaults to now)
    """
    try:
        events = _get_events()
    except Exception:
        return False  # fail open — don't block on feed error

    if current_time is None:
        current_time = datetime.now(timezone.utc)
    elif current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    symbol_currencies = _currencies_in_symbol(symbol)
    block_before = timedelta(minutes=BLOCK_MINUTES_BEFORE)
    block_after  = timedelta(minutes=BLOCK_MINUTES_AFTER)

    for ev in events:
        if ev['currency'] not in symbol_currencies:
            continue
        ev_time = ev['time']
        if (ev_time - block_before) <= current_time <= (ev_time + block_after):
            logger.info(
                f'News block: {symbol} ({ev["currency"]}) — '
                f'{ev["title"]} at {ev_time.strftime("%H:%M UTC")}'
            )
            return True

    return False


def get_upcoming_events(hours_ahead: int = 24) -> list:
    """
    Returns all high-impact events in the next N hours.
    Useful for dashboard display and logging.
    """
    events = _get_events()
    now    = datetime.now(timezone.utc)
    cutoff = now + timedelta(hours=hours_ahead)
    return [ev for ev in events if now <= ev['time'] <= cutoff]
