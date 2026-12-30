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

### 1.20.0 · Optimizer / Оптимизатор / מיטוב

Use synthetic readings and a fixed site clock. Review the [daily plan](README.md#план-на-ближайшие-дни) and [month boundaries](README.md#как-заряд-переходит-между-месяцами).

| English | Русский | עברית |
|---|---|---|
| Test explicit reserve selection, a single SEM, unique auto-detection and finally manual fallback (20%). | Проверьте по порядку явную привязку резерва, единственный SEM, поиск по имени и ручное значение (20%). | בדקו לפי הסדר בחירה מפורשת של רזרבה, התקנת SEM יחידה, זיהוי ייחודי לפי שם ולבסוף ערך ידני (20%). |
| For an ambiguous or unavailable reserve, require a 100% model floor, no discharge, no daily or SEM recommendation. | При неоднозначном или недоступном резерве проверьте минимум модели 100%, отсутствие разряда, суточного плана и рекомендаций SEM. | אם מקור הרזרבה אינו חד משמעי או אינו זמין, ודאו סף של 100% במודל ללא פריקה, תוכנית יומית או המלצות SEM. |
| Check the ₪5 default, limits and clearing either entity. Compare missing, zero and below-reserve SOC. | Проверьте порог 5 ₪, допустимые границы и очистку каждого поля источника. Различайте отсутствие показаний, 0% и заряд ниже резерва. | בדקו את סף ברירת המחדל 5 ₪, את הגבולות ואת ניקוי שני השדות בנפרד. השוו קריאה חסרה, אפס וטעינה מתחת לרזרבה. |
| Test the stricter usable capacity floor. Below it, surplus PV charges first and no discharge is allowed. | Проверьте более строгий минимум полезной ёмкости. Ниже него требуется приоритет заряда от солнца без разряда. | בדקו סף מחמיר לפי הקיבולת השימושית. מתחת לסף יש לתת עדיפות לטעינה מהשמש ללא פריקה. |
| Check complete meter hours, gaps, the 28-day history and configured load. Exclude future readings from historical profiles. | Проверьте полные часы, пропуски, 28 дней истории и заданную нагрузку. Исключите из профиля данные будущих дат. | בדקו שעות מלאות, פערים, היסטוריה של 28 ימים וצריכה מוגדרת. הוציאו נתונים עתידיים מהפרופיל ההיסטורי. |
| Exercise background and report refreshes, a partial first interval, forecast gaps, clock changes, dated rates and prorated export targets. | Проверьте фоновое обновление и запрос отчёта, неполный первый интервал, пропуски прогноза, перевод часов, тарифы по датам и долю норматива. | בדקו עדכון ברקע ובקשת דוח, מקטע ראשון חלקי, חוסרים בתחזית, מעבר שעון, תעריפים לפי תאריך וחלק יחסי מיעד היצוא. |
| Verify common starting SOC, December carryover, reset, changes to later months and the sign of the energy adjustment. Keep bills unchanged. | Проверьте общий начальный заряд, перенос из декабря, сброс, пересчёт следующих месяцев и знак поправки на запас. Счёт должен остаться прежним. | בדקו טעינה התחלתית זהה, מעבר מדצמבר, איפוס, חישוב החודשים הבאים וסימן התיקון לערך האנרגיה. החשבון צריך להישאר ללא שינוי. |
| Test gains below, at and above both thresholds. Keep the ranking available and check that no SEM or inverter commands are sent. | Проверьте выигрыш ниже, на уровне и выше обоих порогов. Рейтинг остаётся доступным, команды SEM и инвертору не отправляются. | בדקו תוספת תועלת מתחת לשני הספים, בדיוק בגבול ומעליו. ודאו שהדירוג זמין ושאין פקודות לממיר או ל־SEM. |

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

### 1.21.0 · Model control / Управление по модели / בקרה לפי המודל

- Test single-site pairing, explicit activation, background refresh, expiry, drift, manual edits and recovery using synthetic telemetry. Keep the switch outside the sandbox. Verify OFF never changes SEM through report navigation.
- На тестовых данных проверьте привязку одной станции, явное включение, пересчёт, истечение плана, отклонение заряда, ручные изменения и восстановление. Переключатель остаётся за пределами изолированного отчёта. Навигация не включает управление.
- בדקו בנתונים מדומים שיוך יחיד, הפעלה מפורשת, עדכון, תפוגה, סטיית טעינה, שינוי ידני ושחזור. השאירו את המתג מחוץ לדוח המבודד. ניווט אינו מפעיל בקרה.
