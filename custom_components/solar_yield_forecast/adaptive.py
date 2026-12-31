"""Rolling battery simulation. No Home Assistant calls, journal or device services.

All row energies are AC at the house except stored energy and headroom (DC).
Tariff changes are already split within a quarter by the caller.
"""
from __future__ import annotations

from collections import defaultdict
from math import floor, isfinite, sqrt


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def _room(pv, load, cap, inverter):
    return min(cap, max(0., inverter - min(pv, load)))


def _constraints(options):
    size = options["capacity"]
    reserve = max(0., size - options["usable"], size * options["reserve_pct"] / 100)
    eta = sqrt(options["eff"] / 100)
    if (not all(finite(x) and x >= 0 for x in (
            size, reserve, eta, options["charge_kw"], options["limit"], options["inverter"],
            options["cap"], options["wear"])) or not size or reserve > size or not 0 < eta <= 1):
        raise ValueError("Invalid battery settings")
    return size, reserve, eta


def _goals(dates, options, size, reserve, eta, pct, high, capture):
    """Integrate the solar surplus and the following *actual* tariff window."""
    cap, inverter = options["cap"], options["inverter"]
    normal = max(reserve, size * pct / 100)
    result = []
    for index, (key, rows, rates) in enumerate(dates):
        first = next((i for i, x in enumerate(rows) if x[0] > .1), len(rows))
        last = next((i for i in reversed(range(len(rows))) if rows[i][0] > .1), -1)
        peak = len(rows)
        excess = potential = 0.
        for i, (pv, load, dt, _, _) in enumerate(rows):
            spare = max(0., pv-load)
            above = min(options["charge_kw"], max(0., spare - _room(pv, load, cap, inverter)))
            if above > .01:
                peak = min(peak, i)
            excess += above * dt * eta
            potential += min(options["charge_kw"], spare) * dt * eta
        # A complete following day covers both a normal discount window and
        # a weekend with no discount. Do not fabricate the end of the horizon.
        following = rows[last + 1:]
        tomorrow = dates[index+1][1] if index+1 < len(dates) else []
        evening = buffer = morning = tomorrow_pv = 0.
        discount = None
        bridge = False
        for pv, load, dt, cheap, minute in following + tomorrow:
            if pv > load and pv > .1:
                break
            if cheap:
                if discount is None:
                    discount = minute
                bridge = True
                continue
            need = min(options["limit"], max(0., inverter-pv), max(0., load-pv))
            if bridge:
                morning += need * dt
            else:
                evening += need * dt
            h = minute//60
            if high and finite(high[h]):
                buffer += max(0., high[h]-load) * dt
        for pv, load, dt, _, _ in tomorrow:
            tomorrow_pv += min(options["charge_kw"], max(0., pv-load)) * dt * eta
        # Keep a modest forecast cushion if tomorrow has little recoverable PV.
        risk = min(.1*size, max(0., (evening+morning)/eta - .8*tomorrow_pv)) if tomorrow else 0.
        required = (evening + morning + buffer) / eta + risk
        goal = min(normal, reserve + required)
        reliable = capture * excess
        dawn = max(reserve, normal - reliable)
        result.append(dict(date=key, first=first, last=last, peak=peak,
                           surplus_dc=excess, reliable_dc=reliable, potential_dc=potential,
                           morning_pct=100*dawn/size, normal_pct=100*normal/size,
                           sunset_pct=100*goal/size, evening_kwh=evening,
                           buffer_kwh=buffer, morning_home_kwh=morning, risk_dc=risk,
                           discount_minute=discount, complete=bool(tomorrow)))
    return result


