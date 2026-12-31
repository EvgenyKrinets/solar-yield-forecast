## Русский

В **Solar → Оптимизация** один переключатель управляет моделью для связанной станции. На вкладке **Сегодня** видны владелец и подтверждённые решения. Для активного ночного решения показаны цена покупки, упущенная продажа с учётом КПД и износ на кВт·ч. Счётчик импорта и его защита остаются под ручным управлением.

Обновите через HACS обе интеграции до Solar Yield Forecast 1.25.0 и Sungrow Energy Manager 4.8.0 и перезапустите Home Assistant. **ON** разрешает автоматические действия при проверенном плане. **OFF** возвращает сохранённые ручные режимы. Настройки тарифа, допустимого экспорта, мощности разряда и резерва сохраняются. При нулевом разрешённом экспорте или неподтверждённом точном восстановлении лимита зарядки новые команды модели заблокированы.

## English

Use the single administrator switch in **Solar → Optimization**. **Today** shows who controls the station and which decisions are confirmed. For a verified night decision it compares grid cost with foregone export adjusted for efficiency plus wear per kWh. Import Control remains independent.

Update both integrations through HACS to Solar Yield Forecast 1.25.0 and Sungrow Energy Manager 4.8.0 and restart Home Assistant. **ON** authorizes verified automatic decisions. **OFF** restores manual preferences. The tariff, approved export limit, discharge power and backup reserve are preserved. Zero permitted export or an unverified exact charge-limit restore blocks new model commands.

## עברית

במסך **Solar ← מיטוב** יש מתג מנהל אחד לבקרת המודל. במסך **היום** מוצגים הגורם השולט והחלטות שאושרו. עבור החלטה לילית מאומתת מוצגות עלות הקנייה, הכנסה מיצוא שנמנעה בחישוב הנצילות ועלות הבלאי לקוט״ש. בקרת היבוא נשארת ידנית ועצמאית.

עדכנו דרך HACS לגרסאות Solar Yield Forecast 1.25.0 ו־Sungrow Energy Manager 4.8.0 והפעילו מחדש את Home Assistant. מצב **ON** מתיר החלטות אוטומטיות מאומתות. **OFF** מחזיר את המצבים הידניים השמורים. התעריף, מגבלת היצוא, הספק הפריקה והעתודה נשמרים. מגבלת יצוא מאושרת אפס או שחזור לא מאומת של מגבלת הטעינה חוסמים פקודות חדשות מהמודל.
