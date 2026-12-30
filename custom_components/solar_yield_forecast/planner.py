"""Read-only, three-day dispatch plan for the current site date.

The fixed monthly scenarios are independent of this rolling forecast. Keep
physical battery energy in DC kWh, flows at the house in AC kWh. No services,
device writes or sensor attributes are used for the result.
"""
from __future__ import annotations

import asyncio
import calendar
from datetime import datetime, time, timedelta
import logging
import math

from .tariff import day_windows, rates_at

_LOGGER = logging.getLogger(__name__)
SHARE = {6: 1, 7: 1, 8: .5, 9: .75}
MODES = (0, 4, 5, 6, 7, 8, 9)


def reserve_kwh(options):
    """Do not count the inaccessible part of the battery twice."""
    capacity = options["capacity"]
    return min(capacity, max(0., capacity - options["usable"],
                             capacity * options.get("reserve_pct", 20) / 100))


def value_per_kwh(options, rates):
    """Conservative replacement value per remaining DC kWh, net of wear."""
    return math.sqrt(options["eff"] / 100) * max(
        0., min(rates["day"], rates["night"]) - options["wear"])


def _load(hour, options, profile):
    if profile and profile.get("source") == "meters":
        kw = profile["hours"][hour]
        if isinstance(kw, (int, float)) and math.isfinite(kw) and kw >= 0:
            return kw
    shape = .7 + (6 <= hour < 9) + 2 * (17 <= hour < 23) + 2 * (hour < 3)
    noon = options.get("noon_load", 0)
    if not noon:
        return shape * options["load"] / 37.8
    return noon if 11 <= hour < 15 else shape * max(0, options["load"] - 4 * noon) / 35


def _slots(date, now, points, options, profile):
    """Match real UTC quarters, including both occurrences of a repeated hour."""
    tz = now.tzinfo
    midnight = datetime.combine(date, time(), tz)
    start = int(midnight.timestamp())
    stop = int((midnight + timedelta(days=1)).timestamp())
    times = range(start, stop, 900)
    if not isinstance(points, (list, tuple)) or len(points) != len(times):
        return []
    windows = day_windows(options, date)
    slots = []
    for stamp, point in zip(times, points):
        if stamp + 900 <= now.timestamp():
            continue
        if not isinstance(point, dict):
            return []
        power = point.get("power_w")
        if not isinstance(power, (float, int)) or not math.isfinite(power) or power < 0:
            return []
        if point.get("time"):
            try:
                midpoint = datetime.fromisoformat(point["time"])
            except (ValueError, TypeError):
                return []
            if midpoint.tzinfo is None or abs(midpoint.timestamp() - stamp - 450) > 1:
                return []
        local = datetime.fromtimestamp(stamp, tz)
        minute = local.hour * 60 + local.minute
        cursor = minute + max(0., now.timestamp() - stamp) / 60
        end = minute + 15
        cuts = sorted({v for span in windows for v in span if cursor < v < end} | {end})
        for cut in cuts:
            discount = any(a <= cursor < b for a, b in windows)
            slots.append((power / 1000, _load(local.hour, options, profile),
                          (cut - cursor) / 60, discount, int(cursor)))
            cursor = cut
    return slots


