"""Compact site evidence for the balance model, independent of live forecast tuning."""
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median


def observed_peaks(bins, tz):
    """Power archive rows are integrated kWh and seconds, keyed by interval start."""
    peaks = {}
    for stamp, (energy, seconds) in bins.items():
        if not 885 <= seconds <= 900 or energy <= 0:
            continue
        start = datetime.fromtimestamp(stamp, tz)
        key = start.date().isoformat()
        kw = energy * 3600 / seconds
        if kw > peaks.get(key, {}).get("kw", 0):
            peaks[key] = dict(kw=kw, time=start.strftime("%H:%M"))
    return peaks


def limited(rows, bins):
    """Flag a sustained high flat top well below the weather estimate."""
    window = []
    for stamp, model in sorted(rows):
        energy, seconds = bins.get(stamp, (0, 0))
        kw = energy * 3600 / seconds if seconds >= 885 else 0
        if window and stamp != window[-1][0] + 900:
            window.clear()
        if kw <= 0 or model < kw * 1.1:
            window.clear()
            continue
        window.append((stamp, kw))
        window = window[-4:]
        if len(window) == 4:
            values = [v for _, v in window]
            if max(values) <= min(values) * 1.005:
                return True
    return False


def update_days(previous, bins, weather, totals, now, tz):
    """Retain two years of summaries even as the raw power archive rotates."""
    today = now.date().isoformat()
    cutoff = (now.date() - timedelta(days=731)).isoformat()
    days = {k: dict(v) for k, v in previous.items() if cutoff <= k < today}
    peaks = observed_peaks(bins, tz)
    for day, peak in peaks.items():
        if cutoff <= day < today:
            item = days.setdefault(day, {})
            if peak["kw"] >= item.get("kw", 0):
                item.update(peak)
    grouped = defaultdict(list)
    for row in weather:
        step = row.get("interval_seconds", 3600)
        for t in range(int(row["end"]) - step, int(row["end"]), 900):
            day = datetime.fromtimestamp(t, tz).date().isoformat()
            if cutoff <= day < today:
                grouped[day].append((t, row["kw"]))
    for day, rows in grouped.items():
        top = max(v for _, v in rows)
        if top <= 0 or len(rows) < 92:
            continue
        item = days.setdefault(day, {})
        daylight = [(t, v) for t, v in rows if v >= top * .03]
        if limited([(t, v) for t, v in daylight if v >= .6 * top], bins):
            item["limited"] = True
            item.pop("power", None)
            item.pop("energy", None)
        if item.get("limited"):
            continue
        total = sum(v for _, v in rows) / 4
        ratio = totals.get(day, 0) / total if total >= 2 else 0
        if .45 <= ratio <= 1.35:
            item["energy"] = ratio
        covered = sum(v for t, v in daylight if bins.get(t, (0, 0))[1] >= 885)
        if covered >= .97 * sum(v for _, v in daylight) and day in peaks:
            ratio = peaks[day]["kw"] / top
            if .45 <= ratio <= 1.35:
                item["power"] = ratio
    return days


def seasonal_report(site, year, now):
    days = getattr(site, "seasonal_days", {})
    observed = {day: {"kw": row["kw"], "time": row["time"]}
                for day, row in days.items() if "kw" in row}
    bins = getattr(getattr(site, "power_archive", None), "bins", {})
    for day, peak in observed_peaks(bins, now.tzinfo).items():
        if peak["kw"] > observed.get(day, {}).get("kw", 0):
            observed[day] = peak
    months = []
    for month in range(1, 13):
        rows = [row for day, row in days.items() if int(day[5:7]) == month]
        result = {"excluded": sum(bool(row.get("limited")) for row in rows)}
        for key in ("energy", "power"):
            samples = [row[key] for row in rows if key in row and not row.get("limited")]
            result[key] = max(.5, min(1.25, median(samples))) if len(samples) >= 3 else 1
            result[key + "_days"] = len(samples)
        months.append(result)
    return {"seasons": months, "observed": {d: v for d, v in observed.items()
                                            if d.startswith(f"{year}-")}}
