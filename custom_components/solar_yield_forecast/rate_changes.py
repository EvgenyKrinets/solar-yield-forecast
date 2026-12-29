"""Compare publications, independently of fetching, notification and UI code."""
from __future__ import annotations

from datetime import date

from .israel_rates import prices
from .tariff import rates_at, save_rates

FIELDS = ("energy", "fee", "vat")


def signature(row):
    return "|".join(row[k] for k in ("effective", *FIELDS))


def suggestions(rows, state, balance, today):
    """First current reading is a silent baseline. Include announced future changes.

    Walk announcements in order on a copy of the calendar. An increase in one
    month followed by a return to today's rate must show both transitions.
    """
    prefs = balance["tariff_watch"]
    previous = state.get("current", rows[0])
    if previous["effective"] > rows[0]["effective"]:
        raise ValueError("Publication index went backwards")
    pending = {signature(p["row"]): p for p in state.get("pending", [])}
    proposals = []
    projected = balance
    for index, row in enumerate(rows):
        key = signature(row)
        changed = [f for f in FIELDS if previous[f] != row[f]]
        if index == 0 and key in pending:
            changed = pending[key]["changed"]
        previous = row
        if not changed or key in state.get("ignored", []):
            continue
        start = row["effective"]
        target = prices(row, prefs["day_discount"], prefs["night_discount"])
        # Never silently replace unrelated negotiated prices.
        if "vat" not in changed:
            if "energy" not in changed:
                target.pop("day")
                target.pop("night")
            if "fee" not in changed:
                target.pop("fine")
        active = rates_at(projected, start)
        diff = {k: v for k, v in target.items() if v != active[k]}
        if not diff and "vat" not in changed:
            continue
        # Never round an effective date back into a previously billed month.
        safe = (date.fromisoformat(start).day == 1 and bool(diff)
                and not any(start < d <= today.isoformat() for d in balance.get("rates", {})))
        proposal = {"row": row, "changed": changed, "updates": diff,
                    "before": {k: active[k] for k in diff}, "safe": safe}
        proposals.append(proposal)
        if safe:
            projected = apply_prices(projected, proposal)
    return proposals


def apply_prices(balance, proposal):
    """Only the reviewed month and displayed price fields may change."""
    day = proposal["row"]["effective"]
    active = rates_at(balance, day)
    if (not proposal["safe"] or date.fromisoformat(day).day != 1
            or not set(proposal["updates"]) <= {"day", "night", "fine"}
            or any(active[k] != v for k, v in proposal["before"].items())):
        raise ValueError("Review required")
    values = {k: active[k] for k in ("day", "night", "fine", "price", "bonus")}
    values.update(proposal["updates"], effective=day, prices_only=True)
    return {**balance, **save_rates(balance, values)}
