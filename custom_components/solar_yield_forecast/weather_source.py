"""Open-Meteo best_match revalidation and bounded refresh deadlines."""
from __future__ import annotations

from datetime import timedelta
from hashlib import sha256
import json
from math import isfinite

from .forecast_ledger import evening_pending, retry_delay


def next_check(now, tz, ledger, failures, error, checked):
    """UTC deadline. Backoff takes precedence over evening capture."""
    if failures:
        delay = max(min(3600, 300 * 2 ** min(4, failures - 1)), retry_delay(error, now))
        return now + timedelta(seconds=delay)
    if evening_pending(ledger, now, tz):
        return now + timedelta(minutes=5)
    local = now.astimezone(tz)
    due = checked + timedelta(hours=1)
    evening = local.replace(hour=20, minute=0, second=0, microsecond=0)
    if local < evening:
        due = min(due, evening.astimezone(now.tzinfo))
    return max(now + timedelta(seconds=1), due)


def conditional_headers(cache, now, tz):
    """Never reuse yesterday's relative dates. Force a full batch at least every 6 h."""
    if not cache:
        return {}
    received, validators, _ = cache
    if (received.astimezone(tz).date() != now.astimezone(tz).date()
            or not 0 <= (now - received).total_seconds() < 21600):
        return {}
    return validators


def checked_rows(rows, now, tz):
    """Check every remaining local quarter and tomorrow before replacing a good cache."""
    start = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    first = int(start.timestamp()) + 900 * (1 + int((now.timestamp() - start.timestamp()) // 900))
    end = int((start + timedelta(days=2)).timestamp())
    valid = {row["end"] for row in rows if isfinite(row["kw"]) and row["kw"] >= 0}
    if not all(stamp in valid for stamp in range(first, end + 1, 900)):
        raise ValueError("Incomplete Open-Meteo coverage today or tomorrow")
    # Hash only the actual model inputs. Transport metadata and response timing vary.
    return sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()
