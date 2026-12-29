"""Optional, per-installation Israeli tariff monitoring for Home Assistant."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
from time import time

from homeassistant.components import persistent_notification
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .israel_rates import VAT_URL, fetch_rates
from .rate_changes import apply_prices, signature, suggestions

_LOGGER = logging.getLogger(__name__)
LINK = "/config/integrations/integration/solar_yield_forecast"
WORDS = {
    "en": ("Electricity tariffs", "From", "Standard", "Discounted", "System fee",
           "VAT", "agorot/kWh", "Review rate changes", "Check manually. Automatic entry is unavailable."),
    "ru": ("Тарифы на электроэнергию", "С", "Обычная покупка", "Со скидкой", "Системный сбор",
           "НДС", "агор/кВт·ч", "Проверить изменения тарифов", "Требуется ручная сверка. Применение недоступно."),
    "he": ("תעריפי חשמל", "מתאריך", "רכישה רגילה", "רכישה בהנחה", "שימוש מערכתי",
           "מע״מ", "אגורות לקוט״ש", "בדיקת שינויים בתעריפים", "נדרשת בדיקה ידנית. לא ניתן להחיל עדכון."),
}


def store_for(hass, entry):
    return Store(hass, 1, f"{DOMAIN}_tariffs_{entry.entry_id}")


def describe(proposal, language):
    _, since, day, night, fee, vat, units, _, manual = WORDS.get(language, WORDS["en"])
    row = proposal["row"]
    lines = [f"**{since} {row['effective']}**",
             f"[{day} / {fee}]({row['source']}) · {row['energy']} / {row['fee']} {units}",
             f"[{vat}]({VAT_URL}) · {row['vat']}%"]
    for key, label in (("day", day), ("night", night), ("fine", fee)):
        if key in proposal["updates"]:
            lines.append(f"{label} · {proposal['before'][key]} → **{proposal['updates'][key]}** ₪/kWh")
    if not proposal["safe"]:
        lines.append(manual)
    return "  \n".join(lines)


class TariffWatch:
    """Polling does not participate in coordinator refresh or device control."""

    def __init__(self, hass, entry, tz):
        self.hass, self.entry, self.tz = hass, entry, tz
        self.lock = asyncio.Lock()
        self.state = None
        self.cancel_timer = None
        self.task = None
        self.failed_at = 0
        self.notice = f"{DOMAIN}_prices_{entry.entry_id}"

    @property
    def balance(self):
        return self.entry.options.get("balance", self.entry.data.get("balance", {}))

    @property
    def prefs(self):
        return self.balance.get("tariff_watch", {})

    @property
    def enabled(self):
        return self.prefs.get("enabled", False)

    @property
    def lang(self):
        return self.prefs.get("language", "en")

    async def load(self):
        if self.state is None:
            self.state = await store_for(self.hass, self.entry).async_load() or {}
        return self.state

    def stop(self):
        if self.cancel_timer:
            self.cancel_timer()
            self.cancel_timer = None
        if self.task and not self.task.done():
            self.task.cancel()

    def configure(self, *, force=False):
        if not self.enabled:
            self.stop()
            if force:
                persistent_notification.async_dismiss(self.hass, self.notice)
            return
        if self.cancel_timer is None:
            self.cancel_timer = async_track_time_interval(self.hass, self.tick, timedelta(hours=1))
        if self.task is None or self.task.done() or self.task.cancelling():
            self.task = self.entry.async_create_background_task(
                self.hass, self.check(force=force), f"{DOMAIN} official rates"
            )

    async def tick(self, _now):
        self.configure()

    def _notify(self, pending):
        title, *_, review, _ = WORDS.get(self.lang, WORDS["en"])
        body = "\n\n".join(describe(p, self.lang) for p in pending)
        body += f"\n\n[Solar Yield Forecast]({LINK}) → {review}"
        persistent_notification.async_create(
            self.hass, body, title=f"Solar Forecast · {title}", notification_id=self.notice
        )

    async def _refresh(self, force):
        state = await self.load()
        if not self.enabled:
            return False
        now = time()
        if not force and (0 <= now - state.get("checked", 0) < 86400 or
                          0 <= now - self.failed_at < 6 * 3600):
            return True
        today = datetime.now(self.tz).date()
        rows = await fetch_rates(async_get_clientsession(self.hass), self.hass.async_add_executor_job, today)
        if not self.enabled or today != datetime.now(self.tz).date():
            return False
        pending = suggestions(rows, state, self.balance, today)
        seen = state.get("seen", [])
        new = [p for p in pending if signature(p["row"]) not in seen]
        updated = {**state, "checked": now, "current": rows[0], "pending": pending,
                   "seen": (seen + [signature(p["row"]) for p in new])[-40:]}
        if new:
            self._notify(pending)
        elif state.get("pending") and not pending:
            persistent_notification.async_dismiss(self.hass, self.notice)
        await store_for(self.hass, self.entry).async_save(updated)
        self.state = updated
        self.failed_at = 0
        return True

    async def check(self, *, force=False):
        async with self.lock:
            try:
                return await self._refresh(force)
            except Exception as exc:
                # No announcement on failure. Keep the last complete, validated snapshot.
                self.failed_at = time()
                _LOGGER.warning("Tariff check postponed (%s)", type(exc).__name__)
                return False

    async def decide(self, proposal, approve):
        """Re-fetch before approval. Refuse changed proposals and stale open forms."""
        async with self.lock:
            if not self.enabled:
                return False
            if approve:
                try:
                    if not await self._refresh(True):
                        return False
                except Exception as exc:
                    self.failed_at = time()
                    _LOGGER.warning("Could not revalidate rates (%s)", type(exc).__name__)
                    return False
            state = await self.load()
            if proposal not in state.get("pending", []):
                return False
            if approve:
                try:
                    balance = apply_prices(self.balance, proposal)
                except ValueError:
                    return False
                self.hass.config_entries.async_update_entry(
                    self.entry, options={**self.entry.options, "balance": balance}
                )
            pending = [p for p in state["pending"] if p != proposal]
            updated = {**state, "pending": pending,
                       "ignored": (state.get("ignored", []) + [signature(proposal["row"])])[-40:]}
            await store_for(self.hass, self.entry).async_save(updated)
            self.state = updated
            if pending:
                self._notify(pending)
            else:
                persistent_notification.async_dismiss(self.hass, self.notice)
            return True
