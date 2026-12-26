"""Local civil-time tariff rules shared by reports and the scenario calendar."""

from datetime import date, datetime, time, timedelta
from math import isfinite


# Numeric hours in older installations are still valid with zero minute fields.
TARIFF_SCHEMA = 2
RATES = dict(
    night=0.53, day=0.64, price=0.48, bonus=0.06, fine=0.10,
    start=23, end=7, start_minute=0, end_minute=0, carry=False,
    **{f"week{i}": i < 5 for i in range(7)},
)
SCHEDULE = ("start", "end", "start_minute", "end_minute", "carry",
            *(f"week{i}" for i in range(7)))


def clock(value):
    """Accept pre-1.16 numeric hours or the HA time selector's HH:MM[:00]."""
    if type(value) in (int, float) and isfinite(value) and int(value) == value:
        return time(int(value))
    parsed = time.fromisoformat(str(value))
    if parsed.tzinfo or parsed.second or parsed.microsecond:
        raise ValueError("Minute precision required")
    return parsed


def minutes(r, key):
    return int(r[key]) * 60 + int(r.get(key + "_minute", 0))


def schedule_history(options):
    if "schedules" in options:
        return options["schedules"]
    # Legacy entries stored a complete schedule alongside each monthly price.
    return {key: {k: row.get(k, RATES[k]) for k in SCHEDULE}
            for key, row in options.get("rates", {}).items()}


def _effective(history, day):
    key = max((k for k in history if k <= day), default=None)
    return history.get(key, {})


def rates_at(options, day):
    row = _effective(options.get("rates", {}), day)
    if "schedules" not in options:
        return {**RATES, **row}
    prices = {k: v for k, v in row.items() if k not in SCHEDULE}
    return {**RATES, **prices, **_effective(options["schedules"], day)}


def save_rates(options, values, sem=None):
    """Copy-on-write, preserving legacy months, prices and independent start dates."""
    row = dict(values)
    month = date.fromisoformat(row.pop("effective")).replace(day=1).isoformat()
    effective = date.fromisoformat(row.pop("schedule_effective", None) or month).isoformat()
    only = row.pop("schedule_only", False)
    if row.pop("prices_only", False):
        if only or row.get("copy_sem"):
            raise ValueError("Incompatible save options")
        prices = {k: row[k] for k in RATES if k not in SCHEDULE}
        return {"tariff_schema": TARIFF_SCHEMA, "rates": {**options.get("rates", {}), month: prices},
                "schedules": schedule_history(options)}
    if row.pop("copy_sem", False):
        if not sem:
            raise ValueError("No unique compatible SEM schedule")
        row.update(sem)
    for key in ("start", "end"):
        value = clock(row[key])
        row[key], row[key + "_minute"] = value.hour, value.minute
    schedule = {k: row.pop(k, RATES[k]) for k in SCHEDULE}
    prices = dict(options.get("rates", {}))
    if not only:
        prices[month] = row
    return {"tariff_schema": TARIFF_SCHEMA, "rates": prices,
            "schedules": {**schedule_history(options), effective: schedule}}


def windows(day, current, previous=None):
    """Half-open intervals in local minutes. Use yesterday only for carry-in."""
    wd = day.isoweekday() % 7
    prior = previous if current.get("carry") and previous is not None else current
    start, end = minutes(current, "start"), minutes(current, "end")
    early = minutes(prior, "end")
    spans = []
    if minutes(prior, "start") > early > 0 and prior[f"week{(wd - 1) % 7}"]:
        spans.append((0, early))
    if current[f"week{wd}"] and start != end:
        stop = end if start < end else 1440
        if spans and start <= spans[0][1]:
            spans[0] = (0, max(early, stop))
        else:
            spans.append((start, stop))
    return spans


def day_windows(options, day):
    return windows(day, rates_at(options, day.isoformat()),
                   rates_at(options, (day - timedelta(days=1)).isoformat()))


def off_peak(local, rates, previous=None):
    now = local.hour * 60 + local.minute
    return any(a <= now < b for a, b in windows(local.date(), rates, previous))


def calendar_for(year, tz, options, timeline=None):
    """Send only transition-day clock maps. All other days use the identity map."""
    day = date(year, 1, 1)
    calendar, clocks = {}, {}
    while day.year == year:
        key = day.isoformat()
        calendar[key] = day_windows(options, day)
        first = int(datetime.combine(day, time.min, tz).timestamp())
        day += timedelta(days=1)
        stop = int(datetime.combine(day, time.min, tz).timestamp())
        if timeline is not None:
            # Index i always covers [start_utc + i*900, start_utc + (i+1)*900).
            timeline[key] = {"start_utc": first, "end_utc": stop,
                             "offset_minutes": int(datetime.fromtimestamp(first, tz).utcoffset().total_seconds() / 60)}
        if stop - first != 86400:
            quarters = [datetime.fromtimestamp(t, tz) for t in range(first, stop, 900)]
            clocks[key] = [dt.hour * 60 + dt.minute for dt in quarters]
            if timeline is not None:
                timeline[key]["offsets"] = [int(dt.utcoffset().total_seconds() / 60) for dt in quarters]
    return calendar, clocks


def sem_schedule(hass, tz):
    """Read a unique loaded SEM manager without requiring its entity IDs."""
    managers = getattr(hass, "data", {}).get("sungrow_grid_pid", {})
    if not managers:
        return "absent", None
    if not isinstance(managers, dict) or len(managers) != 1:
        return "ambiguous", None
    manager = next(iter(managers.values()))
    try:
        if hasattr(manager, "tariff_snapshot"):
            snap = manager.tariff_snapshot()
            if snap["schema"] != 1:
                return "unavailable", None
            start, end = clock(snap["start"]), clock(snap["end"])
            days, zone = snap["iso_weekdays"], snap["time_zone"]
        else:  # SEM 4.1.x
            start, end = clock(manager.tariff_start), clock(manager.tariff_end)
            days = [d + 1 for d in manager.tariff_days]
            zone = hass.config.time_zone
        if zone != str(tz):
            return "zone", None
        if any(type(x) is not int or not 1 <= x <= 7 for x in days):
            return "unavailable", None
        return "ok", {"start": start.isoformat(), "end": end.isoformat(),
                      **{f"week{i}": (i or 7) in days for i in range(7)}}
    except (KeyError, AttributeError, TypeError, ValueError, RuntimeError):
        return "unavailable", None


def compare_sem(hass, tz, options, today):
    return compare_snapshot(*sem_schedule(hass, tz), options, today)


def compare_snapshot(status, sem, options, today):
    """Compare the same validated read-only schedule that the UI displays."""
    if not sem:
        return status
    r = rates_at(options, today.isoformat())
    other = {**RATES, **sem}
    for key in ("start", "end"):
        value = clock(sem[key])
        other[key], other[key + "_minute"] = value.hour, value.minute
    if any(r[k] != other[k] for k in SCHEDULE if k != "carry"):
        return "different"
    return "match" if day_windows(options, today) == windows(today, other) else "transition"
