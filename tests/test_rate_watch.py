"""No live network access, no private data and no HA dependency."""
import asyncio
from copy import deepcopy
from datetime import date
from decimal import Decimal
from importlib import import_module
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from test_model import BASE
from solar_yield_forecast.israel_rates import (
    parse_tables, prices, publications, timeline, vat_history,
)
from solar_yield_forecast.rate_changes import apply_prices, suggestions
from solar_yield_forecast.tariff import rates_at

TODAY = date(2026, 12, 29)
PDF = "https://www.gov.il/BlobFolder/generalpage/idkun_medadim/he/test.pdf"
OLD = dict(effective="2026-07-01", energy="53.83", fee="9.19", vat="18", source=PDF)
NEW = dict(effective="2027-01-01", energy="54.78", fee="9.18", vat="18", source=PDF)
PREFS = dict(enabled=True, day_discount=0, night_discount=20)
BAL = dict(tariff_watch=PREFS, schedules={"2026-12-10":{"start_minute":17}}, rates={
    "2026-12-01":dict(day=.64, night=.51, price=.5, bonus=.06, fine=.108442),
    "2027-01-01":dict(day=.64, night=.51, price=.47, bonus=.05, fine=.108324),
})
TABLE = ('לוח5.3-1 : תעריפים אחידים כללי ביתי רכיב משתנה: אגורות לקווט"ש '
         '38.58 41.74 51.50 54.45 54.78 54.78 רכיב קבוע 7.27 '
         'לצרכן הביתי רכיב יצור 32.24 מערכתי 9.18 רשת 13.37 סה"כ 54.78')
SYSTEM = ('לוח1-8.1 ): התעריף המערכתי סה"כ 9.08 5.75 2.74 0.59 '
          'סה"כ לצרכנים בתעריפי צריכה "ביתי" ו"כללי" 9.18 תעריף חברתי 0.51')


def page(html, office="the_electricity_authority"):
    return dict(officeUrlName=office, contentMain=dict(htmlContents=[dict(sectionData=html)]))


def test_official_rates_rounding_and_household_category():
    assert parse_tables(TABLE, SYSTEM) == (Decimal("54.78"), Decimal("9.18"))
    old = SYSTEM.replace('בתעריפי צריכה "ביתי" ו', 'בתעריף צריכה ')
    assert parse_tables(TABLE, old)[1] == Decimal("9.08")
    assert prices(OLD, 0, 20) == dict(day=.6352, night=.50816, fine=.108442)
    assert prices(NEW, 0, 20) == dict(day=.6464, night=.51712, fine=.108324)
    assert prices(OLD, 7, 7)["day"] == .590736


@pytest.mark.parametrize("bad", [SYSTEM.replace("9.18", "9.17"), SYSTEM.replace("9.08", "9.88"),
                                 SYSTEM.replace("1-8.1", "1-8.2"), "", SYSTEM + SYSTEM])
def test_untrusted_layout_rejected(bad):
    with pytest.raises(ValueError):
        parse_tables(TABLE, bad)


def test_dated_index_and_source_checks():
    html = f'<tr><td>1.2027</td><td><a href="{PDF}">נספח 1 מיום 1.1.2027</a></td></tr>'
    assert publications(page(html)) == {date(2027, 1, 1): PDF}
    for bad in (html.replace("1.2027</td>", "7.2027</td>"), html.replace("www.gov.il", "example.org"),
                html.replace("נספח", "שימוע נספח"), "<div></div>"):
        with pytest.raises(ValueError):
            publications(page(bad))


def test_vat_effective_dates_change_independently_and_midmonth_is_manual():
    html = '<ul><li>15.02.2027 עלה המע"מ ל-19%</li><li>1.1.25 עלה המע"מ ל-18%</li></ul>'
    vat = vat_history(page(html, "israel_tax_authority"))
    rows = timeline({date(2026, 7, 1):(Decimal('53.83'), Decimal('9.19'), PDF)}, vat, TODAY)
    assert [r['vat'] for r in rows] == ['18', '19']
    p, = suggestions(rows, {}, BAL, TODAY)
    assert not p["safe"] and p["changed"] == ["vat"]
    with pytest.raises(ValueError):
        apply_prices(BAL, p)


