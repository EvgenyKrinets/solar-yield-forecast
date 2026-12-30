# Forecast accuracy and diagnosis

The historical October 22 screenshots show a lower predicted midday peak and higher
morning/evening power than the measurements. A uniform multiplier cannot
correct both signs of error. The screenshots alone cannot establish whether
the cause is shading, geometry, weather, DC/AC conversion or interpolation.

## Reading the dashboard and optimization report

Compare metered production with the saved forecasts for the same local day. The current estimate can include updates that were unavailable at the time of the saved forecast. Use the hourly deviations to locate the period of an error.

The optimization report reuses generation and consumption inputs to compare monthly strategies. A change in modeled revenue or morning export does not measure forecast accuracy. Selecting a strategy leaves saved forecasts, meter history and calibration unchanged. The [monthly guide](README.md#как-выбрать-стратегию-на-месяц) explains the scenario comparison and its limits.

### 1.20.0 · Daily forecast plan / План на ближайшие дни / תוכנית לימים הקרובים

**English.** To diagnose an unexpected strategy, open **Optimization** for the current month. Check the [plan](README.md#план-на-ближайшие-дни) time, starting SOC and source of demand. Today shows only the hours left. A missing 15-minute forecast shortens the run of up to three consecutive dates. Without a usable forecast today there is no daily plan. The monthly comparison can still use climate estimates.

If the plan and SEM suggestions are both missing, verify the [Sungrow reserve source](README.md#как-определяется-резерв-sungrow). An ambiguous or unreadable source blocks discharge in the model. Once the reserve is known, check the SOC sensor’s percentage unit. Zero is valid. An unavailable reading starts the plan at the reserve. For missing demand, the model uses hourly averages from up to 28 completed days, then the configured load. **Why this plan** shows the gain for the remaining horizon. **Stored energy value** explains the monthly adjustment for a change in battery energy. Neither figure measures PV error. For forecast accuracy, compare the same saved forecast and production intervals.

**Русский.** Если режим неожиданно изменился, откройте **Оптимизацию** за текущий месяц. Проверьте время начала плана, исходный заряд и источник нагрузки. Сегодня учитываются только оставшиеся часы. Пропуск в прогнозе с шагом 15 минут сокращает план до первой неполной даты. Без прогноза на сегодня оперативного плана нет. Месячное сравнение может использовать климатические оценки.

Если скрыты и план, и подсказки SEM, проверьте источник резерва Sungrow. При неоднозначной привязке или недоступности источника модель исключает разряд. Когда резерв известен, убедитесь, что датчик SOC показывает проценты. Ноль учитывается как показание. Если датчик недоступен, стартовый заряд равен резерву. При пропусках нагрузки используются средние по часам за период до 28 завершённых дней, затем заданная нагрузка. В **Почему выбран этот план** показан выигрыш за оставшийся период, в **Стоимости запаса энергии** — месячная поправка на изменение заряда. Для оценки ошибки выработки сравнивайте сохранённый прогноз и измерения за одни и те же интервалы.

**עברית.** אם האסטרטגיה השתנתה באופן בלתי צפוי, פתחו את **מיטוב** בחודש הנוכחי. בדקו את שעת תחילת התכנון, מצב הטעינה בתחילת התקופה ומקור נתוני הצריכה. היום נכללות רק השעות שנותרו. פער בתחזית לרבע שעה מקצר את רצף התכנון של עד שלושה ימים. ללא תחזית להיום אין תוכנית יומית. ההשוואה החודשית עדיין יכולה להתבסס על נתוני אקלים.

אם התוכנית וההצעות ל־SEM מוסתרות, בדקו את מקור הרזרבה של Sungrow. מקור לא זמין או כמה מקורות אפשריים מונעים פריקה במודל. לאחר זיהוי הרזרבה ודאו שחיישן הטעינה מציג אחוזים. אפס הוא ערך תקין. כשאין קריאה מתחילים ברזרבה. חוסרים בנתוני הצריכה מושלמים לפי ממוצעים שעתיים של עד 28 ימים מלאים ואחר כך לפי הצריכה שהוגדרה. **למה נבחרה התוכנית** מציג את תוספת התועלת לתקופה שנותרה. **שווי האנרגיה האגורה** מציג את התיקון החודשי לשינוי במטען הסוללה. להערכת שגיאת הייצור השוו תחזית שמורה למדידות באותם מקטעי זמן.

## Confirmed implementation issues addressed in 0.6.0

- Recorder samples were averaged by count, biasing results toward times with
  more state changes. They are now integrated as held states over elapsed time.
- Hourly interpolation could change the displayed energy and blur sunrise and
  sunset. Forecast intervals now use the provider's 15-minute means when
  present and energy-conserving hourly means otherwise.
- Interval duration is explicitly included in energy and remaining-day sums.
- Daily calibration is a single scalar based on historical daily energy. It
  cannot learn a morning/evening shading profile. Version 0.7.0 learns time-of-day
  corrections from recorder data, with separate held-out validation days.

## Measurements needed before changing the production model

Use 7–14 complete days of recorder power and energy, including sensor units,
unavailable intervals and the integration's calibration attributes. Confirm
that daily PV energy and DC power describe the same energy boundary. Compare
energy-integrated quarter hours, not instantaneous peaks. Separate morning,
midday and evening bias. Check array orientations, shading and inverter limits.
Select parameters on earlier days and score them on untouched later days.
Forecasts fetched retrospectively are not proof of day-ahead forecast accuracy.

## Alternative sources evaluated

- [Open-Meteo forecast](https://open-meteo.com/en/docs): GTI, temperature and
  wind for all five panel groups without an account. In Israel, 15-minute
  weather is interpolated from hourly data. Retained pending measured comparison.
- [Open-Meteo satellite radiation](https://open-meteo.com/en/docs/satellite-radiation-api):
  useful independent radiation evidence for past intervals, with acquisition
  delays; it is not tomorrow's forecast. It can help distinguish weather error
  from PV conversion/shading error.
- [Solcast](https://www.solcast.io/free-rooftop-solar-forecasting): an alternative
  PV forecast requiring an account/site configuration; hobbyist API quotas
  apply. No account created, key requested, or accuracy advantage assumed.
- [Forecast.Solar in Home Assistant](https://www.home-assistant.io/integrations/forecast_solar/):
  the free offering supports one plane; paid multi-plane support in the HA
  integration is limited to four, while this installation has five groups.

Private recorder exports and home credentials must not be committed to GitHub.

## 0.7.0 calibration safeguards

Seven days of local recorder history are integrated by elapsed time. Older
days train UTC-hour factors; the newest two completed days validate them.
At least six days, four training samples per hour, 12 validation samples and
30 kWh of validation energy are required. Factors are bounded to 0.2–1.5.
They activate only with a 10% relative improvement in retrospective WAPE.
Invalid states and partial hours are excluded. Recorder failure retains the
base forecast. No household history is published. A new Model Today sensor
distinguishes model energy from Today (actual plus remaining).

## 0.9.0 calibration and horizon safeguards

Shape learning reads 30 days and needs at least 19 complete days. Daily
amplitude is removed before hourly ratios are calculated. Ten samples per UTC
hour, five validation days, five-hour smoothing, a 3.5% adjacent-factor limit
and an independent peak-period WAPE check prevent isolated cloudy intervals
from becoming a permanent midday notch. Failure of any gate uses the base
physical model.

The regular forecast API supplies the first 16 days. Days 17–30 use the mean
of the 31-member NCEP GEFS 0.5-degree ensemble. Those long-range values are
marked `source: ensemble` and rendered as striped bars because their local
day-to-day accuracy is inherently lower.

## 0.9.1 short Recorder retention

Seven to eighteen complete power-history days use a conservative fallback:
two days are held out, total validation WAPE must improve by 10%, and peak
WAPE must improve by 3%. The full learner remains preferred from 19 days.
The integration privately retains up to 5,000 five-minute live comparisons so
future learning can extend beyond Home Assistant Recorder's purge window.
