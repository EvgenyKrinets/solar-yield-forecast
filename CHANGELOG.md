# Changelog — Solar Yield Forecast

## v1.25.1 — Verified night status and sensor diagnostics

**Русский** В разделе **Сегодня** дневная цель экспорта и ночное решение SEM показаны отдельно. Если показания устарели, видны датчик, возраст последнего отчёта и допустимый предел. Когда связь пропадает или срок решения истекает, подтверждение исчезает. Если хотя бы одно из показаний предельного тока зарядки или разряда BMS старше 90 секунд, SEM приостанавливает управление по модели, в том числе ночью. При редком опросе пауза может повторяться между отчётами.

**English** **Today** separates the daytime export target from the night decision accepted by SEM. For a stale reading it shows the sensor, the age of its last report and the permitted age. Confirmation disappears when the connection drops or the decision expires. If either BMS charge or discharge current limit is more than 90 seconds old, SEM pauses model control, including at night. With infrequent polling the pause can recur between reports.

**עברית** במסך **היום** מוצגים בנפרד יעד היצוא בשעות היום והחלטת הלילה שאישר SEM. כשקריאה מתיישנת, מוצגים החיישן, הזמן שחלף מהדיווח האחרון והסף המותר. האישור נעלם כשהחיבור מתנתק או כשתוקף ההחלטה פג. אם חלפו יותר מ־90 שניות מהדיווח על אחת ממגבלות זרם הטעינה או הפריקה של ה־BMS, בקרת המודל ב־SEM מושהית גם בלילה. בדגימה בתדירות נמוכה ההשהיה עשויה לחזור בין דיווחים.

[Earlier releases](https://github.com/EvgenyKrinets/solar-yield-forecast/releases)
