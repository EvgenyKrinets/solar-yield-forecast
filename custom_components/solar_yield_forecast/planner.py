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
from uuid import uuid4

from .tariff import compare_sem, day_windows, rates_at
from .adaptive import bounded, evaluate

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


def _slots(date, now, points, options, profile, *, require_time=False):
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
        if type(power) not in (float, int) or not math.isfinite(power) or power < 0:
            return []
        if require_time and not point.get("time"):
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


def _dispatch(rows, options, rates, start, mode, morning, *, trace_start=None, control=None, flows=None):
    capacity = options["capacity"]
    floor = reserve_kwh(options)
    eff = math.sqrt(options["eff"] / 100)
    cap, inverter = options["cap"], options["inverter"]
    max_in, max_out = options["charge_kw"], options["limit"]
    share = SHARE.get(mode, 0)
    hold = mode in (4, 7) and rates["day"] > rates["night"] / eff**2 + options["wear"]
    target_w = round(1000 * share * cap)
    if control is not None:
        # SEM uses an absolute grid target and its own night schedule switch.
        target_w, hold = control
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
    imports = exports = cost = wear = sold = pv_kwh = grid_charge = discharged = 0.
    minimum = start
    minimum_end = None
    trace = None if trace_start is None else [[trace_start, 100 * start / capacity]]
    sales = []
    for i, (pv, load, dt, cheap, minute) in enumerate(rows):
        margin = min(cap, max(0., inverter - min(load, pv)))
        spare = pv - load
        priority = margin * share if control is None else min(margin, target_w / 1000)
        if soc < floor:
            priority = 0.
        charge = min(max(0., spare - priority), max_in, (capacity - soc) / dt / eff)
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
        if trace is not None:
            # All ends are integral epoch seconds even for a partial first slot.
            trace.append([round(trace[-1][0] + dt * 3600), 100 * soc / capacity])
        if soc < minimum:
            minimum = soc
            # The next physical interval starts at the local end of this one,
            # including the DST jump or repeat and a partial first interval.
            minimum_end = rows[i + 1][4] if i + 1 < len(rows) else 1440
        flow = spare - charge + out
        if flows is not None:
            flows.append((pv*dt, charge*dt, out*dt, min(margin, max(0., flow))*dt))
        imports += max(0., -flow) * dt
        cost += max(0., -flow) * dt * (rates["night"] if cheap else rates["day"])
        exports += min(margin, max(0., flow)) * dt
        discharged += out * dt
        wear += out * dt * options["wear"]
        pv_kwh += pv * dt
    min_time = None if minimum_end is None else f"{minimum_end // 60:02d}:{minimum_end % 60:02d}"
    return dict(s=mode, sell=bool(sales), morning_kwh=sold, morning_slots=sales,
                home_kwh=max(0., discharged - sold), min_time=min_time, soc_trace=trace,
                start_pct=100 * start / capacity, end_pct=100 * soc / capacity,
                min_pct=100 * minimum / capacity, pv=pv_kwh, import_kwh=imports,
                export_kwh=exports, grid_kwh=grid_charge, hold=hold,
                target_w=target_w, energy=soc, cost=cost, wear=wear)


