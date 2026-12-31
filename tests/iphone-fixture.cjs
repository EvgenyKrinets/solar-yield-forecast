const fs = require('node:fs');
const { devices } = require('playwright');

const frontend = 'custom_components/solar_yield_forecast/frontend';
const script = fs.readFileSync(frontend + '/solar-comparison-card.js', 'utf8');
const panelTag = script.match(/const SOLAR_PANEL_TAG='([^']+)'/)[1];
const origin = 'https://solar.test';
const date = '2026-10-24';

// Serve the release files unchanged. No Home Assistant server, credentials or network.
async function mount(browser, language, landscape, run, { dailyPlan = false, desktop = false } = {}) {
  const device = desktop ? {viewport:{width:1440,height:960}} : devices[landscape ? 'iPhone 14 landscape' : 'iPhone 14'];
  const context = await browser.newContext({
    ...device, locale: { ru: 'ru-RU', en: 'en-US', he: 'he-IL' }[language],
    timezoneId: 'Asia/Jerusalem',
  });
  const errors = [];
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror', error => errors.push(String(error)));
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.href === origin + '/') {
        return route.fulfill({ contentType: 'text/html', body:
          '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">' +
          '<body style="margin:0"><' + panelTag + '></' + panelTag + '></body>' });
      }
      if (url.origin === origin && url.pathname === '/api/solar_yield_forecast/balance.html') {
        return route.fulfill({ path: frontend + '/balance.html', contentType: 'text/html; charset=utf-8' });
      }
      errors.push('Unexpected request: ' + url);
      return route.abort();
    });
    await page.clock.setFixedTime(new Date(date + 'T12:00:00Z'));
    await page.goto(origin);
    await page.addScriptTag({ content: script });
    const panel = page.locator(panelTag);
    await panel.evaluate((host, { language, date, dailyPlan }) => {
      // Quarter-hour midpoints in Jerusalem. Actual 4 kW, day-ahead 5 kW.
      const start = Date.parse(date + 'T00:00:00+03:00');
      const series = (first, count, power_w) => Array.from({ length: count }, (_, i) => ({
        time: new Date(start + (first + i + 0.5) * 900000).toISOString(), power_w,
      }));
      const points = series(0, 96, 6000);
      const profile = {
        points, actual_points: [...series(-96, 96, 3000), ...series(0, 60, 4000)],
        original: { kind: 'day_ahead', kwh: 120, recorded_at: '2026-10-23T18:00:00Z',
          points: series(0, 96, 5000) },
      };
      const balance = {
        year: 2026, today: date, hour: 15, latitude: 31, longitude: 35,
        offset: [2,2,2,3,3,3,3,3,3,3,2,2], groups: [[48,30,180,32.16]],
        options: { commissioned: '2026-09-01', cost: 100000, bat: 30000, capacity: 40,
          usable: 36, eff: 90, wear: 0.06, limit: 10, load: 38, annual: 0, cap: 15, inverter: 25, fade: 1 },
        rates: Array(12).fill({ price: 0.48, bonus: 0.06, fine: 0.1, day: 0.64,
          night: 0.53, start: 23, end: 7, week1: true }),
        grid: {}, saved: {}, observed: {}, forecast: {}, pv: { '2026-10-01': 50 },
        targets: Array(12).fill(1141.5),
      };
      // Keep the original response as the default to cover cached reports
      // from before per-day planning. Opt in for a two-day SOC handoff.
      if (dailyPlan) {
        Object.assign(balance.options, { reserve_pct: 20, switch_threshold: 5 });
        balance.load_profile = { source: 'meters', days: 21, hours: Array(24).fill(1.5) };
        balance.live_soc = 52;
        balance.daily_plan = {
          date, at: date + 'T11:15:00+03:00', source: 'sensor', load_source: 'meters', floor: 20,
          days: [
            { date, s: 8, sell: false, morning_kwh: 0, start_pct: 52, end_pct: 61,
              pv: 68.5, import_kwh: 4, export_kwh: 38, grid_kwh: 0, hold: false, target_w: 7500,
              delta: 0.7, threshold: 5 / 31, held: false, baseline: 0, min_pct: 44 },
            { date: '2026-10-25', s: 8, sell: false, morning_kwh: 0, start_pct: 61, end_pct: 39,
              pv: 26.5, import_kwh: 6, export_kwh: 5, grid_kwh: 0, hold: false, target_w: 7500,
              delta: 0.1, threshold: 5 / 31, held: true, baseline: 8, min_pct: 26 },
          ],
        };
      }
      host.panel = { config: { entry_id: 'fixture', time_zone: 'Asia/Jerusalem' } };
      host.hass = {
        language, user: { id: 'test', is_admin: true },
        connection: { sendMessagePromise: async () => [] },
        states: {
          'sensor.total_dc_power': { attributes: { unit_of_measurement: 'W' } },
          'sensor.solar_yield_forecast_power_profile_today': { attributes: { points } },
          'sensor.solar_yield_forecast_today': { attributes: {
            daily_forecast: [{ date, kwh: 144 }], daily_actuals: { '2026-10-23': 72, [date]: 60 },
          } },
        },
        callApi: async (method, path) => {
          if (method !== 'GET') throw Error('Unexpected method ' + method);
          if (path.startsWith('history/period/')) return [[]];
          if (path === 'solar_yield_forecast/profile/' + date) return profile;
          if (path === 'solar_yield_forecast/balance/fixture/current') return balance;
          if (path === 'solar_yield_forecast/balance/fixture/2026') return balance;
          if (path === 'solar_yield_forecast/balance/fixture/2027') return {
            ...balance, year: 2027, grid: {}, pv: {},
            rates: balance.rates.map((r, i) => ({ ...r, day: i < 3 ? 0.7 : 0.72 })),
          };
          throw Error('Unexpected endpoint ' + path);
        },
      };
    }, { language, date, dailyPlan });
    const card = panel.locator('solar-comparison-card');
    await card.locator('.original-line').first().waitFor({ state: 'attached' });
    // Initial layout, including font metrics and the first ResizeObserver callback,
    // must complete before interacting with the chart on a cold browser.
    await card.evaluate(async el => {
      await document.fonts.ready;
      for (let i = 0; i < 2; i++) await new Promise(resolve => requestAnimationFrame(resolve));
      if (el.clientWidth <= 0) throw Error('Forecast card is not measurable');
    });
    await run({ page, panel, card, device });
    if (errors.length) throw Error(errors.join('\n'));
  } finally {
    await context.close();
  }
}

module.exports = { mount, date };
