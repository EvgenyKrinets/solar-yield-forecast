# Solar Yield Forecast · Sungrow Energy Manager

## Русский

### Адаптивный расчёт

Откройте **Сегодня** для просмотра ближайшего солнечного дня. Нагрузка оценивается по полным часам за последние 28 дней. Требуются не менее семи пригодных дней и не менее трёх наблюдений на час. P75 показывает верхний квартиль по каждому часу. В дополнительный запас идёт только превышение над средним. При слабом прогнозе на завтра добавляется до 10% ёмкости. Расчёт учитывает точную границу скидки, дорогие утренние часы и дни без скидки.

Нижняя граница определяется резервом Sungrow и полезной ёмкостью. Днём цель зависит от расхода и доступного солнца. При избытке ориентир по умолчанию равен 90%. Из него вычитаются 80% ожидаемой энергии сверх лимита после нагрузки, ограничения мощности зарядки и потерь. До начала пика учитывается естественный расход дома. Оставшийся заряд переносится через полночь. Избыток выше ориентира до полной ёмкости показан в отдельном сценарии. Ориентир не устанавливает ограничение BMS.

В **Оптимизации** раскройте месячные сценарии и нажмите **Сравнить** в адаптивном расчёте. Лимит в этой форме действует только для сравнения. Все варианты начинают с одинакового SOC. Стоимость изменения запаса равна изменению энергии DC, умноженному на КПД разряда и более низкую цену покупки за вычетом износа с нижней границей ноль. Это приводит к общей оценке остатка до резерва и оставляет видимым фактический расчётный SOC. Итог включает стоимость энергии дома, покупку, продажу с Urban, плату за недобор, износ и расходы. Компонент Urban уже входит в продажу. Для сравнения по месяцам план пересматривается каждый день до конца выбранного месяца. Цена на ночь и утренняя продажа в отдельных строках являются вариантами расчёта.

Для передачи цели нужны согласованный предел в **Настройки → Оптимизатор**, свежая телеметрия, полный суточный профиль по счётчикам, согласованное расписание и совместимый SEM. Значение 0 сохраняет прежнее управление. Не выводите разрешённый предел из норматива IEC. Цель мощности не гарантирует физический предел. Для адаптивной цели сохраняется ночной режим SEM. Каждый расчёт сравнивает доступные варианты с базой, при близких итогах учитывает износ и порог переключения. Расчётная выгода не гарантирует выручку. При неподтверждённом точном восстановлении лимита зарядки SEM оставляет его без изменений.

**Сегодня** в Solar показывает состояние станции для администратора. В SEM блок **Управление по модели** расположен под текущими показаниями. Цель экспорта, допуск, задержка и шаг находятся вместе ниже.

- **ON** означает, что управление разрешено. В режиме **Пауза** причины видны на обеих панелях. При совместимой паре Solar и SEM проверка погоды действует менее часа, каждое предложение — не более 30 минут. Со старой версией остаётся предел в 30 минут для погоды. Источник сбоя по одному времени определить нельзя. Пока управление включено, новые утренние продажи заблокированы даже на паузе.
- При активном плане SEM подтверждает конкретную версию расчёта. Срок действия и оценка выгоды относятся к этому плану. При ручном изменении, отключении, несовместимых версиях или истечении срока сверенный план исчезает. Старый SEM может сообщать только свою цель без сверки расчёта.
- Базовая цель, действующая цель и измеренный экспорт могут различаться. Совпадение значения лимита зарядки в HA с командой не гарантирует запись в инвертор. Заряд и резерв берутся из разных сущностей. Аппаратный минимум SOC не заменяет резерв.
- Эквивалент IEC в 15 кВт указан только при совпадении всех 12 значений стандартной таблицы. Он не подтверждает договорный предел. Модельный лимит задаёт расчёт. Отдельно показывается согласованное показание включённого ограничения инвертора при стандартной привязке. Прочерк означает отсутствие подтверждённых данных.
- В **Оптимизации** месячный сценарий действует только на модель. Выгода учитывает экономию на покупке, продажу с Urban, системный платёж за недобор, расходы, износ и изменение запаса. Расчётная выплата за экспорт равна продаже за вычетом системного платежа. Сверяйте итог со счётом. В сводке объединены совпадающие результаты, все 14 вариантов сохранены в рейтинге.

## English

### Rolling forecast

Open **Today** for the next solar day. Demand uses complete meter hours from the previous 28 days, with at least seven qualifying days and three observations per hour. The buffer adds the positive difference between each hour's 75th percentile and its mean. A weak outlook for tomorrow can add up to 10% of battery capacity. The model accounts for the exact discount boundary, full-price mornings and days without discounts.

Sungrow backup reserve and usable capacity determine the floor. Solar demand follows household use and available generation. With surplus, the default guide is 90%. Subtract 80% of expected recoverable excess after load, power limits and losses, respecting the floor. Pre-peak household use frees room naturally. Energy carries through midnight. A separate scenario estimates overflow up to full capacity. The guide has no effect on BMS limits.

