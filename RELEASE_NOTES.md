## Solar Yield Forecast 1.19.0

### Русский

Прогноз и отчёты открываются из одного меню. Графики оформлены в едином стиле. В верхней панели можно сменить язык и переключиться между светлой и тёмной темами. На телефоне откройте меню в верхней панели. Если высоты экрана мало, часть пунктов окажется в **Ещё**. Для отчётов энергобаланса нужны права администратора.

- **Прогноз** показывает показания и прогнозы рядом. В **Обзоре** раскройте **Экспорт · штраф и калькулятор**.
- В **Выработке** открываются **Годовые сценарии**. В **Батарее** смотрите заряд, разряд и циклы. В **Финансах** доступна **Сверка со счётом**.
- В **Оптимизации** откройте **Окупаемость** для сравнения на десять лет. Проверьте действующие значения в разделе **Тарифы и параметры**. Кнопка **Настройки** ведёт в Home Assistant.

**Оптимизация** автоматически сравнивает 14 вариантов с учётом износа. Семь стратегий проверяются с утренней продажей и без неё. Модель сама сравнивает режимы зарядки и утренней продажи, поэтому отдельные переключатели больше не нужны. **Выбрать для модели** применяет рекомендацию только к выбранному месяцу. **Сбросить выбор** возвращает исходный сценарий этого месяца. Обновление отчёта или смена года очищает все временные выборы. Показания, настройки SEM и режим инвертора сохраняются.

**Sungrow Energy Manager 4.3.0.** Подсказки показывают приближённые ручные настройки. При лимите 15 кВт и приоритете экспорта 50% модель сначала покрывает потребление дома, затем направляет до 7,5 кВт в сеть и остаток на зарядку. Процент относится к мощности экспорта, а SOC показывает заряд батареи. Для 75% требуется 11,25 кВт, между соседними значениями SEM 11,2 и 11,3 кВт при шаге 100 Вт. Доступная мощность может быть ниже. Цель SEM не ограничивает выдачу жёстко. «Ночной тариф» блокирует разряд, для зарядки от сети нужно отдельное расписание. Фиксированный утренний разряд SEM не воспроизводит расчёт по прогнозу.

**Обновление.** В HACS откройте Solar Yield Forecast, установите 1.19.0, перезапустите Home Assistant и обновите страницу. Сохраните существующую запись интеграции. При ручной установке замените всю папку интеграции и отдельно установленную копию карточки, если она есть.

### English

Forecast and reports now share a menu, chart styling and light and dark themes. Change language or theme in the top bar. On a phone, open the menu from the top bar. **More** holds sections that do not fit. Energy reports require administrator access.

- **Forecast** puts readings alongside forecasts. In **Overview**, expand **Export · penalty and calculator**.
- Open **Annual scenarios** from **Generation**. **Battery** shows charging, discharging and cycles. **Finances** includes **Bill comparison**.
- Open **Payback** from **Optimization** for the ten-year comparison. Review values under **Rates & parameters**. **Settings** opens Home Assistant.

**Optimization** ranks 14 scenarios after battery wear. It evaluates seven strategies both with and without morning export. Separate surplus charging and morning export switches have been removed. **Use in model** applies the recommendation to the selected month only. **Reset selection** restores that month’s baseline. Refreshing the report or changing the year clears all temporary choices. Meter readings, SEM settings and inverter operation stay unchanged.

**Sungrow Energy Manager 4.3.0.** Manual settings are approximate. With a 15 kW limit, 50% export priority allocates up to 7.5 kW to export before battery charging. The percentage refers to export power. Battery SOC is separate. At 75%, 11.25 kW falls between the 11.2 and 11.3 kW settings because SEM uses 100 W steps. Available power may be lower. An SEM target does not enforce a hard export cap. Night Tariff blocks discharge. Grid charging needs a separate schedule. Fixed morning discharge in SEM cannot reproduce the forecast-based plan.

