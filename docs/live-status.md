# Solar Yield Forecast · Sungrow Energy Manager

## Русский

**Сегодня** в Solar показывает состояние станции для администратора. В SEM блок **Управление по модели** расположен под текущими показаниями. Цель экспорта, допуск, задержка и шаг находятся вместе ниже.

- **ON** означает, что управление разрешено. В режиме **Пауза** причины видны на обеих панелях. Например, возраст прогноза от 30 минут уже исключает его из расчёта. Источник сбоя по одному времени определить нельзя. Пока управление включено, новые утренние продажи заблокированы даже на паузе.
- При активном плане SEM подтверждает конкретную версию расчёта. Срок действия и оценка выгоды относятся к этому плану. При ручном изменении, отключении, несовместимых версиях или истечении срока сверенный план исчезает. Старый SEM может сообщать только свою цель без сверки расчёта.
- Базовая цель, действующая цель и измеренный экспорт могут различаться. Совпадение значения лимита зарядки в HA с командой не гарантирует запись в инвертор. Заряд и резерв берутся из разных сущностей. Аппаратный минимум SOC не заменяет резерв.
- Эквивалент IEC в 15 кВт указан только при совпадении всех 12 значений стандартной таблицы. Он не подтверждает договорный предел. Модельный лимит задаёт расчёт. Отдельно показывается согласованное показание включённого ограничения инвертора при стандартной привязке. Прочерк означает отсутствие подтверждённых данных.
- В **Оптимизации** месячный сценарий действует только на модель. Выгода учитывает экономию на покупке, продажу с Urban, системный платёж за недобор, расходы, износ и изменение запаса. Расчётная выплата за экспорт равна продаже за вычетом системного платежа. Сверяйте итог со счётом. В сводке объединены совпадающие результаты, все 14 вариантов сохранены в рейтинге.

## English

Solar's **Today** view is available to administrators. SEM places **Model Control** below the meter readings and keeps the export target, dead band, delay and step together.

- **ON** authorizes control. **Paused** includes a reason. A forecast aged 30 minutes or more is ineligible. Its timestamp alone cannot explain the source failure. New morning sales are blocked while enabled, including during pauses.
- The accepted plan, expiry and modeled benefit refer to the same calculation revision. A manual override, shutdown, incompatible peer or expired offer clears the verified plan. Legacy SEM can still report its own target without verifying the calculation.
- The base target, effective target and measured export are distinct. Matching the HA charge limit to a command cannot establish hardware acknowledgement. SOC and backup reserve use separate entities. Hardware minimum SOC is separate.
- A 15 kW IEC equivalent requires all twelve standard schedule entries to match. The connection rating requires independent evidence. The simulation cap and matching readback for an enabled, conventionally mapped inverter limit are separate. A dash means unavailable.
- **Optimization** simulates one month. Modeled benefit includes avoided imports, sales with Urban, shortfall charge, expenses, wear and stored energy changes. Estimated export payout is sales less the shortfall charge. Check the bill for settlement. Matching results are grouped with all 14 rows retained in the full ranking.

## עברית

לשונית **היום** ב־Solar זמינה למנהלים. ב־SEM מופיעה **בקרה לפי מודל** מתחת למדידות. יעד היצוא, תחום הסטייה, ההשהיה והצעד מוצגים יחד.

- **ON** מאפשר בקרה. במצב **השהיה** מוצגת הסיבה. תחזית שגילה 30 דקות ומעלה אינה תקפה. חותמת הזמן לבדה אינה מסבירה את תקלת המקור. הפעלות חדשות למכירת בוקר חסומות גם בהשהיה כל עוד הבקרה מופעלת.
- אישור התוכנית ב־SEM, זמן התפוגה והתועלת המשוערת מתייחסים לאותה גרסת חישוב. שינוי ידני, כיבוי, גרסאות לא תואמות או פקיעת התוקף מסתירים את התוכנית המאומתת. גרסה קודמת של SEM עשויה להציג יעד ללא אימות התוכנית.
- יעד הבסיס, היעד הפעיל והיצוא הנמדד עשויים להיות שונים. התאמה בין מגבלת הטעינה ב־HA לפקודה אינה אישור כתיבה לממיר. מצב הטעינה ורזרבת הגיבוי נקראים מישויות שונות. סף הטעינה המזערי של הממיר נפרד מהרזרבה.
- הספק מקביל של 15 קילוואט מוצג בהתאמה לכל 12 הערכים בטבלת IEC הרגילה. הספק החיבור המותר דורש אימות נפרד. מגבלת המודל מוצגת בנפרד מקריאת מגבלת הממיר הפעילה כאשר השיוך רגיל והערכים תואמים. מקף מציין נתון חסר.
- **מיטוב** מדמה חודש שלם. התועלת כוללת חיסכון ברכישה, מכירה עם תוספת Urban, חיוב מערכתי על חוסר, הוצאות, בלאי ושינוי במלאי האנרגיה. התשלום המשוער ליצוא הוא המכירות בניכוי החיוב המערכתי. יש לבדוק את התשלום בפועל בחשבון. תוצאות זהות מקובצות וכל 14 האפשרויות נשמרות בדירוג.

## Development and handoff

Use the same two review branches in a GitHub-backed workspace. The interface tests run on mock HA states without a connection to the plant. Keep credentials and installation data outside source control. Cloud access to the repositories does not grant access to Home Assistant.

With Python, Node.js, Playwright and its Chromium and WebKit binaries available, run these commands in the corresponding checkout. Set `PREVIEW_DIR` to an existing directory to save screenshots of synthetic data.

```sh
# Solar Yield Forecast
python -m pytest -q tests
node --test tests/test_card.cjs
node tests/browser.cjs
node --test tests/browser-webkit.cjs
node tests/browser-today.cjs
node tests/browser-payback.cjs
python tests/compare_sem.py ../sungrow-grid-pid

# Sungrow Energy Manager
python -m unittest discover -s tests
node tests/test_frontend_picker.cjs
node tests/test_frontend_switches.cjs
```