def _dispatch(rows, options, rates, start, mode, morning):
    capacity = options["capacity"]
    floor = reserve_kwh(options)
    eff = math.sqrt(options["eff"] / 100)
    cap, inverter = options["cap"], options["inverter"]
    max_in, max_out = options["charge_kw"], options["limit"]
    share = SHARE.get(mode, 0)
    hold = mode in (4, 7) and rates["day"] > rates["night"] / eff**2 + options["wear"]
    schedule = {}
    dawn = next((i for i, row in enumerate(rows) if row[0] >= .1), 0)
    target = capacity
    if morning and dawn and start >= floor:
        # Free only the storage needed to capture otherwise clipped solar.
        clipped = sum(min(max_in, max(0., pv - load - min(cap, max(0., inverter - load)))) * dt
                      for pv, load, dt, _, _ in rows)
        target = max(floor, capacity - clipped * eff)
        remaining = (start - target) * eff
        # Reserve household demand before allocating pre-dawn export slots.
        remaining -= sum(max(0., load - pv) * dt for pv, load, dt, _, _ in rows[:dawn])
        for i in reversed(range(dawn)):
            if remaining <= 1e-8:
                break
            pv, load, dt, _, _ = rows[i]
            space = max(0., min(cap, max_out - load + pv, inverter - load))
            if space and pv <= load:
                schedule[i] = min(remaining, space * dt)
                remaining -= schedule[i]
    soc = start
    imports = exports = cost = wear = sold = pv_kwh = grid_charge = 0.
    minimum = start
    sales = []
    for i, (pv, load, dt, cheap, minute) in enumerate(rows):
        margin = min(cap, max(0., inverter - min(load, pv)))
        spare = pv - load
        priority = share if soc >= floor else 0
        charge = min(max(0., spare - margin * priority), max_in, (capacity - soc) / dt / eff)
        out = min(max(0., -spare), max_out, max(0., inverter - pv), max(0., soc - floor) * eff / dt)
        if cheap and (hold or mode == 5):
            out = 0.
        if cheap and mode == 5 and spare < 0 and not (schedule and i < dawn):
            ceiling = target if i < dawn else capacity
            charge = min(inverter, max_in, max(0., ceiling - soc) / dt / eff)
            grid_charge += charge * dt
        if i in schedule:
            charge = 0.
            out = min(load - pv + schedule[i] / dt, max(0., soc - floor) * eff / dt)
            extra = max(0., out + spare) * dt
            if extra:
                sold += extra
                sales.append(f"{minute // 60:02d}:{minute % 60:02d}")
        soc = min(capacity, max(min(soc, floor), soc + (charge * eff - out / eff) * dt))
        minimum = min(minimum, soc)
        flow = spare - charge + out
        imports += max(0., -flow) * dt
        cost += max(0., -flow) * dt * (rates["night"] if cheap else rates["day"])
        exports += min(margin, max(0., flow)) * dt
        wear += out * dt * options["wear"]
        pv_kwh += pv * dt
    return dict(s=mode, sell=bool(sales), morning_kwh=sold, morning_slots=sales,
                start_pct=100 * start / capacity, end_pct=100 * soc / capacity,
                min_pct=100 * minimum / capacity, pv=pv_kwh, import_kwh=imports,
                export_kwh=exports, grid_kwh=grid_charge, hold=hold,
                target_w=round(1000 * share * cap), energy=soc, cost=cost, wear=wear)


def calculate(now, profiles, options, inputs, prior=None):
    """Optimize sequences on up to three consecutive local dates, with a common SOC.

    Quotas are shared by all days of a month in the window. Only an estimate of
    the outstanding quota belongs to this short horizon. Never charge the full
    monthly shortfall on a single day.
    """
    floor = reserve_kwh(options)
    live = inputs.get("live_soc")
    known = isinstance(live, (float, int)) and math.isfinite(live) and 0 <= live <= 100
    initial = live / 100 * options["capacity"] if known else floor
    profile = inputs.get("load_profile", {})
    result = dict(date=now.date().isoformat(), at=now.isoformat(),
                  source="sensor" if known else "floor", load_source=profile.get("source", "fallback"),
                  floor=100 * floor / options["capacity"], days=[],
                  below_reserve=initial < floor - 1e-8)
    if inputs.get("reserve_source") == "unavailable":
        return result
    dates = []
    quotas = {}
    for i in range(3):
        day = now.date() + timedelta(days=i)
        key = day.isoformat()
        if key < (options.get("commissioned") or "2000-01-01"):
            break
        rows = _slots(day, now, profiles.get(key, []), options, profile)
        if not rows:
            break
        rates = rates_at(options, key)
        dates.append((key, rows, rates))
        length = calendar.monthrange(day.year, day.month)[1]
        target = options[f"target{day.month}"]
        actual = inputs.get("export_mtd") if key[:7] == result["date"][:7] else None
        share = target / length if actual is None else max(0, target - actual) / (
            length - now.day + 1 - now.hour / 24)
        quotas[key[:7]] = quotas.get(key[:7], 0.) + share * sum(r[2] for r in rows) / 24
    if not dates:
        return result
    # Group identical end states. The terminal value is credited once, and
    # the same starting energy is deducted on every path.
    terminal = value_per_kwh(options, dates[-1][2])
    cache = {}

    def candidates(index, soc):
        key, rows, rates = dates[index]
        token = index, soc
        if token not in cache:
            unique = []
            signatures = set()
            for mode in MODES:
                if floor >= options["capacity"] and mode != 0:
                    continue
                for sell in (False, True):
                    if sell and (not known and index == 0 or soc <= floor):
                        continue
                    item = _dispatch(rows, options, rates, soc, mode, sell)
                    signature = tuple(item[k] for k in ("energy", "cost", "wear", "export_kwh", "morning_kwh"))
                    if sell and not item["sell"] and signature in signatures:
                        continue
                    signatures.add(signature)
                    unique.append(dict(item, date=key))
            cache[token] = unique
        return cache[token]

    def choose(index, soc, used, prior_mode):
        key, rows, rates = dates[index]
        month = key[:7]
        available = max(0., quotas[month] - used)
        paths = []
        for item in candidates(index, soc):
            exp = item["export_kwh"]
            value = exp * rates["price"] + min(exp, available) * (rates["bonus"] + rates["fine"])
            value -= item["cost"] + item["wear"]
            if index + 1 == len(dates):
                value += (max(0., item["energy"] - floor) - max(0., initial - floor)) * terminal
                tail = []
            else:
                next_used = used + exp if dates[index + 1][0][:7] == month else 0.
                future, tail = choose(index + 1, item["energy"], next_used, item["s"])
                value += future
            paths.append((value, item, tail))
        best = max(paths, key=lambda path: round(path[0], 6))
        keep = next((path for path in paths if path[1]["s"] == prior_mode and not path[1]["sell"]), paths[0])
        advantage = max(0., best[0] - keep[0])
        length = calendar.monthrange(int(key[:4]), int(key[5:7]))[1]
        threshold = options.get("switch_threshold", 5) / length
        value, item, tail = keep if advantage <= threshold + 1e-8 else best
        return value, [dict(item, delta=advantage, threshold=threshold,
                            held=item is keep[1], baseline=keep[1]["s"]), *tail]

    _, result["days"] = choose(0, initial, 0., prior if prior in MODES else 0)
    return result


