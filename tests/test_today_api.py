"""Run the real Home Assistant view method with a fake HTTP base class."""

import ast
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from test_model import BASE


class Request(dict):
    def __init__(self, station, admin=True):
        super().__init__(hass_user=SimpleNamespace(is_admin=admin))
        self.app = {"hass": SimpleNamespace(data={"solar_yield_forecast": {"test": station}})}


def view(report):
    # Exercise the same get() implementation without importing the HA runtime.
    tree = ast.parse((BASE / "__init__.py").read_text(encoding="utf8"))
    tree.body = [item for item in tree.body if isinstance(item, ast.ClassDef)
                 and item.name == "BalanceView"]
    scope = dict(__package__="solar_yield_forecast", HomeAssistantView=object,
                 DOMAIN="solar_yield_forecast", datetime=datetime, report=report)
    exec(compile(tree, "BalanceView", "exec"), scope)
    handler = scope["BalanceView"]()
    handler.json = lambda result, status_code=200: (status_code, result)
    return handler


def test_today_is_admin_only_and_uses_no_report_or_control_calls():
    manager = SimpleNamespace(model_entity_id="switch.custom", setting={
        "soc_entity": "sensor.level", "reserve_soc_entity": "number.backup",
        "export_entity": "sensor.feed"}.get)
    planner = SimpleNamespace(sem_manager=lambda: manager, refresh=AsyncMock(), sem_plan=Mock())
    options = {"cap": 16}
    station = SimpleNamespace(daily_planner=planner, config={"balance": options})
    report = AsyncMock()
    api = view(report)
    for path in ("today", "current", "2026"):
        assert asyncio.run(api.get(Request(station, False), "test", path)) == (403, {})
    request = Request(station)
    assert asyncio.run(api.get(request, "other", "today")) == (404, {})
    assert asyncio.run(api.get(request, "test", "bad")) == (400, {})
    assert asyncio.run(api.get(request, "test", "today")) == (200, {
        "version": 1, "model_entity_id": "switch.custom", "cap_kw": 16,
        "iec_reference_kw": 15, "soc": "sensor.level", "reserve": "number.backup",
        "export": "sensor.feed",
    })
    options["target12"] = 1100
    manager = None
    result = asyncio.run(api.get(request, "test", "today"))[1]
    assert result["iec_reference_kw"] is None and result["model_entity_id"] is None
    assert result["reserve"] is None
    report.assert_not_called()
    planner.refresh.assert_not_called()
    planner.sem_plan.assert_not_called()


def test_unaccepted_offer_is_absent_from_report_and_history_stays_isolated():
    manager = SimpleNamespace(model_enabled=True, model_entity_id="switch.custom")
    planner = SimpleNamespace(sem_manager=lambda: manager, control_plan={"revision": "b"},
                              display_status=Mock(return_value={"accepted": False}))
    station = SimpleNamespace(tz=timezone.utc, daily_planner=planner)
    api = view(AsyncMock(side_effect=lambda *args: {"today": "2026-12-31"}))
    request = Request(station)
    assert asyncio.run(api.get(request, "test", "2026"))[1]["daily_plan"] is None
    planner.display_status.return_value = {"accepted": True}
    assert asyncio.run(api.get(request, "test", "2026"))[1]["daily_plan"] == planner.control_plan
    assert asyncio.run(api.get(request, "test", "2025"))[1] == {"today": "2026-12-31"}
