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


def test_fetch_all_published_future_months_in_date_order(monkeypatch):
    import json
    from solar_yield_forecast import israel_rates as source

    months = [(2027, m) for m in range(5, 0, -1)] + [(2026, 7)]
    html = "".join(
        f'<tr><td>{m}.{y}</td><td><a href="{PDF[:-4]}{m}.pdf">נספח מיום 1.{m}.{y}</a></td></tr>'
        for y, m in months
    )
    vat = page('<ul><li>1.1.25 עלה המע"מ ל-18%</li></ul>', "israel_tax_authority")

    async def download(session, url, limit, headers=None):
        if url == source.CONFIG:
            return b'{"clientId":"test_client_id"}'
        if url.startswith(source.PAGES):
            return json.dumps(vat if "vat-history" in url else page(html)).encode()
        return url.encode()

    async def executor(parse, blob, day):
        assert blob.decode().endswith(f"test{day.month}.pdf")
        return Decimal(50 + day.month), Decimal("9.19")

    monkeypatch.setattr(source, "_download", download)
    rows = asyncio.run(source.fetch_rates(None, executor, TODAY))
    assert [p["row"]["effective"] for p in suggestions(rows, {}, BAL, TODAY)] == [
        f"2027-{m:02}-01" for m in range(1, 6)
    ]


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


@pytest.fixture
def watcher(monkeypatch):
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
    try:
        yield m, hass, entry, fetch, notices, disk, write
    finally:
        sys.modules.pop(name, None)


def test_watcher_persistence_revalidation_and_explicit_approval(watcher):
    m, hass, entry, fetch, notices, disk, write = watcher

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
    asyncio.run(run())


def test_tariff_submenu_only_offers_pending_decisions(watcher):
    from test_config_flow_api import _options_flow

    m, hass, entry, fetch, _, _, write = watcher
    watch = m.TariffWatch(hass, entry, None)
    flow = _options_flow(DOMAIN=m.DOMAIN,
                         vol=SimpleNamespace(Required=lambda key, **kw: key, Schema=dict),
                         selector=SimpleNamespace(BooleanSelector=bool))
    flow.config_entry = entry
    flow.hass = hass
    flow.async_show_form = lambda **kw: kw
    flow.hass.data = {m.DOMAIN: {entry.entry_id: SimpleNamespace(tariff_watch=watch)}}
    settings_only = {"step_id": "israel_tariffs", "menu_options": ["tariff_watch"]}
    both = {"step_id": "israel_tariffs", "menu_options": ["tariff_watch", "tariff_review"]}

    async def run():
        original = entry.options
        entry.options = {"country": "US"}
        assert "israel_tariffs" not in (await flow.async_step_init())["menu_options"]
        entry.options = {**original, "country": "IL"}
        main = await flow.async_step_init()
        assert main["menu_options"] == ["site", "meters", "rates", "targets", "economics", "optimizer", "israel_tariffs"]
        assert await flow.async_step_israel_tariffs() == settings_only
        assert await flow.async_step_tariff_review() == settings_only
        fetch.assert_not_awaited()
        fetch.return_value = [OLD, NEW, dict(NEW, effective="2027-02-01", energy="56.00")]
        assert await watch.check()
        assert await flow.async_step_israel_tariffs() == both
        assert await flow.async_step_tariff_watch(dict(PREFS, language="ru", enabled=False)) == settings_only
        assert await flow.async_step_tariff_watch(dict(PREFS, language="ru")) == both
        assert write.call_count == 2
        write.reset_mock()
        assert await flow.async_step_init() == main
        assert (await flow.async_step_tariff_review())["step_id"] == "tariff_review"
        assert await flow.async_step_tariff_review({"apply": False, "ignore": False}) == both
        write.assert_not_called()
        assert await flow.async_step_tariff_review({"apply": True}) == both
        assert "2027-02-01" in (await flow.async_step_tariff_review())["description_placeholders"]["proposal"]
        assert await flow.async_step_tariff_review({"ignore": True}) == settings_only
        assert await flow.async_step_israel_tariffs() == settings_only
        assert await flow.async_step_tariff_review() == settings_only
        write.assert_called_once()
        assert fetch.await_count == 2

    asyncio.run(run())


