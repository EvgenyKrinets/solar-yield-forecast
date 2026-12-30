## Solar Yield Forecast 1.20.0

### Русский

В **Оптимизации** выберите текущий месяц. Над месячным рейтингом появится **План на ближайшие дни**. Модель выбирает режим на каждый день с учётом следующих дней. Она использует 15-минутный прогноз от текущего времени до конца третьего календарного дня. При пропусках план сокращается. Без прогноза на сегодня оперативной рекомендации нет.

- В Home Assistant откройте **Solar Yield Forecast → Настроить → Оптимизатор**. Если установлен один Sungrow Energy Manager (SEM), интеграция читает из него резерв и текущий заряд (SOC). Каждый источник можно выбрать вручную. Без SEM интеграция ищет единственный параметр **Battery Reserved SoC for Backup**. Ручной резерв 20% по умолчанию применяется только при отсутствии источников.
- При недоступном или неоднозначном источнике резерва модель блокирует разряд и скрывает оперативную рекомендацию и подсказки SEM. Проверьте привязку резерва в «Оптимизаторе».
- Без показаний SOC план начинается с нижней границы. Если полезная ёмкость требует большего резерва, действует более высокий минимум. При заряде ниже него модель направляет солнечные излишки на восстановление резерва и исключает разряд до его восстановления.
- Модель использует почасовую нагрузку дома по счётчикам, при пропусках — средние за последние 28 завершённых дней, затем заданную нагрузку. Заряд переходит между месяцами. Выгода учитывает износ и изменение запаса энергии.
- При известном резерве модель ранжирует 14 вариантов. Если выигрыш не превышает месячный порог (по умолчанию 5 ₪), модель рекомендует сохранить выбранный режим. Лидера можно проверить и при небольшом выигрыше. Для суточной рекомендации порог делится на число дней в месяце.

План носит рекомендательный характер. Интеграция не меняет работу инвертора, настройки SEM и показания счётчиков. Резерв модели не гарантирует запас энергии при отключении сети.

**Обновление.** Установите 1.20.0 через HACS, перезапустите Home Assistant и обновите страницу. Сохраните существующую запись интеграции. При ручной установке замените папку интеграции целиком и отдельно установленную копию карточки, если она есть.

### English

Open **Optimization** for the current month. The **Daily forecast plan** above the monthly ranking picks a strategy for each day, accounting for the days ahead. It uses the 15-minute forecast from now through the end of the third calendar day. A gap shortens the plan. Without today’s forecast there is no short-term recommendation.

- Open **Solar Yield Forecast → Configure → Optimizer** in Home Assistant. A single Sungrow Energy Manager (SEM) supplies the reserve and current state of charge (SOC). You can override either source. Without SEM, the integration looks for a single **Battery Reserved SoC for Backup** setting. The manual reserve defaults to 20% and applies only when no source is configured or detected.
- When the reserve source is unavailable or ambiguous, the model blocks discharge and hides the daily recommendation and SEM suggestions. Check the reserve selection in **Optimizer**.
- Without a valid SOC reading, the plan starts at the reserve. A stricter usable capacity limit takes precedence. Below that minimum the model prioritizes surplus solar charging and blocks discharge until the reserve recovers.
- The model derives hourly household demand from meters. Gaps use hourly averages from up to 28 completed days, then the configured load. Battery energy carries across months. Modeled benefit includes wear and the change in stored energy.
- With a known reserve the model ranks 14 scenarios. If the gain is at or below the monthly threshold (₪5 by default), the model suggests keeping the selected mode. You can still simulate the leader. The daily threshold is the monthly amount divided by the number of days in that month.

The plan is advisory. It leaves the inverter, SEM settings and meter readings unchanged. The modeled reserve cannot guarantee backup power during an outage.

**Update.** Install 1.20.0 in HACS, restart Home Assistant and refresh the page. Keep the existing integration entry. For manual installations, replace the entire integration folder and any separately installed copy of the card.

### עברית

במסך **מיטוב** בחרו את החודש הנוכחי. מעל הדירוג החודשי מוצגת **תוכנית לימים הקרובים**. המודל בוחר אסטרטגיה לכל יום תוך התחשבות בימים הבאים. התכנון מבוסס על תחזית במרווחים של רבע שעה, מעכשיו ועד סוף היום הקלנדרי השלישי. פער בתחזית מקצר את התוכנית. ללא תחזית להיום אין המלצה לטווח הקצר.

- בהגדרות האינטגרציה Solar Yield Forecast ב־Home Assistant פתחו את **מיטוב**. אם קיימת התקנה יחידה של Sungrow Energy Manager (SEM), המערכת קוראת ממנה את הרזרבה ואת מצב הטעינה הנוכחי (SOC). אפשר לבחור כל מקור בנפרד. ללא SEM מתבצע חיפוש של הגדרה יחידה בשם **Battery Reserved SoC for Backup**. הרזרבה הידנית, שברירת המחדל שלה היא 20%, חלה רק בהיעדר מקור מוגדר או מזוהה.
- אם מקור הרזרבה אינו זמין או שיש כמה מקורות אפשריים, המודל מונע פריקה ומסתיר את ההמלצה היומית ואת ההצעות להגדרת SEM. בדקו את בחירת מקור הרזרבה במסך **מיטוב**.
- כשאין קריאת טעינה תקינה, התכנון מתחיל בגבול התחתון. אם הקיבולת השימושית מחייבת רזרבה גבוהה יותר, הסף הגבוה קובע. כשהטעינה נמוכה ממנו המודל נותן עדיפות לטעינה מעודפי ייצור סולארי ומונע פריקה עד להשלמת הרזרבה.
- המודל מחשב את צריכת הבית לפי קריאות שעתיות של המונים. להשלמת פערים הוא משתמש בממוצעים של עד 28 ימים מלאים ואחר כך בנתוני הצריכה שהוגדרו. יתרת האנרגיה עוברת מחודש לחודש. חישוב התועלת כולל בלאי ושינויים באנרגיה האגורה.
- כשהרזרבה ידועה המודל מדרג 14 תרחישים. כשהתוספת לתועלת אינה עולה על הסף החודשי (5 ₪ כברירת מחדל), המודל ממליץ להישאר במצב שנבחר. עדיין אפשר לבדוק את התרחיש המוביל. הסף היומי הוא הסכום החודשי חלקי מספר הימים באותו חודש.

התוכנית היא המלצה בלבד. פעולת הממיר, הגדרות SEM וקריאות המונים נשארות ללא שינוי. הרזרבה במודל אינה מבטיחה גיבוי בהפסקת חשמל.

**עדכון.** התקינו את גרסה 1.20.0 דרך HACS, הפעילו מחדש את Home Assistant ורעננו את הדף. שמרו את רשומת האינטגרציה הקיימת. בהתקנה ידנית החליפו את כל תיקיית האינטגרציה וגם את עותק הכרטיס אם הותקן בנפרד.
