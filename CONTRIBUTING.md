# Contributing

Thank you for helping improve Solar Yield Forecast.

## Before opening an issue

1. Update to the latest release.
2. Restart Home Assistant and reproduce the problem.
3. Check the Home Assistant log for `custom_components.solar_yield_forecast`.
4. Review the known limitations in [README.md](README.md) and [FORECAST_ACCURACY.md](FORECAST_ACCURACY.md).

Never post passwords, tokens, precise residential coordinates or an unredacted Recorder export in a public issue.

## Bug reports

Include:

- Home Assistant version;
- Solar Yield Forecast version;
- installation method;
- source sensor units;
- expected and actual behaviour;
- relevant sanitized log entries;
- sanitized `shape_calibration` attributes when the issue concerns forecast learning.

## Pull requests

Keep changes focused. Explain the problem, the chosen behaviour and how it was tested. User-facing changes should update the README or release notes where appropriate.

Run:

```bash
python -m pytest -q tests
node --test tests/test_card.cjs
python -m compileall -q custom_components/solar_yield_forecast
```

Do not commit private production history, Home Assistant storage files or household coordinates.

For dashboard changes, run both browser suites with Node.js 22 from the repository root.

```bash
npm install --no-save playwright@1.58.2
npx playwright install --with-deps chromium webkit
node tests/browser.cjs
node --test tests/browser-webkit.cjs
```

The WebKit suite loads the bundled card and balance page with mock Home Assistant data. It uses Playwright's iPhone 14 device profiles, taps and synthetic pointer and multi-touch events. Report physical iPhone results separately. Check Safari and Home Assistant Companion for native scrolling, pinch and pan, rotation, safe areas and returning from Energy balance in Russian, English and Hebrew.

### Dashboard and optimization checks

- Keep the two copies of `solar-comparison-card.js` byte-identical. Check the bundled and manually installed card.
- Verify the desktop sidebar, the mobile drawer, keyboard focus, Escape and More. Switch language and theme within a report. Check Hebrew layout and the time axis separately.
- Check that a non-admin can still view the forecast and that losing admin access closes the report. Use synthetic data for screenshots.
- Check the 14 ranked scenarios, ties at the displayed precision, monthly reset and refresh, battery wear and the export priority in watts. Verify the model selection sends no commands to the inverter.
- Keep the morning sales table distinct from the strategy ranking. Reconcile the modeled intervals with the monthly energy total.

### Tariff reference

For tariff changes, use a trusted local checkout of Sungrow Energy Manager 4.2.1.
The standalone comparison covers every elapsed minute of 2027 in Asia/Jerusalem,
including both clock transitions. The CI reference is pinned to the release commit.

```bash
python tests/compare_sem.py ../sungrow-grid-pid
```

Run the HA runtime suite separately from the standalone tests, in a fresh Python 3.12 virtual environment.

```bash
python -m pip install pytest-homeassistant-custom-component==0.13.205 home-assistant-frontend==20250109.2
python -m pytest --asyncio-mode=auto -q .ha-runtime-tests
```

On Python 3.13 with the 2026.2 HA test plugin, run the isolated unittest cases in a second process. The plugin's loop fixture otherwise attempts to reuse an event loop closed by IsolatedAsyncioTestCase.

```bash
python -m pytest --asyncio-mode=auto -q .ha-runtime-tests --ignore=.ha-runtime-tests/test_recorder_units.py
python -m unittest discover -s .ha-runtime-tests -p test_recorder_units.py
```