def test_baseline_unchanged_and_matching_future_are_silent():
    assert not suggestions([OLD], {}, BAL, TODAY)
    assert not suggestions([OLD, dict(OLD,effective=NEW['effective'])], {}, BAL, TODAY)
    updated = deepcopy(BAL)
    updated["rates"]["2027-01-01"].update(prices(NEW, 0, 20))
    assert not suggestions([OLD, NEW], {}, updated, TODAY)


def test_review_preserves_schedule_future_prices_history_and_user_edits():
    original = deepcopy(BAL)
    p, = suggestions([OLD, NEW], {}, BAL, TODAY)
    assert p["updates"] == {"day":.6464,"night":.51712}
    assert p["safe"]
    result = apply_prices(BAL, p)
    assert BAL == original
    assert result['schedules'] == BAL['schedules']
    assert result['rates']['2026-12-01'] == BAL['rates']['2026-12-01']
    assert result['rates']['2027-01-01'] == dict(day=.6464,night=.51712,price=.47,bonus=.05,fine=.108324)
    assert rates_at(result,'2027-01-02')['start_minute'] == 17
    with pytest.raises(ValueError):
        apply_prices(result, p)


def test_fee_only_does_not_touch_custom_import_and_rollover_keeps_proposal():
    changed = dict(OLD, fee="9.33", effective="2027-01-01")
    p, = suggestions([OLD,changed], {}, BAL, TODAY)
    assert set(p["updates"]) == {"fine"}
    assert suggestions([changed], {"current": OLD, "pending":[p]}, BAL, date(2027,1,1)) == [p]
    assert suggestions([changed], {"current": changed, "pending":[p]}, BAL, date(2027,1,2)) == [p]


def test_watcher_persistence_revalidation_and_explicit_approval(monkeypatch):
    """Run the real watcher with fake HA boundaries and a deterministic clock."""
    notices = Mock()
    disk = SimpleNamespace(data=None)
    class Store:
        def __init__(self, *args):
            pass

        async def async_load(self):
            return deepcopy(disk.data)

        async def async_save(self, data):
            disk.data = deepcopy(data)

    for module, attrs in {
        "homeassistant": {}, "homeassistant.helpers": {},
        "homeassistant.components": {"persistent_notification": notices},
        "homeassistant.helpers.event": {"async_track_time_interval": Mock()},
        "homeassistant.helpers.aiohttp_client": {"async_get_clientsession": Mock()},
        "homeassistant.helpers.storage": {"Store":Store},
    }.items():
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(**attrs))
    name = "solar_yield_forecast.tariff_watch"
    m = import_module(name)
    entry = SimpleNamespace(entry_id="test", data={}, options={"balance":deepcopy(BAL)})
    write = Mock(side_effect=lambda e,options:setattr(e,"options",options))
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=write), async_add_executor_job=Mock())
    fetch = AsyncMock(return_value=[OLD,NEW])
    monkeypatch.setattr(m, "fetch_rates", fetch)
    monkeypatch.setattr(m, "datetime", SimpleNamespace(now=lambda _:SimpleNamespace(date=lambda:TODAY)))

    async def run():
        watch = m.TariffWatch(hass,entry,None)
        assert await watch.check()
        assert await watch.check()
        assert fetch.await_count == 1
        assert notices.async_create.call_count == 1
        first = deepcopy(disk.data)
        again = m.TariffWatch(hass,entry,None)
        assert await again.check(force=True)
        assert notices.async_create.call_count == 1
        fetch.side_effect = TimeoutError()
        assert not await again.check(force=True)
        assert disk.data["pending"] == first["pending"]
        assert not await again.decide(first["pending"][0], True)
        write.assert_not_called()
        assert notices.async_create.call_count == 1
        fetch.side_effect = None
        fetch.return_value = [OLD,dict(NEW,energy="55.00")]
        assert not await again.decide(first["pending"][0], True)
        write.assert_not_called()
        assert notices.async_create.call_count == 2
        assert await again.decide(disk.data["pending"][0], True)
        write.assert_called_once()
        assert not disk.data["pending"]
        assert await again.check(force=True)
        assert notices.async_create.call_count == 2
        fetch.return_value = [OLD,dict(NEW,energy="56.00")]
        assert await again.check(force=True)
        assert await again.decide(disk.data["pending"][0], False)
        assert await again.check(force=True)
        assert not disk.data["pending"]
        write.assert_called_once()
        assert notices.async_create.call_count == 3
    try:
        asyncio.run(run())
    finally:
        sys.modules.pop(name, None)