class DailyPlanner:
    """Local-day scheduling follows the coordinator, independent of open panels."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.plan = None
        self._prior = None
        self._lock = asyncio.Lock()
        self._task = self._unsubscribe = None
        self._stopped = False

    def start(self):
        self._unsubscribe = self.coordinator.async_add_listener(self.check)
        self.check()

    def stop(self):
        self._stopped = True
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        if self._task and not self._task.done():
            self._task.cancel()

    def check(self):
        """Schedule at most one successful plan per date. Retry after gaps."""
        co = self.coordinator
        if (self._stopped or co.weather_error or not co.data
                or self._task and not self._task.done()):
            return
        today = datetime.now(co.tz).date().isoformat()
        if self.plan and self.plan["date"] == today:
            from .balance import reserve_snapshot, settings
            try:
                current = reserve_snapshot(co, settings(co.config))
            except Exception:
                _LOGGER.exception("Cannot check the reserve source")
                self.plan = None
                return
            if (self.plan["days"] or self.plan.get("reserve_source") == "unavailable") and all(
                self.plan.get(k) == v for k, v in current.items()
            ):
                return
        self._task = co.hass.async_create_task(self.refresh())

    async def refresh(self, report=None):
        from .balance import optimizer_inputs, settings

        async with self._lock:
            co = self.coordinator
            if self._stopped or co.weather_error or not co.data:
                return None
            try:
                now = datetime.now(co.tz)
                options = settings(co.config)
                inputs = report if report is not None else await optimizer_inputs(co, now)
                if report is not None and report["today"] != now.date().isoformat():
                    return None
                if self.plan and self.plan["date"] != now.date().isoformat():
                    yesterday = (now.date() - timedelta(days=1)).isoformat()
                    self._prior = (self.plan["days"][0]["s"] if self.plan["date"] == yesterday
                                   and self.plan["days"] else None)
                profiles = co.data.get("power_profiles_by_date", {})
                effective = dict(options, reserve_pct=inputs.get("reserve_pct", options["reserve_pct"]))
                plan = await co.hass.async_add_executor_job(
                    calculate, now, profiles, effective, inputs, self._prior)
                plan["reserve_source"] = inputs.get("reserve_source", "manual")
                plan["reserve_entity"] = inputs.get("reserve_entity")
                plan["reserve_pct"] = effective["reserve_pct"]
                if (self._stopped or co.weather_error or datetime.now(co.tz).date() != now.date()
                        or settings(co.config) != options):
                    return None
                self.plan = plan
                return plan
            except Exception:
                _LOGGER.exception("Daily battery plan unavailable")
                return None