@pytest.mark.parametrize("accept_january", [True, False])
def test_two_upcoming_months_announced_together_confirmed_separately(watcher, accept_january):
    m, hass, entry, fetch, notices, disk, write = watcher
    balance = entry.options["balance"]
    balance["tariff_watch"]["language"] = "ru"
    # In February prices revert. Comparing February to December would hide it.
    balance["rates"]["2027-01-01"].update(prices(OLD, 0, 20))
    original = deepcopy(balance)
    feb = dict(OLD, effective="2027-02-01")
    fetch.return_value = [OLD, NEW, feb]

    async def run():
        watch = m.TariffWatch(hass, entry, None)
        assert await watch.check()
        jan, second = disk.data["pending"]
        message = notices.async_create.call_args.args[1]
        assert "Настроить → Тарифы Израиля → Подтверждение новых тарифов" in message
        assert message.count("Будущее изменение") == 2
        assert message.index("2027-01-01") < message.index("2027-02-01")
        assert "2027-02-01" in watch.review_text(disk.data["pending"])
        assert second["before"] == prices(NEW, 0, 20)
        assert second["updates"] == prices(OLD, 0, 20)
        assert entry.options["balance"] == original
        assert not await watch.decide(second, True)
        write.assert_not_called()
        assert await watch.check(force=True)
        assert notices.async_create.call_count == 1
        assert await watch.decide(jan, accept_january)
        if accept_january:
            write.assert_called_once()
            assert disk.data["pending"] == [second]
            assert "2027-02-01" not in entry.options["balance"]["rates"]
            assert await watch.decide(second, True)
            assert write.call_count == 2
            approved = entry.options["balance"]
            assert approved["schedules"] == original["schedules"]
            assert rates_at(approved, "2026-12-31") == rates_at(original, "2026-12-31")
            assert rates_at(approved, "2027-01-01")["day"] == .6464
            assert rates_at(approved, "2027-01-31")["day"] == .6464
            assert rates_at(approved, "2027-02-01")["day"] == .6352
            assert rates_at(approved, "2027-02-01")["price"] == .47
            assert rates_at(approved, "2027-02-01")["bonus"] == .05
        else:
            write.assert_not_called()
            assert entry.options["balance"] == original
        assert not disk.data["pending"]
        count = notices.async_create.call_count
        again = m.TariffWatch(hass, entry, None)
        assert await again.check(force=True)
        assert not disk.data["pending"]
        assert notices.async_create.call_count == count

    asyncio.run(run())


def test_further_month_vat_and_system_fee_do_not_wait_for_rollover(watcher):
    m, hass, entry, fetch, notices, disk, write = watcher
    feb = dict(OLD, effective="2027-02-01", fee="9.50")
    mar = dict(feb, effective="2027-03-01", vat="19")
    fetch.return_value = [OLD, feb]

    async def run():
        watch = m.TariffWatch(hass, entry, None)
        assert await watch.check()
        fee, = disk.data["pending"]
        assert fee["updates"] == {"fine": .1121}
        assert "2027-02-01" in notices.async_create.call_args.args[1]
        fetch.return_value = [OLD, feb, mar]
        assert await watch.check(force=True)
        assert notices.async_create.call_count == 2
        assert "2027-03-01" in notices.async_create.call_args.args[1]
        assert await watch.decide(fee, False)
        write.assert_not_called()
        tax, = disk.data["pending"]
        assert tax["before"]["fine"] == .108324
        assert tax["changed"] == ["vat"]
        assert await watch.decide(tax, True)
        write.assert_called_once()
        assert rates_at(entry.options["balance"], "2027-02-28") == rates_at(BAL, "2027-02-28")
        assert rates_at(entry.options["balance"], "2027-03-01")["fine"] == .11305

    asyncio.run(run())