def _simulate(dates, options, start, quotas, *, target=None, hold=False, pct=90,
              high=None, capture=.8, release=False, trace_start=None, prior=None,
              trigger=0., allow_full=False, record_flows=False):
    """Simulate actual grid priority, with continuous SOC across the local dates."""
    size, reserve, eta = _constraints(options)
    if not finite(start) or not 0 <= start <= size or not 0 <= pct <= 100:
        raise ValueError("Invalid stored energy")
    cap, inverter = options["cap"], options["inverter"]
    ceiling = max(reserve, size*pct/100)
    goals = _goals(dates, options, size, reserve, eta, pct, high, capture)
    used = defaultdict(float)
    soc, stamp = start, trace_start
    days = []
    flows = [] if record_flows else None
    last_target = prior
    changed = -1e10
    elapsed = 0.
    for index, (key, rows, rates) in enumerate(dates):
        goal = goals[index]
        month = key[:7]
        day_start = soc
        goal["free_dc"] = size-soc
        goal["carry_pct"] = 100*soc/size
        dawn, sunset = goal["first"], goal["last"]
        # Only surplus after load and AC headroom can be recovered. Account for
        # the consumption before clipping begins before suggesting any release.
        peak = goal["peak"]
        want = goal["sunset_pct"]*size/100
        pre_demand = sum(min(max(0., load-pv), options["limit"], max(0., inverter-pv))*dt/eta
                         for pv, load, dt, cheap, _ in rows[:peak] if not (cheap and hold))
        open_dc = min(size, max(reserve, soc-pre_demand))
        extra = max(0., open_dc - goal["morning_pct"]*size/100)
        room_needed = min(extra, goal["reliable_dc"])
        goal["release_dc"] = room_needed if dawn and peak < len(rows) else 0.
        # A separate counterfactual only. Don't discharge into a future deficit
        # or use power already committed to the house.
        sales = {}
        if (release is True or release == key) and goal["release_dc"] and dawn:
            remaining = min(goal["release_dc"], max(0., open_dc-max(reserve, want-goal["reliable_dc"]))) * eta
            for j in reversed(range(dawn)):
                pv, load, dt, cheap, _ = rows[j]
                if remaining <= 1e-8:
                    break
                if pv > load:
                    continue
                house = (load-pv)*dt if hold and cheap else 0.
                sell = min(max(0., remaining-house), max(0., min(
                    cap, inverter-load, options["limit"]-load+pv))*dt)
                if sell:
                    sales[j] = sell
                    remaining -= sell+house
        charged = delivered = imports = exports = wear = cost = clipped = gross = 0.
        sold = base_bill = solar = cheap_import = 0.
        low, min_time, end_sun = soc, None, None
        initial_target = None
        trace = None if stamp is None else [[stamp, 100*soc/size]]
        future_excess = goal["reliable_dc"]
        future_pv = goal["potential_dc"]
        for i, (pv, load, dt, cheap, minute) in enumerate(rows):
            price = rates["night"] if cheap else rates["day"]
            room = _room(pv, load, cap, inverter)
            spare = pv-load
            excess = min(options["charge_kw"], max(0., spare-room))
            future_excess = max(0., future_excess - capture*excess*eta*dt)
            future_pv = max(0., future_pv - min(options["charge_kw"], max(0., spare))*eta*dt)
            if target is None:
                need = max(0., want-soc-future_excess)
                # Allocate additional charge only to meet the expensive-hours
                # requirement. Leave room for forecast clipping later in the day.
                urgent = max(0., want-soc-.8*future_pv)
                share = min(1., need/max(.001, future_pv-future_excess+max(0., spare-excess)*eta*dt))
                requested = max(urgent/(dt*eta), share*max(0., spare-excess))
                priority = cap if need < .05 else min(room, max(0., spare-excess-requested))
                watts = min(17000, floor(max(0., priority)*10+1e-8)*100)
                # Model an absolute SEM grid target. Avoid chatter across clouds.
                if (last_target is not None and last_target <= 1000*cap
                        and (abs(watts-last_target)<max(300, trigger) or elapsed-changed < 900)):
                    watts = last_target
                if last_target != watts:
                    changed = elapsed
                last_target = watts
            else:
                watts = target
            if initial_target is None:
                initial_target = watts
            priority = min(room, watts/1000) if soc >= reserve else 0.
            charge = min(options["charge_kw"], max(0., spare-priority), (size-soc)/dt/eta)
            if target is None:
                # A grid target cannot force a hard charge ceiling. No intentional
                # top-up beyond the guide. Spill capture above it is separate.
                limit = max(0., ceiling-soc)/dt/eta
                charge = min(charge, max(limit, excess if allow_full else 0.))
            out = min(max(0., -spare), options["limit"], max(0., inverter-pv), max(0., soc-reserve)*eta/dt)
            if cheap and hold:
                out = 0.
            if i in sales:
                out = min(max(0., -spare)+sales[i]/dt, max(0., soc-reserve)*eta/dt,
                          options["limit"], max(0., inverter-pv))
                sold += max(0., out+spare)*dt
            soc += (charge*eta-out/eta)*dt
            if soc < min(day_start, reserve)-1e-7 or soc > size+1e-7:
                raise ValueError("Storage balance violation")
            soc = min(size, max(min(day_start, reserve), soc))
            if i == sunset:
                end_sun = soc
            if soc < low:
                low, min_time = soc, f"{minute//60:02d}:{minute%60:02d}"
            flow = spare-charge+out
            export = min(room, max(0., flow))*dt
            imported = max(0., -flow)*dt
            if flows is not None and index == 0:
                flows.append((pv*dt, charge*dt, out*dt, export))
            charged += charge*dt
            delivered += out*dt
            imports += imported
            cheap_import += imported if cheap else 0.
            cost += imported*price
            exports += export
            clipped += max(0., flow-room)*dt
            gross += load*dt
            base_bill += price*load*dt
            solar += pv*dt
            wear += out*dt*options["wear"]
            elapsed += dt*3600
            if trace is not None:
                stamp = round(stamp+dt*3600)
                trace.append([stamp, 100*soc/size])
        regular = min(exports, max(0., quotas[month]-used[month]))
        used[month] += exports
        goal["predicted_sunset_pct"] = 100*end_sun/size if end_sun is not None else None
        goal["next_pct"] = 100*soc/size
        days.append(dict(date=key, s=7 if hold else 6, sell=bool(sold), morning_kwh=sold,
                         morning_slots=[], grid_kwh=0., home_kwh=max(0., delivered-sold),
                         min_time=min_time, soc_trace=trace, start_pct=100*day_start/size,
                         end_pct=100*soc/size, min_pct=100*low/size, pv=solar, load=gross,
                         import_kwh=imports, export_kwh=exports, cheap_import=cheap_import,
                         target_w=initial_target, hold=hold, energy=soc, cost=cost, wear=wear,
                         out=delivered, charge=charged, clip=clipped, bill=base_bill,
                         losses=charged*(1-eta)+delivered*(1/eta-1), urban=regular*rates["bonus"],
                         sale=exports*rates["price"]+regular*rates["bonus"], goal=goal))
    if flows is not None:
        days[0]["_flows"] = flows
    totals = {k:sum(d[k] for d in days) for k in (
        "import_kwh", "export_kwh", "losses", "charge", "out", "cost", "sale", "wear",
        "urban", "clip", "bill", "morning_kwh", "pv", "load", "cheap_import")}
    fines = {key[:7]:rate["fine"] for key, _, rate in dates}
    fine = sum(max(0., quota-used[month])*fines[month] for month, quota in quotas.items())
    rates = dates[-1][2]
    # Equalise terminal energy by serving an identical virtual block of home
    # load down to the same reserve. No fictitious sale or paid grid recharge.
    unit = eta*max(0., min(rates["day"],rates["night"])-options["wear"])
    inventory = (soc-start)*unit
    expenses = options.get("annual", 0)*sum(x[2] for _, rows, _ in dates for x in rows)/8760
    cash = totals["bill"]-totals["cost"]+totals["sale"]-fine-totals["wear"]-expenses
    return dict(**totals, fine=fine, opening_pct=100*start/size, end_pct=100*soc/size,
                reserve_pct=100*reserve/size, stock=inventory, terminal_rate=unit,
                expenses=expenses, cash=cash, net=cash+inventory, days=days)