In **Optimization** open monthly scenarios and choose **Compare** under adaptive comparison. The limit here applies only to this simulation. Strategies share an opening SOC. Multiply the change in DC energy by discharge efficiency and the lower purchase tariff net of wear, floored at zero. This yields a common valuation down to reserve while showing the modeled closing SOC. Net includes avoided home purchases, imports, sales including Urban, shortfall fees, wear and expenses. Count Urban only once. Monthly replay replans daily up to the end of the selected month. Economic night selection and morning sales are scenarios only.

Execution requires a confirmed limit in **Settings → Optimizer**, fresh telemetry, a full meter-derived load profile, matching schedules and a compatible SEM. Zero preserves previous control. IEC schedule values cannot establish permission. A power target gives no physical guarantee. Rolling targets respect SEM night mode. Each calculation compares feasible alternatives with the baseline, considering cycling and the switch threshold for close results. Actual savings may differ. SEM leaves a prior charge limit untouched if exact restoration is unverified.

Solar's **Today** view is available to administrators. SEM places **Model Control** below the meter readings and keeps the export target, dead band, delay and step together.

- **ON** authorizes control. **Paused** includes a reason. With compatible peers the last weather check must be less than one hour old. An offer lasts at most 30 minutes. Legacy peers retain the 30-minute weather cutoff. Its timestamp alone cannot explain the source failure. New morning sales are blocked while enabled, including during pauses.
- The accepted plan, expiry and modeled benefit refer to the same calculation revision. A manual override, shutdown, incompatible peer or expired offer clears the verified plan. Legacy SEM can still report its own target without verifying the calculation.
- The base target, effective target and measured export are distinct. Matching the HA charge limit to a command cannot establish hardware acknowledgement. SOC and backup reserve use separate entities. Hardware minimum SOC is separate.
- A 15 kW IEC equivalent requires all twelve standard schedule entries to match. The connection rating requires independent evidence. The simulation cap and matching readback for an enabled, conventionally mapped inverter limit are separate. A dash means unavailable.
- **Optimization** simulates one month. Modeled benefit includes avoided imports, sales with Urban, shortfall charge, expenses, wear and stored energy changes. Estimated export payout is sales less the shortfall charge. Check the bill for settlement. Matching results are grouped with all 14 rows retained in the full ranking.

## עברית

### תחזית דינמית

במסך **היום** מוצג יום השמש הבא. החישוב מבוסס על שעות מדידה מלאות מתוך 28 הימים הקודמים. נדרשים שבעה ימים תקינים לפחות ושלוש מדידות לכל שעה. מרווח הצריכה בכל שעה הוא ההפרש החיובי בין האחוזון ה־75 לממוצע. תחזית חלשה למחר יכולה להוסיף עד 10% מהקיבולת. החישוב כולל את הדקה המדויקת של תחילת ההנחה, שעות בוקר יקרות וימים ללא הנחה.

רזרבת הגיבוי של Sungrow והקיבולת השימושית קובעות את הגבול התחתון. הצורך בטעינה תלוי בצריכת הבית ובייצור הזמין. כשיש עודף, יעד ברירת המחדל הוא 90%. מפחיתים ממנו 80% מהעודף שניתן לאגור לאחר צריכה, מגבלות הספק והפסדים, תוך שמירה על הרזרבה. הצריכה לפני השיא מפנה מקום. היתרה עוברת את חצות. תרחיש נפרד מעריך קליטת עודף עד לקיבולת מלאה. היעד אינו משנה את מגבלות מערכת ניהול הסוללה.

במסך **מיטוב** פתחו את התרחישים החודשיים ובחרו **השוואה** בחישוב הדינמי. המגבלה כאן משמשת להשוואה בלבד. לכל החלופות טעינה התחלתית זהה. שווי השינוי במלאי הוא השינוי באנרגיה בצד הזרם הישר כפול נצילות הפריקה ותעריף הקנייה הנמוך בניכוי בלאי, עם מחיר מזערי אפס. ההשוואה מבוססת על ערך אחיד עד לרזרבה ומציגה את הטעינה הצפויה בסוף התקופה. הסכום כולל חיסכון בצריכת הבית, רכישה, מכירה עם תוספת אורבנית פעם אחת, תשלום על חוסר, בלאי והוצאות. התכנון החודשי מתעדכן בכל יום עד סוף החודש. בחירת מצב לילה לפי מחיר ומכירה בבוקר הן הדמיות בלבד.

לביצוע נדרשים גבול מאושר בהגדרות המיטוב, מדידות עדכניות, פרופיל צריכה שעתי מלא מהמונים, לוח זמנים תואם וגרסת SEM מתאימה. ערך אפס משאיר את הבקרה הקיימת. מכסת היצוא אינה אישור להספק החיבור. יעד הספק אינו מבטיח מגבלה פיזית. הבקרה מכבדת את מצב הלילה של SEM. בכל חישוב נבדקת הכדאיות מול הבסיס בהתחשב בבלאי ובסף המעבר. החיסכון בפועל עשוי להשתנות. אם אין ודאות שניתן לשחזר במדויק את מגבלת הטעינה, SEM משאיר אותה ללא שינוי.

