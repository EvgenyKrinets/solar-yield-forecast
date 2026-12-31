"""Hourly Open-Meteo polling + robust learning from real HA energy readings."""
from __future__ import annotations
import asyncio
from functools import partial
from .shape import interval_shape, power_hours
import logging
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from aiohttp import ClientError, ClientTimeout, ClientConnectionError, ClientResponseError
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from .const import (CONF_PANEL_GROUPS, CONF_TIME_ZONE, DOMAIN, INTEGRATION_VERSION, PANEL_GROUPS, API_ARCHIVE, API_ENSEMBLE, API_FORECAST, DEFAULT_DAILY_SENSOR, DEFAULT_DC_SENSOR, TIMEZONE)
from .model import (combine_weather, calibration, daily_shape_normalizers, day_of_hour,
                    forecast_summary, open_meteo_azimuth, merge_quarter_hourly,
                    recent_live_scale, quarter_weather_rows)
from .history import daily_energy_maxima
from .forecast_ledger import capture, score
from .weather_source import checked_rows, conditional_headers, next_check
from .freshness import usable_forecast
from .robust import learn_profile
from .power_archive import PowerArchive
from .import_archive import ImportArchive
from .tariff_samples import TariffSamples
from .seasonal import update_days
_LOGGER = logging.getLogger(__name__)

class WeatherRequestError(ClientError):
    """Actionable provider error, retaining machine-readable request context."""
    def __init__(self, message, details):
        super().__init__(message)
        self.details=details

class SolarYieldCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name="Solar Yield Forecast", update_interval=timedelta(hours=1))
        self.entry = entry
        self.config = {**entry.data, **entry.options}
        self.groups = self.config.get(CONF_PANEL_GROUPS) or PANEL_GROUPS
        time_zone = self.config.get(CONF_TIME_ZONE) or getattr(hass.config, "time_zone", TIMEZONE)
        try:
            self.tz = ZoneInfo(time_zone)
            self.time_zone = time_zone
        except ZoneInfoNotFoundError:
            _LOGGER.warning("Unknown timezone %s; using %s", time_zone, TIMEZONE)
            self.tz = ZoneInfo(TIMEZONE)
            self.time_zone = TIMEZONE
        self.session = async_get_clientsession(hass)
        self.store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
        self.actuals: dict[str, float] = {}
        self.forecast_rows = []
        self.ensemble_rows = []
        self.shape_factors = {}
        self.shape_report = {"status": "not_loaded"}
        self.shape_profile_updated_at = None
        self._shape_day = None
        self._hourly_weather = []
        self.archive_rows = []
        self.factor = 1.0
        self.cal_days = 0
        self.training_error = None
        self.daily_baselines = {}
        self.forecast_ledger = {}
        self.daily_errors = {}
        self.live_comparisons = []
        self._unsub_power = None
        self.archive_last_attempt: datetime | None = None
        self.ensemble_last_attempt: datetime | None = None
        self._unsub_energy = None
        self.history_import = {"status": "not_started", "days": 0}
        self._recalculate_lock = asyncio.Lock()
        self._weather_task = self._unsub_local = self._forecast_request = None
        self._stopped = False
        self._retry_at = None
        self._failures = 0
        self._responses = {}
        self.weather_received_at = self.weather_changed_at = self.weather_revision = None
        self.recalculation = {'status':'idle','stage':None}
        self._archive_error = None
        self.weather_updated_at = None
        self.weather_error = None
        self._active_update_stage = None
        self.power_archive=PowerArchive()
        self.import_archive = ImportArchive(self)
        self.tariff_samples = TariffSamples(self)
        self.seasonal_days = {}
        self._last_store_schedule=None

    async def async_initialize(self):
        seed_path = Path(__file__).with_name("daily_seed.json")
        try:
            self.actuals = {k: float(v) for k, v in json.loads(await self.hass.async_add_executor_job(seed_path.read_text, "utf-8")).items()}
        except (FileNotFoundError, ValueError, OSError) as exc:
            _LOGGER.debug("No bundled history: %s", exc)
        data = await self.store.async_load() or {}
        await self.tariff_samples.load(datetime.now(timezone.utc).timestamp())
        now=datetime.now(timezone.utc).timestamp()
        if data.get('power_archive_signature')==self._archive_signature():
            self.power_archive=PowerArchive(data.get('power_archive'),now)
        daily_sensor = self.config.get("daily_sensor", DEFAULT_DAILY_SENSOR)
        if data.get("seasonal_signature") == self._seasonal_signature():
            self.seasonal_days = data.get("seasonal_days") or {}
        stored_sensor = data.get("actuals_sensor")
        same_energy_source = stored_sensor in (None, daily_sensor)
        for day, value in (data.get("actuals", {}) if same_energy_source else {}).items():
            try:
                val = float(value)
                if math.isfinite(val):
                    self.actuals[day] = val
            except (TypeError, ValueError):
                pass
        self.daily_baselines = data.get("daily_baselines", {}) if same_energy_source else {}
        self.forecast_ledger = data.get('forecast_ledger', {}) if same_energy_source else {}
        self.daily_errors = data.get("daily_errors", {}) if same_energy_source else {}
        self.history_import = (
            data.get("history_import", self.history_import)
            if same_energy_source else {"status": "not_started", "days": 0}
        )
        try:
            old_system = json.loads(data.get('shape_signature') or '{}')
        except (ValueError, TypeError):
            old_system = {}
        self.live_comparisons = (
            data.get("live_comparisons", [])[-5000:]
            if old_system.get('power_sensor') == self.config.get('dc_power_sensor',DEFAULT_DC_SENSOR)
            and old_system.get('groups') == self.groups else []
        )
        if data.get("shape_signature") == self._shape_signature():
            try:
                stored_shape = {
                    str(hour): float(value)
                    for hour, value in data.get("shape_factors", {}).items()
                    if ((str(hour).startswith('q') and 0 <= int(str(hour)[1:]) < 96)
                        or (str(hour).isdigit() and 0 <= int(hour) < 24))
                    and 0.3 <= float(value) <= 1.8
                }
            except (TypeError, ValueError):
                stored_shape = {}
            if stored_shape:
                self.shape_factors = stored_shape
                self.shape_report = data.get("shape_report", {"status": "persisted_active"})
                self.shape_profile_updated_at = data.get("shape_profile_updated_at")
        self._ingest_state(self.hass.states.get(self.config.get("daily_sensor", DEFAULT_DAILY_SENSOR)))
        await self.async_import_daily_history()

    async def async_import_daily_history(self, force=False):
        """Bootstrap completed daily yields from Recorder on a new installation."""
        now = datetime.now(timezone.utc)
        previous = self.history_import.get("updated_at")
        if not force and previous:
            try:
                if now - datetime.fromisoformat(previous) < timedelta(hours=20):
                    return self.history_import
            except (TypeError, ValueError):
                pass
        if "recorder" not in self.hass.config.components:
            self.history_import = {"status": "recorder_unavailable", "days": len(self.actuals)}
            return self.history_import
        entity = self.config.get("daily_sensor", DEFAULT_DAILY_SENSOR)
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.history import get_significant_states
            history = await get_instance(self.hass).async_add_executor_job(partial(
                get_significant_states, self.hass, now-timedelta(days=46), now,
                entity_ids=[entity], significant_changes_only=False,
                minimal_response=False, no_attributes=False))
            samples = []
            for state in history.get(entity, []):
                samples.append((
                    state.last_updated.timestamp(), state.state,
                    state.attributes.get("unit_of_measurement", "kWh"),
                ))
            imported = daily_energy_maxima(samples, self.tz)
            for day, value in imported.items():
                self.actuals[day] = max(value, self.actuals.get(day, -1.0))
            self.history_import = {
                "status": "imported" if imported else "no_history",
                "days": len(imported),
                "total_days": len(self.actuals),
                "entity_id": entity,
                "updated_at": now.isoformat(),
            }
            self._persist()
        except Exception as exc:
            _LOGGER.warning("Could not import daily production history: %s", exc)
            self.history_import = {
                "status": "error", "days": len(self.actuals),
                "entity_id": entity, "updated_at": now.isoformat(),
                'error':str(exc) or type(exc).__name__,
            }
        return self.history_import

    async def async_recalculate(self):
        """Manually re-import history and rebuild every adaptive layer."""
        if self._recalculate_lock.locked():
            raise HomeAssistantError('Model recalculation is already running')
        async with self._recalculate_lock:
            started = time.monotonic()
            self.recalculation = {'status':'running','stage':'history',
                'started_at':datetime.now(timezone.utc).isoformat()}
            self._publish_recalculation()
            try:
                self.archive_last_attempt = None
                self.ensemble_last_attempt = None
                self._shape_day = None
                await self.async_import_daily_history(force=True)
                # async_request_refresh may return while a debounce timer is
                # pending. Manual completion must await an actual refresh.
                await self.async_refresh()
                if not self.last_update_success:
                    raise HomeAssistantError(str(self.last_exception or 'Forecast refresh failed'))
                warnings = []
                if self.history_import.get('status') in ('error','recorder_unavailable'):
                    warnings.append('production_history_unavailable')
                if self._archive_error:
                    warnings.append('archive_weather_unavailable')
                if (self.shape_report.get('status') in ('history_error','recorder_unavailable')
                    or self.shape_report.get('latest_candidate_status')=='history_error'):
                    warnings.append('power_history_unavailable')
                self.recalculation.update(status='completed_with_warnings' if warnings else 'completed',
                    stage='finished',warnings=warnings,shape_status=self.shape_report.get('status'),
                    warning_details={key:value for key,value in {
                        'archive_weather':self._archive_error,
                        'history':self.history_import.get('error')}.items() if value},
                    eligible_profile_days=self.shape_report.get('available_days',0))
            except asyncio.CancelledError:
                self.recalculation.update(status='failed',stage='cancelled',error='Recalculation cancelled')
                raise
            except Exception as exc:
                self.recalculation.update(status='failed',error=str(exc),
                    failure=dict(self.weather_error or {}))
                raise HomeAssistantError(f'Model recalculation failed: {exc}') from exc
            finally:
                self.recalculation.update(finished_at=datetime.now(timezone.utc).isoformat(),
                    duration_seconds=round(time.monotonic()-started,2))
                self._publish_recalculation()
                self._persist(force=True)

    def _publish_recalculation(self, stage=None):
        if stage is not None:
            self._active_update_stage=stage
        if stage is not None and self.recalculation.get('status')!='running':
            return
        if stage is not None and self.recalculation.get('status')=='running':
            self.recalculation['stage']=stage
        if self.data is not None:
            # Progress is not new forecast data: do not reset the refresh timer,
            # cancel debounce work or hide last_update_success=False on failure.
            self.data = {**self.data, 'recalculation':dict(self.recalculation),
                'recalculation_status':self.recalculation['status'],
                'model_status':self._model_status()}
            self.async_update_listeners()
        if 'persistent_notification' in self.hass.config.components:
            from homeassistant.components import persistent_notification
            status=self.recalculation['status']
            message=(f"Status: {status}\n\nStage: {self.recalculation.get('stage')}"
                     f"\n\nDuration: {self.recalculation.get('duration_seconds','…')} s")
            if status!='running':
                message += (f"\n\nProfile: {self.shape_report.get('status')}"
                            f"\n\nEligible profile days: {self.shape_report.get('available_days',0)}")
                active=self.shape_report.get('active_profile')
                if active:
                    message += (f"\n\nActive profile training days: {active.get('training_days')}"
                        f"\n\nValidation days: {active.get('validation_days')}"
                        f"\n\nCorrection confidence: {active.get('confidence_percent')}%")
            if self.recalculation.get('error'):
                message += f"\n\n{self.recalculation['error']}"
                failure=self.recalculation.get('failure',{})
                message += f"\n\nFailed at: {failure.get('failed_at','—')}"
                if failure.get('requests'):
                    message += '\n\nRequest details:\n'+json.dumps(failure['requests'],ensure_ascii=False,indent=2)
            if self.recalculation.get('warning_details'):
                message += '\n\nWarnings:\n'+json.dumps(self.recalculation['warning_details'],ensure_ascii=False,indent=2)
            persistent_notification.async_create(self.hass,message,
                title='Solar Yield Forecast — model recalculation',
                notification_id=f'solar_yield_forecast_recalculate_{self.entry.entry_id}')

    def _model_status(self):
        if self.recalculation.get('status')=='running':
            return 'recalculating'
        if self.weather_error:
            return ('weather_stale' if usable_forecast(self.data,datetime.now(timezone.utc),self.tz)
                    else 'weather_unavailable')
        if self.cal_days>=3:
            return 'ready' if self.shape_factors else 'calibration_only'
        if len(self.actuals)>=3:
            return 'history_loaded'
        return 'collecting_history' if self.actuals else 'no_history'

    def _shape_signature(self):
        """Invalidate a learned profile only when the physical system changes."""
        return json.dumps({
            "profile_version": 3,
            "power_sensor": self.config.get("dc_power_sensor", DEFAULT_DC_SENSOR),
            "latitude": self.config.get(CONF_LATITUDE),
            "longitude": self.config.get(CONF_LONGITUDE),
            "groups": self.groups,
            "time_zone": self.time_zone,
        }, sort_keys=True, separators=(",", ":"))

    def _seasonal_signature(self):
        return [self._archive_signature(), self.config.get("daily_sensor", DEFAULT_DAILY_SENSOR),
                self.config.get("balance", {}).get("temp_loss", 0)]

    def _archive_signature(self):
        values=json.loads(self._shape_signature())
        values.pop('profile_version',None)
        return json.dumps(values,sort_keys=True,separators=(',',':'))

    async def _one_group(self, base, group, extras):
        params = {
            "latitude": self.config[CONF_LATITUDE],
            "longitude": self.config[CONF_LONGITUDE],
            "hourly": "global_tilted_irradiance,temperature_2m,wind_speed_10m,cloud_cover,direct_radiation,diffuse_radiation,shortwave_radiation",
            "tilt": group["tilt"],
            "azimuth": open_meteo_azimuth(group["azimuth"]),
            "timezone": self.time_zone,
            "timeformat": "unixtime",
            **extras,
        }
        primary = base == API_FORECAST
        key = tuple(sorted(params.items()))
        cached = self._responses.get(key) if primary else None
        now = datetime.now(timezone.utc)
        full_time = datetime.fromisoformat(self.weather_received_at) if self.weather_received_at else None
        headers = (conditional_headers(cached, now, self.tz)
                   if full_time and 0 <= (now - full_time).total_seconds() < 21600 else {})
        for attempt in range(1 if primary else 2):
            try:
                async with self.session.get(base, params=params, headers=headers, timeout=ClientTimeout(total=30)) as response:
                    if primary and response.status == 304:
                        if not headers or not conditional_headers(cached, datetime.now(timezone.utc), self.tz):
                            raise ValueError("Unexpected weather revalidation")
                        return key, cached, False
                    response.raise_for_status()
                    data = await response.json(content_type=None)
                    if not isinstance(data, dict):
                        raise ValueError("Invalid weather result")
                    if data.get('error'):
                        raise ValueError(data.get('reason','Open-Meteo API error'))
                    if primary:
                        validators = {}
                        if tag := response.headers.get("ETag"):
                            validators["If-None-Match"] = tag
                        elif modified := response.headers.get("Last-Modified"):
                            validators["If-Modified-Since"] = modified
                        return key, (datetime.now(timezone.utc), validators, data), True
                    return data
            except (ClientError,asyncio.TimeoutError,ValueError) as exc:
                retryable = (isinstance(exc,(ClientConnectionError,asyncio.TimeoutError))
                    or isinstance(exc,ClientResponseError) and exc.status>=500)
                if not primary and attempt == 0 and retryable and not (
                        getattr(exc, "headers", None) and exc.headers.get("Retry-After")):
                    await asyncio.sleep(1)
                    continue
                detail=('request timed out after 30 seconds' if isinstance(exc,asyncio.TimeoutError)
                        else str(exc) or type(exc).__name__)
                details={'provider_url':base,'group_id':group['id'],
                    'exception_type':type(exc).__name__,'http_status':getattr(exc,'status',None),
                    'attempts':attempt+1,'timeout_seconds':30,
                    'retry_after':getattr(exc,'headers',{}).get('Retry-After') if getattr(exc,'headers',None) else None}
                raise WeatherRequestError(f"Open-Meteo group {group['id']}: {detail}",[details]) from exc

    def _weather_groups(self):
        """Keep electrical coefficients out of the physical archive signature."""
        loss = self.config.get("balance", {}).get("temp_loss", 0)
        return [dict(g, temp_loss=loss) for g in self.groups]

    async def _get_groups(self, base, extras):
        semaphore = asyncio.Semaphore(3)
        blocked = None

        async def get(group):
            nonlocal blocked
            async with semaphore:
                if blocked:
                    raise WeatherRequestError("Batch interrupted", [])
                try:
                    return await self._one_group(base, group, extras)
                except WeatherRequestError as exc:
                    if any(r.get("retry_after") or r.get("http_status") == 429 for r in exc.details):
                        blocked = exc
                    raise
        # Drain the batch even if one orientation fails: no orphan requests or
        # response writes may continue after the caller reports completion.
        responses = await asyncio.gather(*(get(g) for g in self.groups),return_exceptions=True)
        failures=[r for r in responses if isinstance(r,BaseException)]
        if failures:
            if isinstance(failures[0],WeatherRequestError):
                raise WeatherRequestError('; '.join(str(r) for r in failures),
                    [d for r in failures for d in getattr(r,'details',[])]) from failures[0]
            raise failures[0]
        if base != API_FORECAST:
            return combine_weather(responses, self._weather_groups())
        cache = {key: entry for key, entry, _ in responses}
        payloads = [entry[2] for _, entry, _ in responses]
        hourly = combine_weather(payloads, self._weather_groups())
        try:
            quarters = combine_weather(payloads, self._weather_groups(), section="minutely_15", interval_seconds=900)
            rows = quarter_weather_rows(merge_quarter_hourly(hourly, quarters))
        except ValueError:
            _LOGGER.warning("Incomplete 15-minute forecast; using hourly means")
            rows = quarter_weather_rows(hourly)
        checked = datetime.now(timezone.utc)
        revision = await self.hass.async_add_executor_job(checked_rows, rows, checked, self.tz)
        return rows, hourly, revision, cache, checked, all(new for _, _, new in responses)

    @staticmethod
    def _ensemble_mean(response):
        """Collapse individual ensemble members into the provider mean."""
        hourly = response.get("hourly") or {}
        times = hourly.get("time") or []
        result = {"time": times}
        for variable in ("global_tilted_irradiance", "temperature_2m", "wind_speed_10m"):
            member_keys = sorted(key for key in hourly if key.startswith(f"{variable}_member"))
            if member_keys and variable in hourly:
                member_keys.insert(0, variable)  # un-suffixed control member
            elif not member_keys and variable in hourly:
                result[variable] = hourly[variable]
                continue
            values = []
            for index in range(len(times)):
                members = []
                for key in member_keys:
                    row = hourly.get(key) or []
                    if index < len(row):
                        try:
                            value = float(row[index])
                            if math.isfinite(value):
                                members.append(value)
                        except (TypeError, ValueError):
                            pass
                values.append(sum(members)/len(members) if members else None)
            result[variable] = values
        return {**response, "hourly": result}

    async def _maybe_refresh_ensemble(self, now):
        """Refresh the lower-resolution 30-day ensemble at most every 6 h."""
        if self.ensemble_last_attempt is not None and now-self.ensemble_last_attempt < timedelta(hours=6):
            return
        self.ensemble_last_attempt = now
        try:
            semaphore = asyncio.Semaphore(3)
            async def get(group):
                async with semaphore:
                    response = await self._one_group(API_ENSEMBLE, group, {
                        "models": "ncep_gefs05", "forecast_days": 31,
                    })
                    return self._ensemble_mean(response)
            responses = await asyncio.gather(*(get(group) for group in self.groups), return_exceptions=True)
            for response in responses:
                if isinstance(response, BaseException):
                    raise response
            self.ensemble_rows = combine_weather(responses, self._weather_groups())
            for row in self.ensemble_rows:
                row["forecast_source"] = "ensemble"
        except (ClientError, asyncio.TimeoutError, ValueError, KeyError) as exc:
            # The accurate 16-day forecast remains usable when the optional
            # long-range ensemble is temporarily unavailable.
            _LOGGER.warning("Long-range ensemble unavailable; keeping previous data: %s", exc)

    def _combined_forecast_rows(self):
        """Prefer the regular high-resolution forecast over ensemble overlap."""
        combined = {int(row["end"]): row for row in self.forecast_rows}
        for row in self.ensemble_rows:
            combined.setdefault(int(row["end"]), row)
        return [combined[key] for key in sorted(combined)]

    async def _maybe_refresh_archive(self, now):
        if self.archive_last_attempt is not None and (now - self.archive_last_attempt < timedelta(hours=20)):
            return
        self.archive_last_attempt = now
        if not self.actuals and not self.power_archive.bins:
            return
        today = now.astimezone(self.tz).date()
        archive_end = today - timedelta(days=5)
        earliest=(datetime.fromisoformat(min(self.actuals)).date() if self.actuals else today)
        if self.power_archive.bins:
            earliest=min(earliest,datetime.fromtimestamp(min(self.power_archive.bins),self.tz).date())
        archive_start = max(today - timedelta(days=90), earliest)
        if archive_start > archive_end:
            return
        try:
            self._archive_error = None
            self.archive_rows = await self._get_groups(API_ARCHIVE, {
                "start_date": archive_start.isoformat(),
                "end_date": archive_end.isoformat(),
            })
            self._update_seasonal()
        except (ClientError, asyncio.TimeoutError, ValueError, KeyError) as exc:
            self._archive_error = str(exc) or type(exc).__name__
            _LOGGER.warning("Historical Open-Meteo unavailable; keeping calibration: %s", exc)

    def _actual_today(self, now):
        today = now.astimezone(self.tz).date().isoformat()
        return float(self.actuals[today]) if today in self.actuals else None

    def _update_seasonal(self):
        self.seasonal_days = update_days(
            self.seasonal_days, self.power_archive.bins, self.archive_rows,
            self.actuals, datetime.now(self.tz), self.tz
        )

        if self.archive_rows:
            eligible = {day: value for day, value in self.actuals.items()
                        if not self.seasonal_days.get(day, {}).get("limited")}
            self.factor, self.cal_days, self.training_error = calibration(
                eligible, self.archive_rows, datetime.now(self.tz).date().isoformat(), self.tz
            )

    def _persist(self,force=False):
        current=time.monotonic()
        if not force and self._last_store_schedule is not None and current-self._last_store_schedule<180:
            return
        self._last_store_schedule=current
        self.store.async_delay_save(lambda: {
            'seasonal_signature': self._seasonal_signature(),
            'seasonal_days': self.seasonal_days,
            'power_archive':self.power_archive.snapshot(),
            'power_archive_signature':self._archive_signature(),
            "actuals": self.actuals,
            "actuals_sensor": self.config.get("daily_sensor", DEFAULT_DAILY_SENSOR),
            "history_import": self.history_import,
            "daily_baselines": self.daily_baselines,
            'forecast_ledger': self.forecast_ledger,
            "daily_errors": self.daily_errors,
            # Short-term live comparisons are separate from the measured
            # 90-day archive and are not treated as complete history coverage.
            "live_comparisons": self.live_comparisons[-5000:],
            # The installation's validated intraday geometry is stable across
            # Home Assistant restarts.  A configuration signature prevents a
            # profile learned for an old array layout from being reused.
            "shape_factors": self.shape_factors,
            "shape_report": self.shape_report,
            "shape_profile_updated_at": self.shape_profile_updated_at,
            "shape_signature": self._shape_signature(),
        }, 1)

    def _update_scorecard(self, now, result):
        local = now.astimezone(self.tz)
        today = local.date().isoformat()
        previous_count = sum(len(v) for v in self.forecast_ledger.values())
        capture(self.forecast_ledger, result, now, self.tz, INTEGRATION_VERSION,
                self._archive_signature(), self.weather_updated_at)
        result['forecast_ledger_history'], result['forecast_ledger_summary'] = score(
            self.forecast_ledger, self.actuals, today)
        if sum(len(v) for v in self.forecast_ledger.values()) != previous_count:
            self._persist(force=True)
        for row in result.get("daily", []):
            day = row["date"]
            if day not in self.daily_baselines:
                self.daily_baselines[day] = {
                    "kwh": row["kwh"], "recorded_at": now.isoformat(),
                    "lead_days": (datetime.fromisoformat(day).date() - local.date()).days,
                    "late": day == today and local.hour >= 11,
                }
        for day, snapshot in list(self.daily_baselines.items()):
            if day >= today or day in self.daily_errors or day not in self.actuals:
                continue
            actual = self.actuals[day]
            if actual > 1:
                self.daily_errors[day] = {
                    "forecast_kwh": snapshot["kwh"], "actual_kwh": round(actual, 2),
                    "error_percent": round(100 * (snapshot["kwh"] - actual) / actual, 1),
                    "abs_error_percent": round(100 * abs(snapshot["kwh"] - actual) / actual, 1),
                    "late": snapshot.get("late", False),
                    "lead_days": snapshot.get("lead_days"),
                }
        cutoff = (local.date()-timedelta(days=730)).isoformat()
        self.daily_baselines = {k:v for k,v in self.daily_baselines.items() if k >= cutoff}
        self.daily_errors = {k:v for k,v in self.daily_errors.items() if k >= cutoff}
        errors = [v["abs_error_percent"] for k,v in sorted(self.daily_errors.items())[-30:] if v.get("lead_days",0) >= 1]
        result["forward_error_percent"] = round(sum(errors)/len(errors),1) if errors else None
        result["forward_error_days"] = len(errors)
        result["forecast_baselines"] = {k:v for k,v in sorted(self.daily_baselines.items())[-8:]}
        result['legacy_forecast_history'] = [
            {'date': day, 'kwh': value['kwh'], 'kind': 'legacy',
             'recorded_at': value.get('recorded_at'), 'lead_days': value.get('lead_days'),
             'late': value.get('late', False)}
            for day, value in sorted(self.daily_baselines.items())
        ]
        result["forecast_accuracy_history"] = [{"date":k, **v} for k,v in sorted(self.daily_errors.items())[-30:]]
        result["comparison_history"] = self.live_comparisons[-96:]
        self._persist()

    def _build_data(self):
        now = datetime.now(timezone.utc)
        self.power_archive.flush(now.timestamp())
        live_scale, live_samples = recent_live_scale(self.live_comparisons, now, self.tz)
        result = forecast_summary(
            self._combined_forecast_rows(), self.factor, self._actual_today(now), now,
            self.shape_factors, tz=self.tz, today_scale=live_scale,
        )
        result.update({
            'integration_version': INTEGRATION_VERSION,
            'weather_updated_at':self.weather_updated_at,  # Legacy source-check timestamp
            'weather_checked_at':self.weather_updated_at,
            'weather_received_at':self.weather_received_at,
            'weather_changed_at':self.weather_changed_at,
            'weather_revision':self.weather_revision,
            'local_calculated_at':now.isoformat(),
            'weather_status':'stale' if self.weather_error else 'fresh',
            'last_refresh_error':self.weather_error,
            'recalculation':dict(self.recalculation),
            'recalculation_status':self.recalculation['status'],
            "factor_percent": round(self.factor * 100, 1),
            "calibration_days": self.cal_days,
            "training_error": self.training_error,
            "updated_at": now.isoformat(),
            "actual_today": self._actual_today(now),
            "shape_calibration": self.shape_report,
            "shape_factors_utc": self.shape_factors,
            "shape_profile_updated_at": self.shape_profile_updated_at,
            'power_archive':{'retention_days':90,'resolution_minutes':15,
                'stored_intervals':len(self.power_archive.bins),
                'first_interval':datetime.fromtimestamp(min(self.power_archive.bins),self.tz).isoformat() if self.power_archive.bins else None},
            "live_correction_samples": live_samples,
            "history_import": self.history_import,
            'model_status':self._model_status(),
            "site": {
                "name": self.config.get("site_name", self.entry.title),
                "latitude": self.config.get(CONF_LATITUDE),
                "longitude": self.config.get(CONF_LONGITUDE),
                "time_zone": self.time_zone,
                "panel_groups": self.groups,
                "capacity_kwp": round(sum(float(group.get("kwp", 0)) for group in self.groups), 3),
            },
        })
        self._update_scorecard(now, result)
        result["forward_status"] = (
            "validated" if result.get("forward_error_days") else "awaiting_completed_day"
        )
        return result

    async def _async_update_data(self):
        if self._stopped:
            raise asyncio.CancelledError
        if self._weather_task is None or self._weather_task.done():
            self._weather_task = self.hass.async_create_task(self._poll_weather())
        return await asyncio.shield(self._weather_task)

    async def _poll_weather(self):
        now = datetime.now(timezone.utc)
        if self._retry_at and now < self._retry_at:
            # HA coalesces deadlines to a one-second precision. Avoid an early spin.
            self.update_interval = max(timedelta(seconds=2), self._retry_at - now)
            raise UpdateFailed(f"Weather retry scheduled for {self._retry_at.isoformat()}")
        try:
            data = await self._async_fetch_model()
            self._failures = 0
            return data
        except Exception:
            self._failures += 1
            raise
        finally:
            now = datetime.now(timezone.utc)
            checked = datetime.fromisoformat(self.weather_updated_at) if self.weather_updated_at else now
            due = next_check(now, self.tz, self.forecast_ledger, self._failures, self.weather_error, checked)
            self._retry_at = due if self._failures else None
            self.update_interval = due - now

    async def _async_fetch_model(self):
        previous = (self.forecast_rows, self._hourly_weather, self._responses, self.weather_updated_at,
                    self.weather_received_at, self.weather_changed_at, self.weather_revision)
        try:
            now = datetime.now(timezone.utc)
            self._publish_recalculation('archive_weather')
            await self._maybe_refresh_archive(now)
            # Thirty retrospective days feed robust shape learning. The regular
            # API supplies the accurate first 16 days; GFS ensemble extends the
            # daily estimate to one month.
            self._publish_recalculation('forecast_weather')
            # Bound retention to an actual forecast request for this exact check.
            self._forecast_request = (self.weather_updated_at, datetime.now(timezone.utc).timestamp())
            batch = await self._get_groups(API_FORECAST, {"forecast_days": 16, "past_days": 30, "minutely_15": "global_tilted_irradiance,temperature_2m,wind_speed_10m"})
            self._publish_recalculation('long_range_weather')
            await self._maybe_refresh_ensemble(now)
            rows, hourly, revision, cache, checked, full = batch
            self._publish_recalculation('profile_training')
            await self._learn_shape(now, rows)
            # Commit all orientations together, with no yield between weather and local publication.
            if revision != self.weather_revision:
                self.forecast_rows, self._hourly_weather = rows, hourly
                self.weather_revision = revision
                self.weather_changed_at = checked.isoformat()
            self._responses = cache
            self.weather_updated_at = checked.isoformat()
            if full:
                self.weather_received_at = checked.isoformat()
            self.weather_error = None
            return self._build_data()
        except Exception as exc:
            (self.forecast_rows, self._hourly_weather, self._responses, self.weather_updated_at,
             self.weather_received_at, self.weather_changed_at, self.weather_revision) = previous
            detail = str(exc) or ('request timed out' if isinstance(exc,asyncio.TimeoutError) else type(exc).__name__)
            self.weather_error={'message':detail,'type':type(exc).__name__,
                'failed_at':datetime.now(timezone.utc).isoformat(),
                'stage':self._active_update_stage,'requests':getattr(exc,'details',[])}
            self.data = {
                **(self.data or {}),
                'weather_status': 'stale' if self.weather_updated_at else 'unavailable',
                'last_refresh_error': dict(self.weather_error),
                'model_status': self._model_status(),
                'recalculation_status': self.recalculation['status'],
            }
            raise UpdateFailed(f'Open-Meteo forecast failed: {detail}') from exc

        finally:
            self._forecast_request = None

    async def _learn_shape(self, now, rows=None):
        if rows is None:
            rows = self.forecast_rows
        today = now.astimezone(self.tz).date().isoformat()
        if self._shape_day == today:
            return
        self._shape_day = today
        try:
            entity = self.config.get("dc_power_sensor", DEFAULT_DC_SENSOR)
            hours={};recorder_error=None
            if 'recorder' in self.hass.config.components:
                from homeassistant.components.recorder import get_instance
                from homeassistant.components.recorder.history import get_significant_states
                try:
                    # Bound peak memory on installations with high-frequency
                    # power sensors; retain only integrated bins across chunks.
                    cursor=now-timedelta(days=90)
                    while cursor<now:
                        stop=min(now,cursor+timedelta(days=3))
                        history=await get_instance(self.hass).async_add_executor_job(partial(
                            get_significant_states,self.hass,cursor,stop,entity_ids=[entity],
                            significant_changes_only=False,minimal_response=False,no_attributes=False))
                        states=[]
                        for state in history.get(entity,[]):
                            try:
                                value=float(state.state)
                                unit=state.attributes.get('unit_of_measurement','').lower()
                                value=value/1000 if unit=='w' else value if unit=='kw' else None
                            except (ValueError,TypeError):
                                value=None
                            stamp=max(cursor.timestamp(),state.last_updated.timestamp())
                            states.append((stamp,value))
                        chunk=await self.hass.async_add_executor_job(power_hours,states,stop.timestamp(),900)
                        for stamp,row in chunk.items():
                            # Chunks can split a quarter: sum their disjoint
                            # coverage instead of replacing half an interval.
                            target=hours.setdefault(stamp,[0.,0.])
                            target[0]+=row[0];target[1]+=row[1]
                        cursor=stop
                except Exception as exc:
                    recorder_error=str(exc) or type(exc).__name__
                    _LOGGER.warning('Recorder history read failed; using measured archive: %s',recorder_error)
            self.power_archive.flush(now.timestamp())
            self.power_archive.merge_recorder(hours,now.timestamp())
            self._update_seasonal()
            measured={**self.power_archive.bins}
            for stamp,row in hours.items():
                if row[1]>=measured.get(stamp,[0,0])[1]:
                    measured[stamp]=row
            weather={int(row['end']):row for row in quarter_weather_rows(self.archive_rows)}
            weather.update({int(row['end']):row for row in rows})
            training = [row for row in weather.values()
                        if not self.seasonal_days.get(day_of_hour(
                            row["end"], row.get("interval_seconds", 900), self.tz
                        ), {}).get("limited")]
            candidate, report = learn_profile(measured,training,self.factor,today,self.tz,self.shape_factors)
            report['power_archive_intervals']=len(self.power_archive.bins)
            report['recorder_error']=recorder_error
            if candidate:
                self.shape_factors = candidate
                self.shape_profile_updated_at = now.isoformat()
                self.shape_report = {**report, "profile_source": "newly_validated",
                    'active_profile':{key:report.get(key) for key in (
                        'training_dates','validation_dates','training_days','validation_days',
                        'confidence_percent','before_wape_percent','after_wape_percent')}}
                # Today's stored comparisons were made against the previous
                # model. Reusing them would immediately counteract the newly
                # learned profile with an obsolete live scale.
                retained = []
                for sample in self.live_comparisons:
                    try:
                        sample_day = datetime.fromisoformat(sample["time"]).astimezone(self.tz).date().isoformat()
                    except (KeyError, TypeError, ValueError):
                        continue
                    if sample_day != today:
                        retained.append(sample)
                self.live_comparisons = retained
            elif self.shape_factors:
                # A short Recorder window or one unusual validation day must
                # not erase a profile already validated for the same physical
                # array.  It remains active until a new profile passes.
                self.shape_report = {
                    **report,
                    'active_profile':self.shape_report.get('active_profile',{}),
                    "latest_candidate_status": report.get("status"),
                    "status": "persisted_active",
                    "profile_source": "stored_validated_profile",
                    "profile_updated_at": self.shape_profile_updated_at,
                }
            else:
                self.shape_report = report
        except Exception:
            # Optional calibration must never make the main forecast unavailable.
            _LOGGER.exception("Could not learn intraday power profile")
            if self.shape_factors:
                self.shape_report = {
                    "status": "persisted_active",
                    'active_profile':self.shape_report.get('active_profile',{}),
                    "latest_candidate_status": "history_error",
                    "profile_source": "stored_validated_profile",
                    "profile_updated_at": self.shape_profile_updated_at,
                }
            else:
                self.shape_report = {"status": "history_error"}

    def _ingest_state(self, state):
        if state is None or state.state in ("unknown", "unavailable", "none"):
            return False
        try:
            value = float(state.state)
            if not math.isfinite(value) or not 0 <= value <= 1000:
                return False
        except (TypeError, ValueError):
            return False
        stamp = state.last_updated.astimezone(self.tz)
        day = stamp.date()
        if stamp.hour < 4 and value > 3:
            day -= timedelta(days=1)
        key = day.isoformat()
        old = self.actuals.get(key, -1)
        if value <= old:
            return False
        self.actuals[key] = value
        self._persist()
        return True

    @callback
    def _energy_changed(self, event):
        if self._ingest_state(event.data.get("new_state")) and self.forecast_rows:
            self._local_update()

    @callback
    def _local_update(self, _now=None):
        """Notify entities without postponing HA polling or clearing a provider failure."""
        if self.forecast_rows and not self._stopped:
            self.data = self._build_data()
            self.async_update_listeners()

    @callback
    def _power_changed(self, event):
        state = event.data.get("new_state")
        if state is None:
            return
        self._archive_power_state(state)
        if not self.forecast_rows:
            return
        try:
            value = float(state.state)
            if not math.isfinite(value) or value < 0:
                return
            unit = str(state.attributes.get("unit_of_measurement", "W")).lower()
            power_kw = value if unit == "kw" else value / 1000.0
            if unit not in ("kw", "w"):
                return
            now = datetime.now(timezone.utc)
            if self.live_comparisons and (now - datetime.fromisoformat(self.live_comparisons[-1]["time"]) < timedelta(minutes=5)):
                return
            normalizers = daily_shape_normalizers(self.forecast_rows, self.shape_factors, self.tz)
            predicted = None
            for row in self.forecast_rows:
                seconds = row.get("interval_seconds", 3600)
                start = row["end"] - seconds
                if start <= now.timestamp() < row["end"]:
                    day = day_of_hour(row["end"], seconds, self.tz)
                    shape = interval_shape(start, seconds, self.shape_factors)
                    predicted = row["kw"] * self.factor * shape / normalizers.get(day, 1.0)
                    break
            if predicted is None or predicted < 0.2:
                return
            self.live_comparisons.append({
                "time": now.isoformat(),
                "actual_kw": round(power_kw,2),
                "forecast_interval_mean_kw": round(predicted,2),
            })
            self.live_comparisons = self.live_comparisons[-5000:]
            self._local_update()
        except (ValueError, TypeError, OverflowError):
            return

    @callback
    def async_start_tracking(self):
        self._stopped = False
        if self._unsub_local is None:
            self._unsub_local = async_track_time_interval(self.hass, self._local_update, timedelta(minutes=5))
        self.import_archive.start()
        self.tariff_samples.start()
        state=self.hass.states.get(self.config.get('dc_power_sensor',DEFAULT_DC_SENSOR))
        if state is not None:
            self._archive_power_state(state)
        if self._unsub_energy is None:
            self._unsub_energy = async_track_state_change_event(
                self.hass, [self.config.get("daily_sensor", DEFAULT_DAILY_SENSOR)], self._energy_changed
            )
        if self._unsub_power is None:
            self._unsub_power = async_track_state_change_event(
                self.hass, [self.config.get("dc_power_sensor", DEFAULT_DC_SENSOR)], self._power_changed
            )

    @callback
    def async_stop_tracking(self):
        self._stopped = True
        self._forecast_request = None
        if self._weather_task and not self._weather_task.done():
            self._weather_task.cancel()
        if self._unsub_local:
            self._unsub_local()
            self._unsub_local = None
        self.import_archive.stop()
        self.tariff_samples.stop()
        self.power_archive.observe(datetime.now(timezone.utc).timestamp(),None)
        self._persist(force=True)
        if self._unsub_power:
            self._unsub_power()
            self._unsub_power = None
        if self._unsub_energy:
            self._unsub_energy()
            self._unsub_energy = None

    def _archive_power_state(self,state):
        value=None
        try:
            raw=float(state.state)
            unit=str(state.attributes.get('unit_of_measurement','')).lower()
            if math.isfinite(raw) and raw>=0 and unit in ('w','kw') and not state.attributes.get('restored'):
                value=raw/1000 if unit=='w' else raw
        except (ValueError,TypeError):
            pass
        self.power_archive.observe(datetime.now(timezone.utc).timestamp(),value)
        self._persist()
