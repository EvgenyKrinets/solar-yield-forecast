"""Standalone cross-project regression. Pass a local Sungrow checkout as argv[1]."""

from datetime import datetime, time
from pathlib import Path
import sys
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from collections import Counter

from test_model import BASE  # bootstrap package without HA startup
from solar_yield_forecast.balance import aggregate
from solar_yield_forecast.tariff import (
    RATES, calendar_for, compare_sem, save_rates, sem_schedule,
)


def verify(root):
    sys.path.insert(0, str(root / "custom_components" / "sungrow_grid_pid"))
    from tariff import is_discount_time, schedule_snapshot

    tz = ZoneInfo("Asia/Jerusalem")
    hass = SimpleNamespace(config=SimpleNamespace(time_zone=str(tz)), data={})
    manager = SimpleNamespace(hass=hass, tariff_days={0, 1, 2, 3, 6}, tariff_enabled=False)
    manager.tariff_snapshot = lambda: schedule_snapshot(manager)
    hass.data["sungrow_grid_pid"] = {"sem": manager}
    begin = datetime(2027, 1, 1, tzinfo=tz)
    first = int(begin.timestamp())
    stop = datetime(2028, 1, 1, tzinfo=tz)
    last = int(stop.timestamp())
    rows = [dict(start=t, sum=i) for i, t in enumerate(range(first-3600, last, 3600))]
    for start, end in [(time(23), time(7)), (time(23,30), time(7,30)),
                       (time(23,17), time(7,43)), (time(9,8), time(16,42)), (time(1,30), time(2,30))]:
        manager.tariff_start, manager.tariff_end = start, end
        status, config = sem_schedule(hass, tz)
        assert status == "ok"
        opts = save_rates({}, dict(RATES, copy_sem=True, effective="2026-12-31"), config)
        assert compare_sem(hass, tz, opts, begin.date()) == "match"
        plan, _ = calendar_for(2027, tz, opts)
        grid = aggregate({"x": rows}, dict(opts, grid_import="x"), tz, begin, stop)
        counted = Counter()
        for stamp in range(first, last, 60):
            local = datetime.fromtimestamp(stamp, tz)
            day = local.date().isoformat()
            minute = local.hour*60 + local.minute
            active = is_discount_time(local, start, end, manager.tariff_days)
            assert active == any(a <= minute < b for a,b in plan[day]), (start,end,local)
            counted[day] += active
        assert len(counted) == len(grid) == 365
        assert all(abs(counted[k] - grid[k]["cheap"]*60) < 1e-6 for k in grid)
        assert sum(d["grid_import"] for d in grid.values()) == 8760
        print(start, end, "checked", (last-first)//60, "minutes, discounted", counted.total())


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
