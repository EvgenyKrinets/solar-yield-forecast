## Solar Yield Forecast 1.16.1

### Русский

В 1.16.1 раскрытие почасовой таблицы больше не пересоздаёт график при неизменной ширине. Проверки WebKit, HACS и сравнение расписания с Sungrow Energy Manager 4.2.1 теперь обязательны перед публикацией.

В **Настроить → Цены и расписание скидки** задайте местное время с точностью до минуты, например 23:17–07:43. Оставьте секунды нулевыми. Отметьте дни начала интервала. Первая минута включена, время окончания исключено. Равные границы или пустой список дней отключают новые интервалы.

- Цены действуют с начала месяца потребления. Для расписания можно задать отдельную дату, иначе оно действует с начала того же месяца. Можно сохранить только цены или только расписание. По умолчанию новые правила действуют с полуночи. Если договор сохраняет предыдущую ночь, включите её завершение по старым правилам.
- В энергобалансе сверяются текущие часы, дни и часовой пояс с Sungrow Energy Manager. Чтобы перенести действующие настройки без изменения цен, выберите дату, **Сохранить только расписание** и **Однократно скопировать часы и дни из SEM**. Нужен один доступный менеджер с совпадающим часовым поясом и нулевыми секундами. Изменения в SEM не переписывают прошлые счета. Управление батареей не меняется.
- Расчёт сохраняет часовой итог импорта. Используются полные пятиминутные данные Recorder, согласованные с этим итогом. При отсутствии детализации или границе внутри пяти минут энергия делится пропорционально времени в соответствующем интервале. Оценочные часы отмечаются. Отсутствующие часовые итоги остаются пропусками.
- При выбранном счётчике импорта отдельный локальный архив сохраняет доступные пятиминутные приращения за срок до 730 дней. Симуляция учитывает 92, 96 или 100 четвертей часа в сутки при переходах Израиля. Модельные сценарии используют среднюю мощность внутри исходных интервалов.

Обновите интеграцию через HACS, перезапустите Home Assistant и обновите страницу. Сохраните существующую запись. Прежние часы 23 и 7 означают 23:00 и 07:00. При ручной установке замените также файл карточки.

### English

In 1.16.1, expanding the hourly table keeps the chart in place when the width stays the same. WebKit, HACS and schedule comparison with Sungrow Energy Manager 4.2.1 must pass before publication.

In **Configure → Prices and discount schedule**, enter local times such as 23:17–07:43 with zero seconds. Select starting weekdays. Start is inclusive and end exclusive. Equal times or an empty selection disable new windows.

- Prices apply from the first of the consumption month. Schedules can start on a separate date, defaulting to the first of that month. Save prices or schedules independently. New rules apply at midnight by default. Enable **Finish the previous night** if the contract preserves a window already in progress.
- Energy balance compares today's schedule and time zone with Sungrow Energy Manager. To import settings without changing prices, choose a date, **Save schedule only** and **Copy current SEM hours and days once**. This requires one loaded manager, matching time zones and zero seconds. Subsequent SEM edits do not rewrite bills. Solar never operates battery scenes.
- Hourly imports stay authoritative. Complete, reconciled five-minute readings refine the split. For missing detail or a boundary inside five minutes, the affected interval is prorated by elapsed time and flagged as estimated. Missing hourly totals stay missing.
- With an import meter selected, a separate local cache retains available five-minute deltas for up to 730 days. Simulation follows Israel's 92, 96 or 100 quarter-hour days. Scenarios use mean power within source intervals.

Update through HACS, restart Home Assistant and refresh the page. Keep the existing entry. Legacy hours 23 and 7 still mean 23:00 and 07:00. Replace the card file too if installed manually.

### עברית

בגרסה 1.16.1 פתיחת הטבלה השעתית שומרת על הגרף כשהרוחב אינו משתנה. לפני פרסום נדרשות בדיקות WebKit ו־HACS והשוואת לוח הזמנים עם Sungrow Energy Manager 4.2.1.

בהגדרות התעריפים הגדירו שעות מקומיות בדיוק של דקה, למשל 23:17–07:43, עם אפס שניות. סמנו את ימי ההתחלה. שעת ההתחלה כלולה ושעת הסיום אינה כלולה. שעות זהות או רשימה ריקה מבטלות חלונות חדשים.

- המחירים נקבעים מתחילת חודש הצריכה. אפשר לקבוע תאריך נפרד ללוח הזמנים או להשאירו ריק כדי להתחיל בתחילת אותו חודש. אפשר לשמור רק מחירים או רק לוח זמנים. ברירת המחדל מחילה את הכללים החדשים מחצות. אם החוזה שומר על לילה שכבר התחיל, בחרו בסיום הלילה הקודם לפי הכללים הישנים.
- מאזן האנרגיה משווה את השעות, הימים ואזור הזמן הנוכחיים עם Sungrow Energy Manager. להעתקה ללא שינוי במחירים בחרו תאריך, **שמירת לוח זמנים בלבד** ו**העתקה חד־פעמית של שעות וימים מ־SEM**. נדרש מנהל יחיד עם אזור זמן זהה ואפס שניות. שינויים עתידיים ב־SEM אינם משנים חשבונות קודמים. המערכת אינה מפעילה סצנות של הסוללה.
- סך היבוא השעתי נשמר. החלוקה משתמשת בנתוני חמש דקות מלאים שתואמים לסך השעתי. כשאין פירוט או כשהגבול חל בתוך חמש דקות, החלוקה במרווח המתאים נעשית לפי משך הזמן ומסומנת כאומדן. שעות חסרות נשארות חסרות.
- בבחירת מונה יבוא נשמרים נתוני חמש דקות זמינים במטמון מקומי נפרד עד 730 ימים. ההדמיה מתחשבת ב־92, 96 או 100 רבעי שעה ביום לפי מעברי השעון בישראל ומשתמשת בהספק הממוצע בכל מרווח מקור.

עדכנו דרך HACS, הפעילו מחדש את Home Assistant ורעננו את הדף. שמרו את הרשומה הקיימת. שעות קודמות כמו 23 ו־7 ימשיכו לפעול כ־23:00 ו־07:00. בהתקנה ידנית החליפו גם את קובץ הכרטיס.
