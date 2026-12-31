## Русский

В разделе **Сегодня** появились прогноз потребления до скидки, дополнительный запас, заряд на закат и перенос на следующий день. В разделе **Оптимизация** можно сравнить месяц с общей оценкой остатка. Интервал расчёта составляет 15 минут, горизонт охватывает до трёх местных дат.

Обновите через HACS обе интеграции до Solar Yield Forecast 1.24.0 и Sungrow Energy Manager 4.7.0 и перезапустите Home Assistant. По умолчанию разрешённый экспорт в оптимизаторе равен нулю. Новая стратегия доступна для просмотра, прежний режим управления сохраняется. Положительное значение разрешает адаптивную цель только при включённом управлении по модели и успешных проверках. Сравнение на экране не включает управление, продажу утром или заряд от сети.

## English

**Today** shows demand until the discount starts, an allowance for heavier use, sunset SOC and the charge carried into tomorrow. **Optimization** compares monthly results with a common value for remaining energy. The forecast uses 15-minute steps across up to three local dates.

Update both integrations through HACS to Solar Yield Forecast 1.24.0 and Sungrow Energy Manager 4.7.0 and restart Home Assistant. Permitted export in Optimizer defaults to zero, keeping the new strategy in preview and preserving existing control. A positive value allows rolling targets only with Model Control enabled and all checks passed. Comparing scenarios never enables control, morning sales or grid charging.

## עברית

במסך **היום** מוצגים הצריכה עד תחילת ההנחה, מרווח לצריכה גבוהה, הטעינה בשקיעה והיתרה ליום הבא. אפשר להשוות תוצאות חודשיות במסך **מיטוב** לפי שווי אחיד ליתרה. החישוב נעשה במקטעים של 15 דקות לעד שלושה תאריכים מקומיים.

עדכנו דרך HACS את שתי האינטגרציות לגרסאות Solar Yield Forecast 1.24.0 ו־Sungrow Energy Manager 4.7.0 והפעילו מחדש את Home Assistant. ברירת המחדל ליצוא המותר במיטוב היא אפס. המצב החדש זמין לצפייה והבקרה הקיימת נשמרת. ערך חיובי מאפשר יעדים דינמיים רק כאשר הבקרה לפי מודל מופעלת וכל הבדיקות עברו בהצלחה. השוואת תרחישים אינה מפעילה בקרה, מכירה בבוקר או טעינה מהרשת.
