## Solar Yield Forecast 1.21.0

### Русский

В **Обзоре** появился переход **Батарея сегодня**. В **Оптимизации** выберите текущий месяц. Сначала видны решение, прогноз выработки по дням и график заряда до полуночи. Минимум показывает, сколько может остаться в батарее. Специально разряжать её до этой отметки не требуется. Расход на дом, утренняя продажа и её расчётная выгода показаны отдельно. Месячные сценарии открываются по нажатию.

**Управление по модели** по умолчанию выключено. Для пробного запуска обновите [Sungrow Energy Manager](https://github.com/EvgenyKrinets/sungrow-grid-pid) до 4.4.0 и Solar Yield Forecast до 1.21.0 через HACS. Перезапустите Home Assistant и обновите страницу. Сохраните существующие записи интеграций.

1. Проверьте в SEM резерв, датчики заряда и экспорта, штатную цель и включите **Контроль экспорта** (Grid Target). Проверьте лимит экспорта и расписание скидки в Solar. Нужен один экземпляр каждой интеграции с общими датчиками, часовым поясом и расписанием.
2. Администратор может включить тумблер в **Оптимизации** или SEM. При **ON** SEM временно использует дневную цель экспорта по прогнозу. Ноль даёт приоритет заряду от солнца. Настройка ограничивает приоритет экспорта перед зарядом, а физический лимит остаётся в инверторе. Модель не запускает заряд от сети или продажу из батареи. Новые утренние продажи заблокированы до **OFF**, даже на паузе. Уже начавшийся сеанс завершает SEM.
3. При **OFF** действуют обычные настройки SEM. Ручная смена штатной цели также отключает модель. После перезапуска сохраняется выбор пользователя. Для работы нужен свежий план. При потере данных проверьте причину паузы и дождитесь подтверждения восстановления в SEM.

Прогноз использует Open-Meteo, параметры панелей, историю станции, нагрузку дома, тарифы, норматив, резерв, КПД и износ. Активный план пересчитывается в фоне с обновлением прогноза или изменением заряда. Горизонт до трёх дней. Выгода в ₪ оценивается относительно вашей цели SEM на выбранный день. Суммы за пересекающиеся периоды не складываются. Подтвердить экономию можно только по фактическим данным.

### English

Open **Battery today** on **Overview** or select the current month in **Optimization**. See the decision, daily solar outlook and charge curve to midnight. The forecast low is an estimate. There is no need to discharge to that point. Expand the breakdown to separate household demand, morning export and the modeled benefit of that sale. Monthly scenarios remain advisory.

**Model control** defaults to **OFF**. Update [Sungrow Energy Manager](https://github.com/EvgenyKrinets/sungrow-grid-pid) to 4.4.0 and Solar Yield Forecast to 1.21.0 in HACS. Restart Home Assistant and refresh the page. Keep both entries.

1. Verify reserve, SOC, export readings and the normal SEM target. Enable **Grid Target**. Check the Solar export cap and discount hours. Pair one entry of each integration with matching sensors, time zone and schedule.
2. An administrator can switch **ON** in **Optimization** or SEM. SEM temporarily adjusts the daytime export target. Zero prioritizes solar charging. The inverter retains its physical limit. The model cannot initiate grid charging or battery sales. New morning sales are blocked until **OFF**, even while paused. SEM finishes any existing session.
3. **OFF** returns control to your normal SEM settings. Editing the normal export target also turns the model off. Your choice survives a restart. A fresh plan is required. Check the pause reason and verify recovery in SEM after data loss.

Inputs include Open-Meteo, panel geometry, station history, household load, tariffs, export quota, reserve, efficiency and wear. Forecast and charge changes trigger background updates. Estimated gains in ₪ compare the selected day with your SEM target over a horizon of up to three days. Do not add overlapping estimates. Only measurements can confirm savings.

### עברית

במסך **סקירה** לחצו על **הסוללה היום** או בחרו בחודש הנוכחי במסך **מיטוב**. תחילה מוצגים ההחלטה, תחזית הייצור לפי יום וגרף הטעינה עד חצות. המינימום הוא תחזית ואין צורך לפרוק את הסוללה עד אליו. בפירוט מוצגות בנפרד צריכת הבית, מכירת הבוקר והתועלת הצפויה ממנה. התרחישים החודשיים מיועדים להשוואה בלבד.

**בקרה לפי המודל** כבויה כברירת מחדל. עדכנו דרך HACS את [Sungrow Energy Manager](https://github.com/EvgenyKrinets/sungrow-grid-pid) לגרסה 4.4.0 ואת Solar Yield Forecast לגרסה 1.21.0. הפעילו מחדש את Home Assistant ורעננו את הדף. שמרו את רשומות האינטגרציות הקיימות.

1. בדקו ב־SEM את הרזרבה, חיישני הטעינה והיצוא ואת היעד הרגיל. הפעילו **Grid Target**. בדקו את מגבלת היצוא ושעות ההנחה ב־Solar. דרושה התקנה אחת מכל אינטגרציה עם אותם חיישנים, אזור זמן ולוח הנחה.
2. מנהל יכול להפעיל **ON** במסך **מיטוב** או ב־SEM. המערכת מתאימה זמנית את יעד היצוא בשעות היום. אפס נותן עדיפות לטעינה מהשמש. מגבלת הממיר נשמרת. המודל אינו מפעיל טעינה מהרשת או מכירה מהסוללה. מכירות בוקר חדשות חסומות עד **OFF**, גם בהשהיה. SEM מסיים פעולה שכבר החלה.
3. **OFF** מחזיר את הגדרות SEM הרגילות. גם שינוי ידני של יעד היצוא מכבה את המודל. הבחירה נשמרת לאחר הפעלה מחדש. נדרשת תוכנית עדכנית. אם חסרים נתונים בדקו את סיבת ההשהיה ואת אישור השחזור ב־SEM.

התחזית מתחשבת בנתוני Open-Meteo, בכיווני הפאנלים, בהיסטוריה, בצריכת הבית, בתעריפים, במכסה, ברזרבה, בנצילות ובבלאי. התוכנית מתעדכנת ברקע עם שינוי בתחזית או בטעינה. התועלת בשקלים מחושבת ביחס ליעד SEM הרגיל ביום שנבחר, לתקופה של עד שלושה ימים. אין לחבר אומדנים חופפים. החיסכון בפועל דורש אימות במדידות.