לשונית **היום** ב־Solar זמינה למנהלים. ב־SEM מופיעה **בקרה לפי מודל** מתחת למדידות. יעד היצוא, תחום הסטייה, ההשהיה והצעד מוצגים יחד.

- **ON** מאפשר בקרה. במצב **השהיה** מוצגת הסיבה. בשתי גרסאות תואמות נדרשת בדיקת מזג אוויר לפני פחות משעה. הצעה תקפה עד 30 דקות. בגרסה ישנה נשמר סף של 30 דקות גם למזג האוויר. חותמת הזמן לבדה אינה מסבירה את תקלת המקור. הפעלות חדשות למכירת בוקר חסומות גם בהשהיה כל עוד הבקרה מופעלת.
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

## Open-Meteo · RU

При часовом запросе Solar и SEM могут удерживать только уже принятый план до окончания его срока и максимум 30 секунд после границы часа. Новых команд в это время нет. Ошибка проверки или потеря телеметрии прекращает удержание. При включённом управлении по модели SEM читает точный максимум зарядки. Если лимит лежит вне сетки шага и его точное восстановление не подтверждено, SEM оставляет лимит без изменений, показывает паузу и сохраняет штатную цель в настройках.

Счётчики и локальный пересчёт каждые пять минут не сдвигают часовую проверку. В 20:00 по местному времени Solar запрашивает данные для вечернего снимка. После сбоев повторяет через 5, 10, 20, 40 и далее 60 минут с учётом более долгого Retry-After. Время успешной проверки, получения полного ответа, изменения содержимого и локального пересчёта доступны отдельно в диагностике. При наличии валидаторов HTTP проверка может вернуть 304. Иначе Solar сверяет весь ответ. Полная сверка обязательна при смене даты и после шести часов.

При сбое основного запроса до истечения трёх часов с успешной проверки доступен осторожный режим. Требуются непрерывный профиль до конца дня, свежие экспорт, SOC, резерв и лимит заряда. Действует только базовая цель SEM без новых прогнозных продаж и принудительных разрядов. По истечении срока или при пробелах прогнозное управление приостанавливается. Штатные защиты, тариф и настройки сохраняются. При перезапуске нужен новый ответ.

## Open-Meteo · EN

During an hourly request, Solar and SEM may retain an already accepted plan until its original expiry, for at most 30 seconds past the hour. No new control commands are issued during this hold. Failed checks or missing telemetry end the hold. With Model Control on, SEM reads an exact charge maximum. If the limit falls outside the step grid and exact restoration is unverified, SEM leaves the limit unchanged, shows a pause and preserves the configured base target.

Meter events and the five-minute local calculation leave hourly checks intact. Solar schedules an evening check at 20:00 local time. Failures back off for 5, 10, 20, 40, then 60 minutes or longer if Retry-After requires it. Diagnostics distinguish successful validation, full retrieval, changed content and local calculation. HTTP validators enable 304 responses. Otherwise Solar compares the full response, also required on date rollover and after six hours.

A failed primary check allows conservative operation for less than three hours since the last success. This requires coverage through today and fresh export, SOC, reserve and charge-limit readings. Only the SEM baseline applies, with no new forecast sales or forced discharges. Gaps or expiry suspend forecast control. Normal guards, tariff and settings remain in force. Restart requires a new response.

## Open-Meteo · HE

בבדיקה השעתית ניתן לשמור רק תוכנית שכבר אושרה, עד תום התוקף המקורי ולכל היותר 30 שניות מעבר לשעה. בזמן ההמתנה אין פקודות חדשות. כשל בבדיקה או אובדן נתונים מפסיקים את ההמתנה. בבקרה לפי מודל SEM קורא את ערך הטעינה המרבי המדויק. אם הערך חורג ממדרגות הכוונון ואין אישור לשחזור מדויק, SEM שומר את המגבלה ללא שינוי, מציג השהיה ושומר את יעד הבסיס בהגדרות.

עדכוני המונים והחישוב המקומי כל חמש דקות אינם דוחים את הבדיקה השעתית. הבדיקה בערב מתוזמנת לשעה 20:00 המקומית. אחרי כשל מנסים שוב אחרי 5, 10, 20, 40 ואז 60 דקות, או מאוחר יותר לפי Retry-After. האבחון מפריד בין בדיקה מוצלחת, קבלת נתונים מלאים, שינוי בתוכן וחישוב מקומי. אם השרת מאפשר אימות HTTP תיתכן תשובת 304. אחרת מתבצעת השוואה מלאה, וכן בחילוף התאריך ואחרי שש שעות.

בכשל של השירות הראשי מתאפשר מצב שמרני עד פחות משלוש שעות מהבדיקה המוצלחת האחרונה. נדרשים כיסוי עד סוף היום ונתונים עדכניים של ייצוא, טעינה, רזרבה ומגבלת טעינה. חל רק יעד הבסיס של SEM ללא מכירות חדשות לפי תחזית או פריקות כפויות. בחוסר נתונים או בתום הזמן בקרת התחזית מושהית. ההגנות, התעריף וההגדרות נשמרים. לאחר הפעלה מחדש נדרשת תשובה חדשה.
