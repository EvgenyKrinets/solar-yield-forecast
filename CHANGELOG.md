# Changelog — Solar Yield Forecast

## v1.26.0 — Current plan and verified SEM decisions

**Русский** В Solar откройте **Сегодня → Текущий план**. Карточка показывает стратегию, причину выбора, доступные интервалы зарядки, разрядки и экспорта, цель SOC и резерв. Сверьте местное время расчёта и номер версии с подтверждением SEM. Последняя рекомендация видна и при ручном управлении. Предыдущая отличающаяся версия хранится в памяти до перезагрузки интеграции. После запуска SEM ждёт повторного физического отчёта. Сохранённое ручное включение ночного тарифа само по себе не запускает сцену, пока управление передано Solar. Принятый план и показания инвертора проверяйте отдельно.

**English** In Solar, open **Today → Current plan**. Review the strategy, its rationale, available charging, discharge and export intervals, SOC target and reserve. Compare the local calculation time and revision with the SEM confirmation. Recommendations remain visible in manual mode. The previous distinct revision stays in memory until the integration reloads. After startup SEM requires another physical report. A saved manual night switch alone cannot replay a scene while Solar owns control. Check plan acceptance and inverter readings separately.

**עברית** ב־Solar פתחו את **היום ← התוכנית הנוכחית**. הכרטיס מציג את האסטרטגיה והסיבה לבחירתה, זמני טעינה, פריקה ויצוא זמינים, יעד הטעינה והעתודה. השוו את שעת החישוב המקומית ואת הגרסה לאישור של SEM. ההמלצה נשארת גלויה גם במצב ידני. הגרסה הקודמת נשמרת בזיכרון עד לטעינה מחדש של האינטגרציה. לאחר הפעלה SEM ממתין לדיווח פיזי נוסף. כשהשליטה בידי Solar, מצב ידני שמור של תעריף הלילה לבדו אינו מפעיל שוב את הסצנה. בדקו בנפרד את אישור התוכנית ואת קריאות הממיר.

## v1.25.1 — Verified night status and sensor diagnostics

**Русский** В разделе **Сегодня** дневная цель экспорта и ночное решение SEM показаны отдельно. Если показания устарели, видны датчик, возраст последнего отчёта и допустимый предел. Когда связь пропадает или срок решения истекает, подтверждение исчезает. Если хотя бы одно из показаний предельного тока зарядки или разряда BMS старше 90 секунд, SEM приостанавливает управление по модели, в том числе ночью. При редком опросе пауза может повторяться между отчётами.

**English** **Today** separates the daytime export target from the night decision accepted by SEM. For a stale reading it shows the sensor, the age of its last report and the permitted age. Confirmation disappears when the connection drops or the decision expires. If either BMS charge or discharge current limit is more than 90 seconds old, SEM pauses model control, including at night. With infrequent polling the pause can recur between reports.

**עברית** במסך **היום** מוצגים בנפרד יעד היצוא בשעות היום והחלטת הלילה שאישר SEM. כשקריאה מתיישנת, מוצגים החיישן, הזמן שחלף מהדיווח האחרון והסף המותר. האישור נעלם כשהחיבור מתנתק או כשתוקף ההחלטה פג. אם חלפו יותר מ־90 שניות מהדיווח על אחת ממגבלות זרם הטעינה או הפריקה של ה־BMS, בקרת המודל ב־SEM מושהית גם בלילה. בדגימה בתדירות נמוכה ההשהיה עשויה לחזור בין דיווחים.

[Earlier releases](https://github.com/EvgenyKrinets/solar-yield-forecast/releases)