**Update.** Install 1.19.0 via HACS → Solar Yield Forecast, restart Home Assistant and refresh the page. Keep your existing integration entry. For a manual installation, replace the entire integration directory and any separately installed copy of the card.

### עברית

לתחזית ולדוחות יש כעת תפריט משותף, עיצוב אחיד לגרפים ותצוגה בהירה או כהה. בסרגל העליון אפשר לשנות את השפה ואת מצב התצוגה. בטלפון פותחים את התפריט מהסרגל העליון. כשהמקום מוגבל, שאר הסעיפים מופיעים תחת **עוד**. דוחות האנרגיה זמינים למנהלי מערכת.

- במסך **תחזית** אפשר להשוות בין המדידות לתחזיות. במסך **סקירה** פתחו את **יצוא · קנס ומחשבון**.
- במסך **ייצור** פתחו את **תרחישים שנתיים**. במסך **סוללה** מוצגים טעינה, פריקה ומחזורים. במסך **כספים** נמצאת **השוואה לחשבון**.
- במסך **מיטוב** פתחו את **החזר השקעה** להשוואה לאורך עשר שנים. את הערכים הפעילים בודקים במסך **תעריפים ופרמטרים**. הכפתור **הגדרות** פותח את הגדרות האינטגרציה ב־Home Assistant.

במסך **מיטוב** המודל מדרג אוטומטית 14 תרחישים לאחר ניכוי הבלאי. שבע אסטרטגיות נבדקות עם מכירה בבוקר ובלעדיה. המתגים הנפרדים לטעינה מעודפים ולמכירה בבוקר הוסרו. **בחירה למודל** מחילה את ההמלצה על החודש הנבחר בלבד. **איפוס הבחירה** מחזיר את תרחיש הבסיס של אותו חודש. רענון הדוח או החלפת השנה מוחקים את כל הבחירות הזמניות. קריאות המונים, הגדרות SEM ופעולת הממיר נשארות ללא שינוי.

**Sungrow Energy Manager 4.3.0.** ההגדרות הידניות המוצעות הן בקירוב. במגבלת יצוא של 15 קילוואט, עדיפות של 50% מקצה עד 7.5 קילוואט ליצוא לפני טעינת הסוללה. האחוז מתייחס להספק היצוא. מצב טעינת הסוללה (SOC) הוא מדד נפרד. בעדיפות של 75% מתקבלים 11.25 קילוואט, בין 11.2 ל־11.3 קילוואט משום שההגדרה ב־SEM משתנה במדרגות של 100 ואט. ההספק הזמין עשוי להיות נמוך יותר. יעד SEM אינו אוכף תקרת יצוא קשיחה. תעריף לילה מונע פריקה. טעינה מהרשת דורשת תזמון נפרד. פריקת בוקר קבועה ב־SEM אינה משחזרת את התכנון לפי התחזית.

**עדכון.** התקינו את גרסה 1.19.0 דרך HACS, הפעילו מחדש את Home Assistant ורעננו את הדף. שמרו את רשומת האינטגרציה הקיימת. בהתקנה ידנית החליפו את תיקיית האינטגרציה במלואה וגם את עותק הכרטיס אם הותקן בנפרד.

### Снимки экранов · Screenshots · צילומי מסך

[Прогноз · Forecast · תחזית](https://github.com/EvgenyKrinets/solar-yield-forecast/blob/main/assets/forecast-v119.png) · [Мобильный экран · Mobile · נייד](https://github.com/EvgenyKrinets/solar-yield-forecast/blob/main/assets/mobile-v119.png) · [Обзор · Overview · סקירה](https://github.com/EvgenyKrinets/solar-yield-forecast/blob/main/assets/balance-v119.png) · [Оптимизация · Optimization · מיטוב](https://github.com/EvgenyKrinets/solar-yield-forecast/blob/main/assets/optimization-v119.png)

Демонстрационные данные · Sample data · נתוני הדגמה
