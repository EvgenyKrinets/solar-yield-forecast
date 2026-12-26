## 1.15.1 · Возврат к прогнозу / Back to forecast / חזרה לתחזית

### Русский

В WebKit при возврате из **Энергобаланса** к прогнозу могла возникать ошибка `ResizeObserver`. Теперь скрытая карточка пропускает перерисовку при нулевой ширине. Когда карточка снова видна, график подстраивается под доступное место.

Добавлены 12 тестов Playwright WebKit с эмуляцией iPhone 14. Они проверяют графики, жесты, меню, таблицы и переключение языков, включая отображение справа налево на иврите. На физическом iPhone эта версия пока не проверялась.

Обновите интеграцию до **1.15.1** через HACS, перезапустите Home Assistant и обновите страницу. Если карточка установлена вручную, замените `solar-comparison-card.js`. Настройки, история и расчёты сохраняются.

### English

Returning from **Energy balance** to the forecast could trigger a `ResizeObserver` error in WebKit. The card now skips redraws while hidden at zero width and fits the chart to the available space when it becomes visible again.

Twelve new Playwright WebKit tests use iPhone 14 emulation to cover charts, gestures, menus, tables and language switching, including right-to-left Hebrew. This release has yet to be tested on a physical iPhone.

Update to **1.15.1** in HACS, restart Home Assistant and refresh the page. If you installed the card manually, replace `solar-comparison-card.js`. Settings, history and calculations are unchanged.

### עברית

בחזרה ממסך **מאזן אנרגיה** לתחזית עלולה הייתה להופיע שגיאת `ResizeObserver` בדפדפנים המבוססים על WebKit. כעת הכרטיס מדלג על ציור הגרף כשהכרטיס מוסתר ורוחבו אפס. כשהכרטיס מוצג שוב, הגרף מותאם לרוחב הזמין.

נוספו 12 בדיקות אוטומטיות של Playwright ב־WebKit עם הדמיה של iPhone 14. הן בודקות גרפים, מחוות מגע, תפריטים, טבלאות ומעבר בין שפות, כולל תצוגה מימין לשמאל בעברית. הגרסה טרם נבדקה במכשיר iPhone פיזי.

עדכנו לגרסה **1.15.1** דרך HACS, הפעילו מחדש את Home Assistant ורעננו את הדף. אם התקנתם את הכרטיס ידנית, החליפו את הקובץ `solar-comparison-card.js`. ההגדרות, ההיסטוריה והחישובים נשארים ללא שינוי.