def calculate(now, profiles, options, inputs, prior=None, sem=None):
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
        rows = _slots(day, now, profiles.get(key, []), options, profile,
                      require_time=sem is not None or inputs.get("night_policy", False))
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
    # The advisory trajectory is separate from the existing executable offer.
    # A model cap or IEC equivalent cannot authorize higher export.
    strict = sem is not None and options.get("permitted_kw", 0)>0
    if known and len(dates)>=2 and not result["below_reserve"]:
        constrained = bounded(options, inputs)
        if not strict or (
                inputs.get("adaptive_peer") and profile.get("source") == "meters"
                and all(v is not None for v in profile["hours"])
                and 0 < constrained["cap"] and sem[0] <= constrained["cap"]*1000
                and constrained["charge_kw"]>0):
            trajectory, summary = evaluate(
                dates, constrained, inputs, initial, quotas,
                sem=sem if strict else None, trace_start=now.timestamp() if strict else None)
            result["adaptive"] = summary
            if not strict and inputs.get("plan_card") and sem is None:
                # The adaptive winner is distinct from the legacy daily scenarios below.
                result["_card_day"] = trajectory[0]
            if strict:
                for d in trajectory:
                    d.update(baseline_w=sem[0], baseline=7 if sem[1] else 6,
                             held=d["target_w"] == sem[0], threshold=summary["threshold"],
                             delta=summary["gain"], morning_gain=None, morning_effect=None)
                result.update(days=trajectory, control=True)
                return result
    if strict:
        return result
    # Group identical end states. The terminal value is credited once, and
    # the same starting energy is deducted on every path.
    terminal = value_per_kwh(options, dates[-1][2])
    cache = {}
    strategies = [(mode, None) for mode in MODES]
    if sem is not None:
        # The first alternative is always the unmodified SEM target, even if
        # it isn't one of the advisor's presets. No forced sale or grid charge.
        baseline, hold = sem
        limit = min(170, math.floor(options["cap"] * 10))
        targets = dict.fromkeys((baseline, 0, limit // 2 * 100, limit * 3 // 4 * 100, limit * 100))
        strategies = [((7 if hold else 6) if watts else (4 if hold else 0), (watts, hold))
                      for watts in targets]
        result["control"] = True

    def candidates(index, soc):
        key, rows, rates = dates[index]
        token = index, soc
        if token not in cache:
            unique = []
            signatures = set()
            for mode, control in strategies:
                if control is None and floor >= options["capacity"] and mode != 0:
                    continue
                for sell in ((False, True) if control is None else (False,)):
                    if sell and (not known and index == 0 or soc <= floor):
                        continue
                    item = _dispatch(rows, options, rates, soc, mode, sell, control=control)
                    signature = tuple(item[k] for k in ("energy", "cost", "wear", "export_kwh", "morning_kwh"))
                    if sell and not item["sell"] and signature in signatures:
                        continue
                    signatures.add(signature)
                    unique.append(dict(item, date=key, _morning=sell))
            cache[token] = unique
        return cache[token]

    def choose(index, soc, used, prior_mode):
        key, rows, rates = dates[index]
        month = key[:7]
        available = max(0., quotas[month] - used)
        paths = []
        for item in candidates(index, soc):
            exp = item["export_kwh"]
            credit = exp * rates["price"] + min(exp, available) * (rates["bonus"] + rates["fine"])
            value = credit - (item["cost"] + item["wear"])
            if index + 1 == len(dates):
                value += (max(0., item["energy"] - floor) - max(0., initial - floor)) * terminal
                tail = []
            else:
                next_used = used + exp if dates[index + 1][0][:7] == month else 0.
                future, tail, future_credit = choose(index + 1, item["energy"], next_used, item["s"])
                value += future
                credit += future_credit
            paths.append((value, item, tail, credit))
        best = max(paths, key=lambda path: round(path[0], 6))
        keep = paths[0] if sem is not None else next(
            (path for path in paths if path[1]["s"] == prior_mode and not path[1]["sell"]), paths[0])
        advantage = max(0., best[0] - keep[0])
        length = calendar.monthrange(int(key[:4]), int(key[5:7]))[1]
        threshold = options.get("switch_threshold", 5) / length
        value, item, tail, credit = keep if advantage <= threshold + 1e-8 else best
        gain = effect = None
        if item["sell"]:
            # Isolate this morning's sale from a simultaneous mode change.
            # Candidates always try morning=False first for every mode.
            # Both paths already include their own re-optimized future days.
            other_value, other, other_tail, other_credit = next(
                p for p in paths if p[1]["s"] == item["s"] and not p[1]["sell"])
            actual, alternative = [item, *tail], [other, *other_tail]
            gain = value - other_value
            effect = {
                "export": credit - other_credit,
                "imports": sum(d["cost"] for d in alternative) - sum(d["cost"] for d in actual),
                "wear": sum(d["wear"] for d in alternative) - sum(d["wear"] for d in actual),
                "storage": (max(0., actual[-1]["energy"] - floor)
                            - max(0., alternative[-1]["energy"] - floor)) * terminal,
            }
        return value, [dict(item, delta=advantage, threshold=threshold,
                            held=item is keep[1], baseline=keep[1]["s"],
                            morning_gain=gain, morning_effect=effect), *tail], credit

    _, result["days"], _ = choose(0, initial, 0., prior if prior in MODES else 0)
    # Only replay the selected days, avoiding a trace for every candidate.
    # A morning attempt can change grid charging even with no actual sale.
    stamp, soc = now.timestamp(), initial
    for day, (_, rows, rates) in zip(result["days"], dates):
        if sem is not None:
            day["baseline_w"] = sem[0]
        flows = ([] if sem is None and inputs.get("plan_card")
                 and "_card_day" not in result else None)
        trace = _dispatch(rows, options, rates, soc, day["s"], day.pop("_morning"),
                          trace_start=stamp, control=(day["target_w"], sem[1]) if sem else None,
                          flows=flows)["soc_trace"]
        if flows is not None:
            result["_card_day"] = dict(day, _flows=flows)
        day["soc_trace"] = trace
        stamp, soc = trace[-1][0], day["energy"]
    if "_card_day" in result:
        result["_card_rows"] = [rows for _, rows, _ in dates[:2]]
    return result


def _daylight_until(now, points):
    """Bound a 30-minute offer to consecutive daylight slots on this date."""
    midnight = datetime.combine(now.date(), time(), now.tzinfo)
    start = midnight.timestamp()
    end = (midnight + timedelta(days=1)).timestamp()
    if not isinstance(points, (tuple, list)) or len(points) != (end - start) / 900:
        return None
    index = int((now.timestamp() - start) // 900)
    for i in range(index, min(index + 3, len(points))):
        slot = start + i * 900
        point = points[i]
        power = point.get("power_w")
        midpoint = datetime.fromisoformat(point["time"])
        if (midpoint.tzinfo is None or abs(midpoint.timestamp() - slot - 450) > 1
                or type(power) not in (int, float) or not math.isfinite(power) or power < 0):
            return None
        if power < 100:
            return slot
    return min(end, now.timestamp() + 1800)


def _soc_drift(trace, stamp, actual):
    """Interpolate the predicted SOC, including the partial first quarter."""
    start, level = trace[0]
    for end, following in trace[1:]:
        if start <= stamp <= end:
            return abs(actual - (level + (following - level) * (stamp - start) / (end - start)))
        start, level = end, following
    return math.inf


class DailyPlanner:
    """Local-day scheduling follows the coordinator, independent of open panels."""

    weather_contract = 2
    weather_hold_seconds = 30
    master_contract = 1
    telemetry_contract = 1

    def sem_policy(self, manager):
        from .dispatch import offer
        try:
            return offer(self,manager,datetime.now(self.coordinator.tz))
        except (KeyError,AttributeError,ValueError,TypeError,IndexError,OverflowError,OSError):
            return None

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.plan = None
        self._recommendation = self._previous = None
        self._prior = None
        self._lock = asyncio.Lock()
        self._task = self._unsubscribe = None
        self._stopped = False
        self._sem_task = self._control = self._failure = None
        self._attempt = None
        self._advice_key = self._last_advice = None

    def _signal(self, now):
        """Use measured PV only for a recent downside, never invent clipped PV."""
        co = self.coordinator
        pairs = getattr(co, "live_comparisons", ())[-3:]
        try:
            ratios = [p["actual_kw"]/p["forecast_interval_mean_kw"] for p in pairs
                      if 0 <= now.timestamp()-datetime.fromisoformat(p["time"]).timestamp() < 1200
                      and p["forecast_interval_mean_kw"] >= 1]
            if len(ratios)>=2 and max(ratios)<.8:
                return max(.3, round(max(ratios)*10)/10)
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
        return 1.

    def _advice_state(self, now, options):
        from .balance import _live_soc
        co = self.coordinator
        return ((co.data or {}).get("weather_revision"), self._signal(now), _live_soc(co,options),
                getattr(self.sem_manager(),"telemetry_contract",None))

    def start(self):
        self._unsubscribe = self.coordinator.async_add_listener(self.check)
        self.check()

    def plan_card(self, manager, options, proposal):
        """Return a compact, read-only view of already computed recommendations."""
        from .plan_view import current_plan

        return current_plan(self, manager, options, proposal, datetime.now(self.coordinator.tz))

    def stop(self):
        self._stopped = True
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        if self._task and not self._task.done():
            self._task.cancel()
        if self._sem_task and not self._sem_task.done():
            self._sem_task.cancel()
        self._control = None

    def check(self):
        """Schedule at most one successful plan per date. Retry after gaps."""
        self.request_sem_plan()
        co = self.coordinator
        if (self._stopped or co.weather_error or not co.data
                or self._task and not self._task.done()):
            return
        now = datetime.now(co.tz)
        today = now.date().isoformat()
        if self.plan and self.plan["date"] == today:
            from .balance import reserve_snapshot, settings
            try:
                options = settings(co.config)
                current = reserve_snapshot(co, options)
                signal = self._advice_state(now, options)
            except Exception:
                _LOGGER.exception("Cannot check the reserve source")
                self.plan = None
                return
            if (self.plan["days"] or self.plan.get("reserve_source") == "unavailable") and all(
                self.plan.get(k) == v for k, v in current.items()
            ):
                old = self._advice_key
                age = now.timestamp()-(self._last_advice or 0)
                if old and age < 900:
                    stable = signal[:2] == old[:2] and signal[3:] == old[3:] and (
                        signal[2] == old[2] or signal[2] is not None and old[2] is not None
                        and abs(signal[2]-old[2])<2)
                    if stable or age<60:
                        return
        self._task = co.hass.async_create_task(self.refresh())

    def sem_manager(self):
        """Only pair one loaded station with one loaded manager."""
        co = self.coordinator
        data = getattr(co.hass, "data", {})
        sites = data.get("solar_yield_forecast")
        managers = data.get("sungrow_grid_pid")
        if (not self._stopped and isinstance(sites, dict) and len(sites) == 1
                and sites.get(co.entry.entry_id) is co and isinstance(managers, dict)
                and len(managers) == 1):
            return next(iter(managers.values()))
        return None

    def _source_status(self, manager, now):
        """Only paired v2 peers can distinguish a checked source from an outage."""
        co = self.coordinator
        data = co.data or {}
        contract = getattr(manager, "weather_contract", 1)
        status = {"version": 1, "weather": "missing", "accepted": False}
        if type(contract) is not int or contract not in (1, 2):
            return status
        status["weather_contract"] = contract
        try:
            if contract == 2:
                raw = data.get("weather_checked_at")
                if not raw or not data.get("weather_revision"):
                    return status
            else:
                raw = data.get("weather_updated_at") or getattr(co, "weather_updated_at", None)
            checked = datetime.fromisoformat(raw)
            if checked.tzinfo is None:
                return status
            status["updated"] = checked.timestamp()
            age = now.timestamp() - status["updated"]
            failure = co.weather_error
            if failure or not getattr(co, "last_update_success", True):
                status["weather"] = "error"
                if (contract == 2 and isinstance(failure, dict)
                        and failure.get("stage") == "forecast_weather"
                        and data.get("weather_status") == "stale"):
                    failed = datetime.fromisoformat(failure["failed_at"])
                    if failed.tzinfo and checked <= failed <= now:
                        status["weather"] = "cached" if age < 10800 else "expired"
            elif age < 0:
                status["weather"] = "clock"
            elif data.get("weather_status", "fresh") != "fresh":
                status["weather"] = "source"
            elif (contract == 2 and 3600 <= age < 3600 + self.weather_hold_seconds
                  and getattr(manager, "weather_hold_seconds", None) == self.weather_hold_seconds
                  and getattr(co, "_forecast_request", None)
                  and co._forecast_request[0] == raw
                  and 0 <= now.timestamp() - co._forecast_request[1] < self.weather_hold_seconds):
                status["weather"] = "checking"
            elif age >= (3600 if contract == 2 else 1800):
                status["weather"] = "age"
            else:
                status["weather"] = "fresh"
            if status["weather"] in ("fresh", "cached", "checking"):
                mode, status["weather"] = status["weather"], "profile"
                points = data.get("power_profiles_by_date", {}).get(now.date().isoformat())
                until = _daylight_until(now, points)
                if until is not None:
                    status["weather"] = mode
                    status["until"] = until
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError, OSError):
            pass
        return status

    def display_status(self, manager):
        """Read-only evidence for the dashboards. Never request or renew a plan."""
        if manager is None or manager is not self.sem_manager():
            return None
        co = self.coordinator
        now = datetime.now(co.tz)
        status = self._source_status(manager, now)
        status.pop("until", None)
        if getattr(manager, "model_status", None) == "active":
            offer = self.sem_plan(manager)
            status["accepted"] = bool(
                offer and offer.get("revision")
                and offer["revision"] == getattr(manager, "model_revision", None)
                and offer["baseline_w"] == manager.params.get("export_target")
                and offer["target_w"] == getattr(manager, "model_target_w", None)
                and offer["gain"] == getattr(manager, "model_gain", None)
                and offer["expires_at"] == getattr(manager, "model_expires_at", None)
            )
        return status

    def _snapshot(self):
        """Read only current in-memory HA state. Return a reason on any gap."""
        from .balance import _read_percent, reserve_snapshot, settings

        co = self.coordinator
        try:
            manager = self.sem_manager()
            if manager is None:
                return "binding"
            master = getattr(manager,"master_contract",None)==1
            if not getattr(manager, "model_enabled", False) or (not master and not manager.enabled) or manager.forced:
                return "disabled"
            now = datetime.now(co.tz)
            stamp = now.timestamp()
            source = self._source_status(manager, now)
            mode = source["weather"]
            if mode not in ("fresh", "cached", "checking"):
                return "weather"
            contract = source["weather_contract"]
            checked = source["updated"]
            until = source.get("until")
            if until is None:
                return "weather"
            if until <= stamp:
                return "night"
            if master and getattr(manager,"telemetry_contract",None)==1:
                from .dispatch import _dark_at_site
                if _dark_at_site(co.config,stamp):
                    return "night"
            options = settings(co.config)
            if master and not options.get("permitted_kw"):
                return "target"
            if options.get("permitted_kw",0)>0:
                from .balance import hardware_snapshot
                telemetry = hardware_snapshot(co.hass)
                if (getattr(manager, "adaptive_contract", None) != 1 or contract != 2
                        or telemetry.get("inverter_cap_kw",0)<=0 or telemetry.get("charge_cap_kw",0)<=0):
                    return "target"
                options["cap"] = min(options["cap"], options["permitted_kw"], telemetry["inverter_cap_kw"])
            if compare_sem(co.hass, co.tz, options, now.date()) != "match":
                return "tariff"
            base = manager.params.get("export_target")
            if (type(base) not in (int, float) or not 0 <= base <= min(17000, options["cap"] * 1000)
                    or base % 100):
                return "target"
            soc_id = manager.setting("soc_entity")
            reserve_id = manager.setting("reserve_soc_entity")
            if (not soc_id or not reserve_id or soc_id == reserve_id
                    or options.get("soc_sensor") and options["soc_sensor"] != soc_id
                    or options.get("reserve_sensor") and options["reserve_sensor"] != reserve_id):
                return "binding"
            reserve = reserve_snapshot(co, options)
            options["reserve_pct"] = reserve["reserve_pct"]
            soc = _read_percent(co.hass, soc_id, "sensor.")
            if master and getattr(manager, "telemetry_contract", None) is not None:
                from .dispatch import verified_battery
                if not verified_battery(manager, now, soc, reserve):
                    return "battery"
            state = co.hass.states.get(soc_id)
            reported = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
            if (reserve["reserve_source"] not in ("sem", "entity") or reserve["reserve_entity"] != reserve_id
                    or soc is None or not reported or reported.tzinfo is None
                    or not 0 <= stamp - reported.timestamp() <= 600
                    or soc * options["capacity"] / 100 < reserve_kwh(options) - 1e-8):
                return "battery"
            if mode in ("cached", "checking"):
                points = co.data["power_profiles_by_date"][now.date().isoformat()]
                if not _slots(now.date(), now, points, options, None, require_time=True):
                    return "weather"
            limit = 10800 if mode == "cached" else 3600 if contract == 2 else 1800
            if (contract == 2 and mode != "cached"
                    and getattr(manager, "weather_hold_seconds", None) == self.weather_hold_seconds):
                # The original lease never exceeds 30 min. Beyond the hourly
                # boundary it is only usable as an acknowledged, frozen hold.
                limit += self.weather_hold_seconds
            sem = int(base), (manager.effective_night if master else manager.tariff_enabled)
            key = (id(manager), now.date(), soc_id, reserve_id, sem, options, contract,
                   "fresh" if mode == "checking" else mode,
                   checked if contract == 2 else None, co.data.get("weather_revision"))
            return dict(key=key, now=now, sem=sem, options=options, reserve=reserve,
                        soc=soc, weather=checked, mode=mode, contract=contract,
                        downside=self._signal(now) if options.get("permitted_kw") else 1.,
                        until=min(until, checked + limit))
        except Exception:
            return "error"

    def _status(self, snapshot):
        if isinstance(snapshot, str):
            return snapshot
        if snapshot["mode"] == "cached":
            return "cached"
        if snapshot["mode"] == "checking" and not self._control:
            return "weather"
        if self._failure:
            return self._failure
        if not self._control:
            return "pending"
        saved, plan = self._control
        stamp = snapshot["now"].timestamp()
        if not saved["now"].timestamp() <= stamp < saved["until"]:
            return "pending"
        if self._holding(snapshot):
            manager = self.sem_manager()
            if (getattr(manager, "model_status", None) != "active"
                    or not plan.get("revision") or manager.model_revision != plan["revision"]
                    or manager.model_expires_at != saved["until"] or snapshot["until"] < saved["until"]
                    or manager.model_target_w != plan["days"][0]["target_w"]):
                return "weather"
        elif saved["key"] != snapshot["key"]:
            return "pending"
        if _soc_drift(plan["days"][0]["soc_trace"], stamp, snapshot["soc"]) >= 5:
            return "pending"
        return "active"

    def _holding(self, snapshot):
        """Keep only the same unexpired offer through HTTP and its short handoff."""
        if not self._control or snapshot["contract"] != 2:
            return False
        saved, _ = self._control
        if saved["key"] == snapshot["key"]:
            return snapshot["mode"] == "checking"
        # Successful poll. Cover the scheduler tick before the replacement
        # calculation completes, only if all model inputs and content still match.
        age = snapshot["now"].timestamp() - saved["weather"]
        return (snapshot["mode"] == "fresh" and saved["contract"] == 2
                and 3600 <= age < 3600 + self.weather_hold_seconds
                and snapshot["weather"] > saved["weather"]
                and saved["key"][:-2] == snapshot["key"][:-2]
                and saved["key"][-1] == snapshot["key"][-1])

    @property
    def control_reason(self):
        return self._status(self._snapshot())

    @property
    def control_plan(self):
        return self._control[1] if self.control_reason == "active" else None

    def sem_plan(self, manager):
        """Return a short-lived offer only. Never schedule work in SEM's read path."""
        if manager is None or manager is not self.sem_manager():
            return None
        current = self._snapshot()
        if self._status(current) == "cached":
            # Read-only baseline signal, never an optimizer recommendation or a lease.
            return dict(version=2, mode="cached", checked_at=current["weather"],
                        source=self.coordinator.entry.entry_id, date=current["now"].date().isoformat(),
                        valid_until=current["until"], baseline_w=current["sem"][0],
                        reserve_pct=current["reserve"]["reserve_pct"])
        if self._status(current) != "active":
            return None
        saved, plan = self._control
        day = plan["days"][0]
        evidence = ({"mode": "checking" if self._holding(current) else "fresh",
                     "checked_at": saved["weather"]}
                    if saved["contract"] == 2 else {})
        if saved["options"].get("permitted_kw"):
            evidence.update(adaptive=1, authorized_w=int(plan["adaptive"]["cap_kw"]*1000))
        return dict(version=saved["contract"], **evidence, revision=plan.get("revision"),
                    source=self.coordinator.entry.entry_id, date=day["date"],
                    issued_at=saved["now"].timestamp(), expires_at=min(saved["until"], current["until"]),
                    target_w=day["target_w"], baseline_w=day["baseline_w"],
                    reserve_pct=plan["reserve_pct"], soc_pct=saved["soc"],
                    gain=0. if day["held"] else day["delta"], day=day)

    def request_sem_plan(self):
        """Coalesce coordinator and SEM requests, including early SOC drift."""
        if self._stopped:
            return
        current = self._snapshot()
        running = self._sem_task and not self._sem_task.done()
        if isinstance(current, str) or current["mode"] == "cached":
            # OFF must also invalidate an outstanding Recorder/executor job.
            # Otherwise a fast OFF -> ON can publish a pre-toggle answer.
            if running:
                self._sem_task.cancel()
                self._sem_task = None
            self._control = self._failure = self._attempt = None
            return
        if current["mode"] == "checking":
            if running:
                self._sem_task.cancel()
                self._sem_task = None
            if self._status(current) != "active":
                self._control = None
            return
        if running:
            return
        stamp = current["now"].timestamp()
        if self._status(current) == "active":
            saved, plan = self._control
            # A lease issued exactly at minute 30 can end at the next poll.
            # Recalculate once while the source is still fresh, never renew in a hold.
            near_poll = (current["contract"] == 2 and 3480 <= stamp - current["weather"] < 3600
                         and saved["now"].timestamp() < current["weather"] + 3480
                         and saved["until"] < current["until"])
            due = (current["options"].get("permitted_kw") and (
                stamp-saved["now"].timestamp()>=900 or current["downside"]!=saved["downside"]))
            if (saved["weather"] == current["weather"] and not near_poll and not due
                    and _soc_drift(plan["days"][0]["soc_trace"], stamp, current["soc"]) < 2):
                return
        else:
            self._control = None
        token = current["key"], current["weather"]
        if self._attempt and self._attempt[0] == token and 0 <= stamp - self._attempt[1] < 60:
            return
        self._attempt = token, stamp
        self._failure = None
        self._sem_task = self.coordinator.hass.async_create_task(self._refresh_sem(current))

    async def _refresh_sem(self, snapshot):
        from .balance import optimizer_inputs

        co = self.coordinator
        now, options = snapshot["now"], snapshot["options"]
        try:
            profiles = {}
            for i in range(3):
                date = now.date() + timedelta(days=i)
                if compare_sem(co.hass, co.tz, options, date) != "match":
                    break
                profiles[date.isoformat()] = co.data["power_profiles_by_date"].get(date.isoformat())
            inputs = await optimizer_inputs(co, now)
            manager = self.sem_manager()
            inputs.update(snapshot["reserve"], live_soc=snapshot["soc"],
                          adaptive_peer=getattr(manager,"adaptive_contract",None)==1,
                          prior_target=getattr(manager,"model_target_w",None),
                          dead_band=getattr(manager,"params",{}).get("dead_band",0),
                          downside=snapshot["downside"])
            plan = await co.hass.async_add_executor_job(
                calculate, now, profiles, options, inputs, None, snapshot["sem"])
            current = self._snapshot()
            if not isinstance(current, str) and current["mode"] == "checking":
                return
            if (isinstance(current, str) or current["key"] != snapshot["key"]
                    or current["weather"] != snapshot["weather"]):
                self._control = None
                return
            if not plan["days"]:
                self._failure = "weather"
                return
            plan.update(snapshot["reserve"])
            # Opaque identity of this complete calculation, including future SOC.
            # No effect on the offer lifetime, dispatch, or control decisions.
            plan["revision"] = uuid4().hex
            self._control = snapshot, plan
        except Exception:
            self._control = None
            self._failure = "error"
            _LOGGER.exception("SEM export plan unavailable")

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
                revision = co.data.get("weather_revision")
                profiles = co.data.get("power_profiles_by_date", {})
                effective = dict(options, reserve_pct=inputs.get("reserve_pct", options["reserve_pct"]))
                contract = getattr(self.sem_manager(), "telemetry_contract", None)
                inputs = dict(inputs, downside=self._signal(now), start_stamp=now.timestamp(), plan_card=True,
                              night_policy=type(contract) is int and contract == 1)
                plan = await co.hass.async_add_executor_job(
                    calculate, now, profiles, effective, inputs, self._prior)
                plan["weather_revision"] = revision
                plan["dispatch_options"] = options
                plan["dispatch_id"] = uuid4().hex
                profile = inputs.get("load_profile",{})
                plan["complete_load"] = (profile.get("source")=="meters" and len(profile.get("hours",()))==24
                                         and all(type(v) in (int, float) and math.isfinite(v) and v >= 0
                                                 for v in profile["hours"]))
                plan["reserve_source"] = inputs.get("reserve_source", "manual")
                plan["reserve_entity"] = inputs.get("reserve_entity")
                plan["reserve_pct"] = effective["reserve_pct"]
                if (self._stopped or co.weather_error or datetime.now(co.tz).date() != now.date()
                        or settings(co.config) != options or revision != (co.data or {}).get("weather_revision")):
                    return None
                day = plan.pop("_card_day", None)
                rows = plan.pop("_card_rows", None)
                if day and rows:
                    # Never let a presentation failure suppress a dispatch decision.
                    try:
                        from .plan_view import recommendation

                        card = recommendation(now, plan, day, rows)
                        self._previous, self._recommendation = self._recommendation, card
                    except Exception:
                        _LOGGER.exception("Cannot summarize Solar recommendation")
                self.plan = plan
                self._last_advice = now.timestamp()
                self._advice_key = self._advice_state(now, options)
                return plan
            except Exception:
                _LOGGER.exception("Daily battery plan unavailable")
                return None
