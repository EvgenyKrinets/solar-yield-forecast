## Solar Yield Forecast 1.16.2

### Русский

В энергобалансе и сверке счёта теперь видны число часов, объём в кВт·ч и доля импорта, распределённого по тарифам пропорционально времени. Этот объём уже входит в покупку из сети. Отдельно прибавлять его к расходу не нужно.

- Если тариф меняется в 23:17, Solar сохраняет показания накопительного счётчика импорта в 23:00, 23:17 и 00:00. Для расчёта подходят только последовательные показания, согласованные с часовым итогом Recorder и доступными полными пятиминутными данными. Точность зависит от частоты обновления счётчика. Показания старше двух минут пропускаются.
- Если показаний на границах нет, Solar использует полные пятиминутные данные. При смене тарифа в 23:17 по времени делится только импорт с 23:15 до 23:20. Если остался один часовой итог, оценивается весь час. Пропуск часового итога остаётся пропуском. Новые показания собираются с момента обновления и хранятся локально до 730 дней отдельно для каждого счётчика.
- До завершения первого часа нового дня сохраняется итог предыдущих дней месяца. В разделе настроек энергобаланса видны текущие часы и дни SEM, когда доступна сверка. В WebKit сохранённая сверка открывается с первого касания после редактирования суммы.

Обновите через **HACS → Solar Yield Forecast**, перезапустите Home Assistant и обновите страницу. Существующие настройки сохраняются. В **Настроить → Цены и расписание скидки** проверьте дни начала скидки и время с нулевыми секундами. Форма предлагает начать расписание с сегодняшней даты станции. Для будущего изменения укажите нужный день. При осеннем переводе часов повторяющиеся интервалы различаются по смещению UTC. Для переноса из SEM выберите дату, **Сохранить только расписание** и **Однократно скопировать часы и дни из SEM**. Это меняет только расписание Solar. При ручной установке замените также файл карточки.

### English

Energy balance and bill comparison now show the number of affected hours and the amount (kWh) and share of imports split between tariffs by time weighting. Those kWh are already included in total grid purchases.

- For a tariff change at 23:17, Solar samples the cumulative import meter at 23:00, 23:17 and 00:00. Only consistent readings that reconcile with the Recorder hourly total and available complete five-minute data qualify. Accuracy depends on the meter update interval. Readings older than two minutes are skipped.
- Without boundary readings, Solar uses complete five-minute data. A change at 23:17 requires prorating only the import between 23:15 and 23:20. If only the hourly total remains, the whole hour is prorated. Missing hourly totals stay missing. New samples are collected from the update onward and stored locally per meter for up to 730 days.
- The monthly total for previous days remains visible until the first hour closes. Energy balance settings show current SEM times and days when comparison is available. In WebKit a saved bill opens on the first tap after an amount is edited.

Update via **HACS → Solar Yield Forecast**, restart Home Assistant and refresh the page. Existing settings are preserved. In **Configure → Prices and discount schedule**, check start days and times with zero seconds. The suggested schedule date is today at the site. Select the desired day for a future change. Repeated intervals in autumn are labelled with their UTC offsets. To import from SEM, select a date, **Save schedule only** and **Copy current SEM hours and days once**. This changes only the Solar schedule. For manual installs, replace the card file as well.

### עברית

במאזן האנרגיה ובהשוואה לחשבון מוצגים מספר השעות וכמות החשמל בקוט״ש ובאחוזים שחולקה בין התעריפים לפי משך הזמן. כמות זו כבר כלולה בסך הרכישה מהרשת.

- כשהתעריף משתנה בשעה 23:17, המערכת שומרת את קריאות מונה היבוא המצטבר בשעות 23:00, 23:17 ו־00:00. החישוב משתמש רק בקריאות עקביות שמתאימות לסך השעתי של Recorder ולנתוני חמש דקות מלאים אם הם זמינים. הדיוק תלוי בתדירות העדכון של המונה. קריאות ישנות משתי דקות נפסלות.
- בהיעדר קריאות בגבולות התעריף המערכת משתמשת בנתוני חמש דקות מלאים. עבור שינוי בשעה 23:17 רק הצריכה בין 23:15 ל־23:20 מחולקת לפי הזמן. אם נשאר רק הסך השעתי, החלוקה נעשית לכל השעה. שעות חסרות נשארות חסרות. קריאות חדשות נאספות ממועד העדכון ונשמרות מקומית לכל מונה עד 730 ימים.
- הסיכום החודשי של הימים הקודמים נשמר עד תום השעה הראשונה ביום החדש. בהגדרות מאזן האנרגיה מוצגים הימים והשעות של SEM כאשר ההשוואה זמינה. ב־WebKit השוואה שמורה נפתחת בנגיעה הראשונה לאחר עריכת הסכום.

עדכנו דרך **HACS → Solar Yield Forecast**, הפעילו מחדש את Home Assistant ורעננו את הדף. ההגדרות הקיימות נשמרות. בהגדרות התעריפים בדקו את ימי ההתחלה ואת השעות עם אפס שניות. מועד ההתחלה המוצע הוא היום לפי אזור הזמן של האתר. לשינוי עתידי בחרו את התאריך הרצוי. במעבר לשעון חורף השעות החוזרות מסומנות בהפרשי הזמן מ־UTC. להעתקה מ־SEM בחרו תאריך, **שמירת לוח זמנים בלבד** ו**העתקה חד־פעמית של שעות וימים מ־SEM**. רק לוח הזמנים של Solar ישתנה. בהתקנה ידנית החליפו גם את קובץ הכרטיס.
