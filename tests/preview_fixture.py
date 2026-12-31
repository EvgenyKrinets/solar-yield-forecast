"""Offline adapter for the browser test. No external HTTP traffic."""
import asyncio
import json
from types import SimpleNamespace
import sys
from unittest.mock import AsyncMock
from test_today_api import Request, view

payload = json.load(sys.stdin)
hass = SimpleNamespace(states=SimpleNamespace(async_all=lambda: []), data={},
                       async_add_executor_job=AsyncMock(side_effect=lambda f,*args:f(*args)))
from zoneinfo import ZoneInfo
station = SimpleNamespace(config={"balance":{"reserve_pct":20,"cap":15}},
                          tz=ZoneInfo("Asia/Jerusalem"),hass=hass)
req = Request(station)
req.content_length = len(json.dumps(payload))
req.json = AsyncMock(return_value=payload)
status, result = asyncio.run(view(AsyncMock()).post(req,"test","2026"))
assert status == 200, status
print(json.dumps(result,allow_nan=False))