def evaluate(dates, options, inputs, start, quotas, *, sem=None, trace_start=None, comparisons=False):
    """Evaluate complete trajectories. Always include the feasible unchanged baseline."""
    size, reserve, eta = _constraints(options)
    downside = inputs.get("downside",1.)
    if 0 < downside < 1:
        key, rows, tariff = dates[0]
        elapsed, adjusted = 0., []
        for pv, load, dt, cheap, minute in rows:
            adjusted.append((pv*(1-(1-downside)*max(0.,1-elapsed/2)), load, dt, cheap, minute))
            elapsed += dt
        dates = [(key, adjusted, tariff), *dates[1:]]
    pct = options.get("solar_goal_pct", 90)
    if not finite(pct) or not 50 <= pct <= 100:
        raise ValueError("Invalid soft target")
    maximum = min(17000, floor(options["cap"]*10+1e-8)*100)
    configured, night = sem if sem else (maximum, None)
    if not 0 <= configured <= options["cap"]*1000:
        raise ValueError("Baseline exceeds permitted export")
    high = inputs.get("load_high")
    if not high or not any(finite(x) for x in high):
        high = None
    def run(**kw):
        return _simulate(dates, options, start, quotas, trace_start=trace_start,
                         record_flows=sem is None and not comparisons and inputs.get("plan_card"), **kw)

    def fixed(w, keep):
        return run(target=w, hold=keep)

    base = fixed(configured, bool(night))
    cases = {"base": base}
    holds = ([night] if night is not None and not comparisons and not inputs.get("night_preview")
             else [False, True])
    candidates = []
    for hold in holds:
        for band in (high, None) if high else (None,):
            # Compare the forecast with a more conservative load envelope.
            path = run(hold=hold, pct=pct, high=band, prior=inputs.get("prior_target"),
                       trigger=inputs.get("dead_band", 0))
            candidates.append(path)
            cases[("p75" if band else "mean")+("_hold" if hold else "")] = path
    # No intentional morning sale or grid charge is eligible here. For a
    # near tie prefer fewer cycles, then the existing target and demand buffer.
    threshold = max(.02, options.get("switch_threshold",5)/30)
    best = max(x["net"] for x in candidates)
    winner = min((x for x in candidates if x["net"] >= best-threshold),
                 key=lambda x:(round(x["out"], 4), round(x["charge"],4),
                               x["days"][0]["target_w"] != configured))
    if winner["net"] < base["net"] + threshold:
        winner = base
    selection = next(name for name, case in cases.items() if case is winner)
    if comparisons:
        cases.update(charge=fixed(0, False), charge_hold=fixed(0, True),
                     export=fixed(maximum, False), export_hold=fixed(maximum, True),
                     half=fixed(maximum//200*100, bool(night)),
                     three_quarters=fixed(maximum*3//400*100, bool(night)))
        for guide in (90,100):
            cases[f"guide{guide}"] = run(hold=True, pct=guide, high=high)
        cases["unexpected"] = run(hold=True, pct=pct, high=high, allow_full=True)
        counter = run(hold=True, pct=pct, high=high, release=True)
        cases["morning"] = counter
    # Publish only a short summary. Keep device-facing fields separate.
    # Always expose the meter-derived precaution, even when the unchanged
    # baseline wins. Distinguish the desired reserve from projected actual SOC.
    # Derive headroom from the chosen path's actual opening energy, including
    # after midnight. Keep the P75 requirement distinct from the prediction.
    goal = None
    for i, actual in enumerate(winner["days"]):
        if actual["goal"]["last"] < 0:
            continue
        metrics = actual["goal"]
        goal = dict(metrics)
        if high and not selection.startswith("p75"):
            buffered = _goals(dates[i:i+2], options, size, reserve, eta, pct, high, .8)[0]
            for key in ("buffer_kwh","sunset_pct"):
                goal[key] = buffered[key]
        break
    output = dict(selection=selection, cap_kw=options["cap"], goal=goal,
                  target_w=winner["days"][0]["target_w"], threshold=threshold,
                  gain=max(0., winner["net"]-base["net"]), high=bool(high),
                  base_w=configured, end_pct=winner["end_pct"], net=winner["net"],
                  export_kwh=winner["export_kwh"], import_kwh=winner["import_kwh"],
                  horizon=len(dates), guide=pct, free_dc=size-start,
                  carry_pct=winner["days"][0]["end_pct"],
                  load_source=inputs.get("load_profile",{}).get("source","fallback"),
                  permitted=bool(options.get("permitted_kw")), hold=winner["days"][0]["hold"])
    separate = inputs.get("night_policy", False)
    if not comparisons and sem is None and (options.get("permitted_kw",0) or separate) and len(dates)>=2:
        # This separate offer never authorizes an unbounded discharge. Keep normal
        # opportunity costs unless the model actually runs out of space.
        reference = run(hold=True,pct=pct,high=high)
        today = reference["days"][0]
        g = today["goal"]
        bright = next((d for d in reference["days"] if d["goal"]["last"]>=0), today)
        # Without an approved export path and measured charge headroom,
        # assume that every kWh could have been sold. Never infer a sale budget.
        hardware = inputs.get("hardware") or {}
        evidence = (options.get("permitted_kw",0), hardware.get("inverter_cap_kw"),
                    hardware.get("charge_cap_kw"))
        can_sell = not separate or all(finite(v) and v > 0 for v in evidence)
        lost = min(bright["clip"]*eta,bright["goal"]["release_dc"]) if can_sell else 0.
        need = max(.01, start-reserve)
        until_light = sum(x[2] for x in dates[0][1][:g["first"]])
        sale = run(hold=True,pct=pct,high=high,release=dates[0][0]) if can_sell and g["release_dc"]>0 else reference
        gain = sale["net"]-reference["net"]
        output["dispatch"] = dict(
            initial_pct=100*start/size, spill=min(1.,lost/need),
            essential_pct=min(100.,100*(reserve+(g["morning_home_kwh"]+g["buffer_kwh"])/eta+g["risk_dc"])/size),
            morning_dc=min(g["release_dc"],sale["days"][0]["morning_kwh"]/eta) if gain>=threshold else 0.,
            morning_gain=gain, dawn=(inputs.get("start_stamp") or 0)+until_light*3600)
        if separate:
            output["dispatch"]["hardware_ready"] = can_sell
    if comparisons:
        output["scenarios"] = {k:{f:v for f,v in r.items() if f!="days"} for k,r in cases.items()}
    return winner["days"], output


def bounded(options, inputs):
    """The administrative limit, meter readback and modeled cap are independent."""
    hardware = inputs.get("hardware") or {}
    limit = options.get("permitted_kw", 0)
    cap = min(options["cap"], hardware.get("inverter_cap_kw", options["cap"]))
    if limit:
        cap = min(cap, limit)
    return dict(options, cap=cap, charge_kw=min(options["charge_kw"],
                                              hardware.get("charge_cap_kw", options["charge_kw"])))


def _rolling_month(dates, options, inputs, start, quotas, sem):
    """Replan each local day with at most two future days, carrying physical SOC."""
    used = 0.
    energy = start
    path = []
    month, quota = next(iter(quotas.items()))
    for i in range(len(dates)):
        horizon = dates[i:i+3]
        # Only the remaining dates participate in this decision.
        available = max(0.,quota-used)*len(horizon)/(len(dates)-i)
        chosen, _ = evaluate(horizon, options, inputs, energy, {month:available}, sem=sem)
        day = chosen[0]
        path.append(day)
        energy, used = day["energy"], used+day["export_kwh"]
    _, _, eta = _constraints(options)
    rates = dates[-1][2]
    result = {k:sum(day[k] for day in path) for k in (
        "import_kwh","export_kwh","losses","charge","out","cost","wear","clip",
        "bill","morning_kwh","pv","load","cheap_import")}
    # The quota used by each rolling horizon is a forecast. Settle once for
    # the whole month, with separate Urban and missing-volume amounts.
    urban = min(used,quota)*rates["bonus"]
    sale = used*rates["price"]+urban
    fine = max(0.,quota-used)*rates["fine"]
    expenses = options.get("annual",0)*sum(x[2] for _, rows, _ in dates for x in rows)/8760
    cash = result["bill"]-result["cost"]+sale-fine-result["wear"]-expenses
    unit = eta*max(0.,min(rates["day"],rates["night"])-options["wear"])
    return dict(**result,urban=urban,sale=sale,fine=fine,expenses=expenses,cash=cash,
                terminal_rate=unit,opening_pct=path[0]["start_pct"],end_pct=path[-1]["end_pct"],
                reserve_pct=100*_constraints(options)[1]/options["capacity"],
                stock=(energy-start)*unit,net=cash+(energy-start)*unit)


def monthly(options, tz, year, payload, inputs, sem):
    """Run the same physics using the report's quarter-hour PV and household series.

    No device access. Rebuild all intervals, tariffs and constraints on the server.
    """
    import calendar
    from datetime import datetime, timedelta
    from .tariff import rates_at
    from .planner import _slots

    month = payload["month"]
    if type(month) is not int or not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise ValueError("Invalid period")
    count = calendar.monthrange(year,month)[1]
    start = datetime(year,month,1,tzinfo=tz)
    rows = payload["days"]
    if not isinstance(rows,list) or len(rows)!=count:
        raise ValueError("Incomplete month")
    cap = payload["cap"]
    opening = payload["opening"]
    if (not finite(cap) or not 0 < cap <= options["cap"] or not finite(opening)
            or not 0 <= opening <= options["capacity"]):
        raise ValueError("Invalid month assumptions")
    options = bounded(dict(options,cap=cap), inputs)
    size, reserve, _ = _constraints(options)
    if opening < reserve-1e-6:
        raise ValueError("Below reserve")
    dates = []
    for index, day_rows in enumerate(rows):
        local = start + timedelta(days=index)
        key = local.date().isoformat()
        if key < (options.get("commissioned") or "2000-01-01"):
            continue
        if (not isinstance(day_rows,list) or not 92 <= len(day_rows) <= 100
                or any(not isinstance(x,list) or len(x)!=2 or not all(
                    finite(n) and 0 <= n <= 10000 for n in x) for x in day_rows)):
            raise ValueError("Invalid quarters")
        points = [{"power_w":pv*1000} for pv,_ in day_rows]
        slots = _slots(local.date(),local,points,options,None)
        if not slots:
            raise ValueError("Invalid day length")
        offset = 0
        result = []
        for pv, _, dt, discount, minute in slots:
            result.append((pv,day_rows[offset//900][1],dt,discount,minute))
            offset += round(dt*3600)
        dates.append((key,result,rates_at(options,key)))
    if not dates:
        raise ValueError("Pre-commissioning month")
    quota = options[f"target{month}"]*len(dates)/count
    _, result = evaluate(dates,options,inputs,opening,{dates[0][0][:7]:quota},
                         sem=sem,comparisons=True)
    cases = result["scenarios"]
    rolling = cases["rolling"] = _rolling_month(dates,options,inputs,opening,{dates[0][0][:7]:quota},sem)
    cases["flexible"] = _rolling_month(dates,options,dict(inputs,night_preview=True),opening,
                                        {dates[0][0][:7]:quota},sem)
    # Report an adverse replay rather than hiding it behind hindsight.
    result["rolling_delta"] = rolling["net"]-cases["base"]["net"]
    result["flexible_delta"] = cases["flexible"]["net"]-cases["base"]["net"]
    result["release_delta"] = cases["morning"]["net"]-cases["p75_hold" if result["high"] else "mean_hold"]["net"]
    result["matched_pct"] = cases["base"]["reserve_pct"]
    result["has_manager"] = sem is not None
    result["high"] = bool(inputs.get("load_high") and any(finite(h) for h in inputs["load_high"]))
    result["threshold"] = max(.02, options.get("switch_threshold",5)*len(dates)/count)
    result["selection"] = "rolling" if result["rolling_delta"] >= result["threshold"] else "base"
    result["gain"] = max(0.,result["rolling_delta"]) if result["selection"] == "rolling" else 0.
    return result
