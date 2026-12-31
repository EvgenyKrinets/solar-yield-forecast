## Русский

В Solar откройте **Сегодня → Текущий план**. Карточка показывает стратегию, причину выбора, доступные интервалы зарядки, разрядки и экспорта, цель SOC и резерв. Сверьте местное время расчёта и номер версии с подтверждением SEM. Последняя рекомендация видна и при ручном управлении. Предыдущая отличающаяся версия хранится в памяти до перезагрузки интеграции.

В SEM у переключателей экспорта, ночного тарифа и утренней разрядки появляется отметка **Управляет Solar Forecast**. ON и OFF показывают подтверждённое решение. Прочерк означает, что подтверждения сейчас нет. Для возврата к сохранённым ручным настройкам выключите управление по модели в **Solar → Оптимизация**. Защита импорта остаётся независимой.

Только для двух проверенных датчиков Modbus предельного тока зарядки и разрядки BMS допустимый возраст отчёта составляет 1 200 секунд включительно. При опросе каждые 600 секунд SEM ждёт следующий отчёт без изменения расписания. Недоступность, неверные единицы или расхождение показаний блокируют решение сразу. Для напряжения батареи и обратного чтения предела разрядки сохраняется порог 90 секунд.

После запуска SEM ждёт повторного физического отчёта. Сохранённое ручное включение ночного тарифа само по себе не запускает сцену, пока управление передано Solar. Принятый план и показания инвертора проверяйте отдельно.

Обновите обе интеграции через HACS до Solar Yield Forecast 1.26.0 и Sungrow Energy Manager 4.9.0. Перезапустите Home Assistant один раз и обновите страницу. Настройки опроса, пределы мощности, резерв, тарифы и ручные режимы сохраняются. Защита импорта работает независимо.

## English

In Solar, open **Today → Current plan**. Review the strategy, its rationale, available charging, discharge and export intervals, SOC target and reserve. Compare the local calculation time and revision with the SEM confirmation. Recommendations remain visible in manual mode. The previous distinct revision stays in memory until the integration reloads.

In SEM the export, night tariff and morning discharge switches show **Controlled by Solar Forecast**. ON and OFF indicate a verified decision. A dash means confirmation is unavailable. Turn off Model Control under **Solar → Optimization** to return to saved manual settings. Import Control stays independent.

Only the two verified Modbus BMS charge and discharge current limits can be up to 1,200 seconds old. SEM accommodates 600-second polling without changing the schedule. Unavailability, invalid units or conflicting readings block a decision immediately. Battery voltage and discharge power limit readback retain their 90-second checks.

After startup SEM requires another physical report. A saved manual night switch alone cannot replay a scene while Solar owns control. Check plan acceptance and inverter readings separately.

Update both integrations in HACS to Solar Yield Forecast 1.26.0 and Sungrow Energy Manager 4.9.0. Restart Home Assistant once and reload the page. Polling intervals, power limits, reserve, tariffs and manual settings stay unchanged. Import Control remains independent.

## עברית

ב־Solar פתחו את **היום ← התוכנית הנוכחית**. הכרטיס מציג את האסטרטגיה והסיבה לבחירתה, זמני טעינה, פריקה ויצוא זמינים, יעד הטעינה והעתודה. השוו את שעת החישוב המקומית ואת הגרסה לאישור של SEM. ההמלצה נשארת גלויה גם במצב ידני. הגרסה הקודמת נשמרת בזיכרון עד לטעינה מחדש של האינטגרציה.

ב־SEM מתגי היצוא, תעריף הלילה ופריקת הבוקר מסומנים כשהם בשליטת Solar Forecast. ‏ON ו־OFF מציינים החלטה שאומתה. מקף מציין שאין אישור כעת. כדי לחזור להגדרות הידניות השמורות, כבו את בקרת המודל דרך **Solar ← אופטימיזציה**. בקרת היבוא נשארת עצמאית.

רק לשני חיישני Modbus המאומתים של מגבלות זרם הטעינה והפריקה של ה־BMS מותר גיל דיווח של עד 1,200 שניות כולל. SEM תומך בדגימה כל 600 שניות בלי לשנות את התזמון. חוסר זמינות, יחידות שגויות או אי־התאמה חוסמים החלטה מיד. למתח הסוללה ולקריאה החוזרת של מגבלת הספק הפריקה נשמר הסף של 90 שניות.

לאחר הפעלה SEM ממתין לדיווח פיזי נוסף. כשהשליטה בידי Solar, מצב ידני שמור של תעריף הלילה לבדו אינו מפעיל שוב את הסצנה. בדקו בנפרד את אישור התוכנית ואת קריאות הממיר.

עדכנו דרך HACS את Solar Yield Forecast לגרסה 1.26.0 ואת Sungrow Energy Manager לגרסה 4.9.0. הפעילו מחדש את Home Assistant פעם אחת ורעננו את הדף. מרווחי הדגימה, מגבלות ההספק, העתודה, התעריפים וההגדרות הידניות נשמרים. בקרת היבוא נשארת עצמאית.
