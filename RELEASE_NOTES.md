## Solar Yield Forecast 1.17.0

### Русский

**Проверка тарифов Израиля** находится в настройках интеграции. Включите ежедневную проверку, выберите язык уведомлений и укажите скидки поставщика. Например, введите 0 и 20 для скидки 20% только ночью или 7 и 7 для круглосуточной скидки 7%. Изменение условий договора с поставщиком нужно внести вручную.

При первой проверке Solar запоминает действующие ставки. Если уже опубликованы новые цены на будущую дату, Solar сравнит их с записью именно на эту дату. При изменении бытового тарифа, системного сбора или НДС появится одно уведомление Home Assistant. В разделе **Проверить изменения тарифов** можно принять предложение, отложить решение или пропустить публикацию. Перед применением Solar повторно проверяет источники. Сохраняются только показанные цены. Расписание, экспорт, Urban и управление батареей остаются прежними.

### English

Enable **Monitor Israeli tariffs** in the integration options. Choose a notification language and enter the supplier's standard and off-peak discounts in percent. Use 0 and 20 for a 20% off-peak discount, or 7 and 7 for a flat 7%. Update these yourself if your contract changes.

The first daily check records the current residential electricity price, system fee and VAT as a baseline. Already published future changes are checked against that month's prices. One Home Assistant notification links to **Review rate changes**. Apply, ignore or leave the decision for later. Approval rechecks the sources and saves only the displayed prices. Export, Urban, discount times and battery operation stay untouched.

### עברית

בהגדרות האינטגרציה אפשר להפעיל **מעקב אחר תעריפי חשמל בישראל**, לבחור שפה ולהזין את אחוזי ההנחה של הספק. להנחת לילה של 20% הזינו 0 ו־20. להנחה קבועה של 7% הזינו 7 בשני השדות. אם תנאי ההסכם משתנים יש לעדכן אותם ידנית.

הבדיקה הראשונה שומרת את התעריף הביתי, התעריף המערכתי והמע״מ הנוכחיים כנקודת מוצא. תעריפים עתידיים שכבר פורסמו נבדקים מול המחירים לחודש המתאים. אם התעריפים משתנים תופיע התראה אחת ב־Home Assistant. במסך **בדיקת שינויים בתעריפים** אפשר לאשר, לדלג או להחליט בהמשך. לפני האישור המחירים נבדקים שוב. שעות ההנחה, התעריף להזרמה, הפרמיה האורבנית והפעלת הסוללה נשארים ללא שינוי.

### Sources and limitations

[Electricity Authority, tables 5.3-1 and 8.1-1](https://www.gov.il/he/pages/idkun_medadim) · [Israel Tax Authority, VAT history](https://www.gov.il/he/pages/vat-history)

Monitoring is optional and off by default. It uses official publication dates in the site's time zone. No meter readings or coordinates are sent. Unchanged checks are silent. On a network failure or unexpected table format, the last valid result is kept and a retry follows after six hours. Check the last successful scan in options. A rate effective mid-month requires manual review because the price calendar has monthly precision. Existing historical discrepancies are outside the automatic review.
