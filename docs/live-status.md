# Solar Yield Forecast · Sungrow Energy Manager

## Русский

### Текущий план

В Solar откройте **Сегодня → Текущий план**. Карточка показывает стратегию, причину выбора, доступные интервалы зарядки, разрядки и экспорта, цель SOC и резерв. Сверьте местное время расчёта и номер версии с подтверждением SEM. Последняя рекомендация видна и при ручном управлении. Предыдущая отличающаяся версия хранится в памяти до перезагрузки интеграции.

В SEM у переключателей экспорта, ночного тарифа и утренней разрядки появляется отметка **Управляет Solar Forecast**. ON и OFF показывают подтверждённое решение. Прочерк означает, что подтверждения сейчас нет. Для возврата к сохранённым ручным настройкам выключите управление по модели в **Solar → Оптимизация**. Защита импорта остаётся независимой.

После запуска SEM ждёт повторного физического отчёта. Сохранённое ручное включение ночного тарифа само по себе не запускает сцену, пока управление передано Solar. Принятый план и показания инвертора проверяйте отдельно.

### Как проверить причину паузы

Откройте **Сегодня** в Solar или **Управление по модели** в SEM. «Дневной экспорт ждёт солнца» относится к дневной цели. Ночное решение может сохранять заряд, разрешать обычное потребление или ожидать начала скидки. Расписание поставщика определяет часы скидки. При потере связи или по окончании срока панель снимает подтверждение.

- **После запуска.** SEM ждёт второй отчёт физического датчика как минимум через секунду после первого. После недоступности датчика подтверждение требуется заново. Восстановленного состояния недостаточно.
- **Значение не менялось.** Для известных пар SEM сверяет в реестре HA источник и уникальный идентификатор обеих сущностей, проверяет единицы и совпадение показаний. Для резерва это `number.battery_reserved_soc_for_backup` и `sensor.battery_reserved_soc_for_backup`. Свежесть определяет `last_reported` физического датчика. При расхождении значений, ошибке единиц или недоступности источника модель ждёт достоверных данных.
- **Ждём опрос BMS.** Сверьте время отчёта обоих датчиков тока ниже. Порог 1 200 секунд действует и ночью. Возраст на экране относится к последней диагностической выборке. Очередной отчёт разрешает повторную проверку остальных условий.

- `sensor.bms_max_charging_current`
- `sensor.bms_max_discharging_current`

В темноте без дневного предложения SEM может отдельно принять ночное решение, если прогноз и показания подтверждены. До начала скидки панель показывает «Вне часов скидки». Само ожидание солнца не разрешает экспорт или утреннюю продажу.

**ON** разрешает действия по проверенному плану. **OFF** возвращает ручные режимы. Нулевой разрешённый экспорт или отсутствие подтверждения точного восстановления лимита зарядки блокируют управление экспортом и утреннюю продажу по модели. Отдельное ночное решение не меняет лимит зарядки.

Только для двух проверенных датчиков Modbus предельного тока зарядки и разрядки BMS допустимый возраст отчёта составляет 1 200 секунд включительно. При опросе каждые 600 секунд SEM ждёт следующий отчёт без изменения расписания. Недоступность, неверные единицы или расхождение показаний блокируют решение сразу. Для напряжения батареи и обратного чтения предела разрядки сохраняется порог 90 секунд.

**Режимы и защита** При ON модель выбирает включение контроля экспорта и его временную цель. Штатная цель остаётся сохранённой. Для работы укажите проверенный предел в настройках оптимизатора и сверьте датчики, режимы сцен и расписание в SEM. Результат месячного сравнения сам по себе команд не даёт.

Ночное и утреннее решения действуют до 20 минут с момента расчёта независимо от дневной цели. Часы скидки определяются календарём поставщика. После полуночи применяется цена новых суток, дата начала окна сохраняется. Экономика сравнивает покупку с упущенной продажей, потерями и износом. Только ожидаемая обрезка снижает упущенную продажу. Фиксированные платежи из неё не вычитаются.

Модель может начать разряд один раз в заданную минуту до рассвета. Нужны положительный эффект, свежие показания SOC, температуры и пределов BMS, подтверждение солнечного происхождения энергии, совпадение мощности, аппаратная граница SOC не ниже цели и проверенная возможность возврата. SEM проверяет режим и останавливает разряд при истечении окна, потере подтверждения или перезапуске. Включение модели не программирует аппаратный таймер. Проверьте соответствие выбранных сцен устройству. При отсутствии подтверждения действуют защитные ограничения.

### Адаптивный расчёт

Откройте **Сегодня** для просмотра ближайшего солнечного дня. Нагрузка оценивается по полным часам за последние 28 дней. Требуются не менее семи пригодных дней и не менее трёх наблюдений на час. P75 показывает верхний квартиль по каждому часу. В дополнительный запас идёт только превышение над средним. При слабом прогнозе на завтра добавляется до 10% ёмкости. Расчёт учитывает точную границу скидки, дорогие утренние часы и дни без скидки.

Нижняя граница определяется резервом Sungrow и полезной ёмкостью. Днём цель зависит от расхода и доступного солнца. При избытке ориентир по умолчанию равен 90%. Из него вычитаются 80% ожидаемой энергии сверх лимита после нагрузки, ограничения мощности зарядки и потерь. До начала пика учитывается естественный расход дома. Оставшийся заряд переносится через полночь. Избыток выше ориентира до полной ёмкости показан в отдельном сценарии. Ориентир не устанавливает ограничение BMS.

В **Оптимизации** раскройте месячные сценарии и нажмите **Сравнить** в адаптивном расчёте. Лимит в этой форме действует только для сравнения. Все варианты начинают с одинакового SOC. Стоимость изменения запаса равна изменению энергии DC, умноженному на КПД разряда и более низкую цену покупки за вычетом износа с нижней границей ноль. Это приводит к общей оценке остатка до резерва и оставляет видимым фактический расчётный SOC. Итог включает стоимость энергии дома, покупку, продажу с Urban, плату за недобор, износ и расходы. Компонент Urban уже входит в продажу. Для сравнения по месяцам план пересматривается каждый день до конца выбранного месяца. Цена на ночь и утренняя продажа в отдельных строках являются вариантами расчёта.

Обновите обе интеграции через HACS до Solar Yield Forecast 1.26.0 и Sungrow Energy Manager 4.9.0. Перезапустите Home Assistant один раз и обновите страницу. Настройки опроса, пределы мощности, резерв, тарифы и ручные режимы сохраняются. Защита импорта работает независимо.

**Сегодня** в Solar показывает состояние станции для администратора. В SEM блок **Управление по модели** расположен под текущими показаниями. Цель экспорта, допуск, задержка и шаг находятся вместе ниже.

- При ON статус дневной цели и подтверждение ночного режима видны отдельно.
- При активном плане SEM подтверждает конкретную версию расчёта. Срок действия и оценка выгоды относятся к этому плану. При ручном изменении, отключении, несовместимых версиях или истечении срока сверенный план исчезает. Старый SEM может сообщать только свою цель без сверки расчёта.
- Базовая цель, действующая цель и измеренный экспорт могут различаться. Совпадение значения лимита зарядки в HA с командой не гарантирует запись в инвертор. Заряд и резерв берутся из разных сущностей. Аппаратный минимум SOC не заменяет резерв.
- Эквивалент IEC в 15 кВт указан только при совпадении всех 12 значений стандартной таблицы. Он не подтверждает договорный предел. Модельный лимит задаёт расчёт. Отдельно показывается согласованное показание включённого ограничения инвертора при стандартной привязке. Прочерк означает отсутствие подтверждённых данных.
- В **Оптимизации** месячный сценарий действует только на модель. Выгода учитывает экономию на покупке, продажу с Urban, системный платёж за недобор, расходы, износ и изменение запаса. Расчётная выплата за экспорт равна продаже за вычетом системного платежа. Сверяйте итог со счётом. В сводке объединены совпадающие результаты, все 14 вариантов сохранены в рейтинге.

## English

### Current plan

In Solar, open **Today → Current plan**. Review the strategy, its rationale, available charging, discharge and export intervals, SOC target and reserve. Compare the local calculation time and revision with the SEM confirmation. Recommendations remain visible in manual mode. The previous distinct revision stays in memory until the integration reloads.

In SEM the export, night tariff and morning discharge switches show **Controlled by Solar Forecast**. ON and OFF indicate a verified decision. A dash means confirmation is unavailable. Turn off Model Control under **Solar → Optimization** to return to saved manual settings. Import Control stays independent.

After startup SEM requires another physical report. A saved manual night switch alone cannot replay a scene while Solar owns control. Check plan acceptance and inverter readings separately.

### How to check a pause

Open **Today** in Solar or **Model Control** in SEM. “Daytime export awaits sunlight” describes the daytime target. A night decision can preserve charge, allow normal use or wait for the discount window. The supplier schedule determines discount hours. A lost connection or an expired decision clears confirmation.

- **Startup.** SEM waits for a second physical sensor report at least one second after the first. It repeats this check after the sensor becomes unavailable. A restored state alone is insufficient.
- **Unchanged value.** For known pairs SEM verifies both registry platforms and unique IDs, checks units and compares readings. For backup reserve the pair is `number.battery_reserved_soc_for_backup` and `sensor.battery_reserved_soc_for_backup`. The physical sensor’s `last_reported` determines freshness. A mismatch, invalid unit or missing source prevents confirmation.
- **Waiting for a BMS reading.** Check the report times for both current limits below. The 1,200-second threshold also applies overnight. The displayed age is the last diagnostic sample. A new report allows SEM to recheck all conditions.

- `sensor.bms_max_charging_current`
- `sensor.bms_max_discharging_current`

In darkness with no daytime offer, SEM can accept a separate night decision when forecast and readings are verified. Before the discount starts, the panel says “Outside discount hours”. Waiting for sunlight alone never authorizes export or a morning sale.

**ON** permits verified automatic decisions. **OFF** restores manual preferences. Zero permitted export or an unverified exact charge-limit restore blocks model export control and morning sales. A separate night decision leaves the charge limit unchanged.

Only the two verified Modbus BMS charge and discharge current limits can be up to 1,200 seconds old. SEM accommodates 600-second polling without changing the schedule. Unavailability, invalid units or conflicting readings block a decision immediately. Battery voltage and discharge power limit readback retain their 90-second checks.

**Operation and safeguards** With ON, Solar selects whether export control runs and its temporary target. The saved target remains intact. Check the permitted limit in optimizer settings, meter bindings, scene actions and supplier schedule in SEM. The monthly comparison never issues commands.

Night and morning decisions last up to 20 minutes from calculation, independently of the daytime offer. The supplier calendar determines eligibility. Midnight changes the civil price and retains the start date of the discount window. Grid cost is compared with foregone export, losses and wear. Only expected clipping reduces foregone export. Fixed fees are excluded from this marginal calculation.

A positive planned discharge may start once in the configured minute before sunrise. It requires fresh SOC, temperature and BMS limits, evidence of PV-only energy, matching power, an existing hardware SOC floor at or above the stop target and a verified return path. SEM monitors the mode and requests a stop on expiry, lost confirmation or restart. The model does not program a hardware timer. Verify the configured scenes and device protections before enabling control.

### Rolling forecast

Open **Today** for the next solar day. Demand uses complete meter hours from the previous 28 days, with at least seven qualifying days and three observations per hour. The buffer adds the positive difference between each hour's 75th percentile and its mean. A weak outlook for tomorrow can add up to 10% of battery capacity. The model accounts for the exact discount boundary, full-price mornings and days without discounts.

Sungrow backup reserve and usable capacity determine the floor. Solar demand follows household use and available generation. With surplus, the default guide is 90%. Subtract 80% of expected recoverable excess after load, power limits and losses, respecting the floor. Pre-peak household use frees room naturally. Energy carries through midnight. A separate scenario estimates overflow up to full capacity. The guide has no effect on BMS limits.

In **Optimization** open monthly scenarios and choose **Compare** under adaptive comparison. The limit here applies only to this simulation. Strategies share an opening SOC. Multiply the change in DC energy by discharge efficiency and the lower purchase tariff net of wear, floored at zero. This yields a common valuation down to reserve while showing the modeled closing SOC. Net includes avoided home purchases, imports, sales including Urban, shortfall fees, wear and expenses. Count Urban only once. Monthly replay replans daily up to the end of the selected month. Economic night selection and morning sales are scenarios only.

Update both integrations in HACS to Solar Yield Forecast 1.26.0 and Sungrow Energy Manager 4.9.0. Restart Home Assistant once and reload the page. Polling intervals, power limits, reserve, tariffs and manual settings stay unchanged. Import Control remains independent.

Solar's **Today** view is available to administrators. SEM places **Model Control** below the meter readings and keeps the export target, dead band, delay and step together.

- With ON, daytime status and the confirmed night decision are separate.
- The accepted plan, expiry and modeled benefit refer to the same calculation revision. A manual override, shutdown, incompatible peer or expired offer clears the verified plan. Legacy SEM can still report its own target without verifying the calculation.
- The base target, effective target and measured export are distinct. Matching the HA charge limit to a command cannot establish hardware acknowledgement. SOC and backup reserve use separate entities. Hardware minimum SOC is separate.
- A 15 kW IEC equivalent requires all twelve standard schedule entries to match. The connection rating requires independent evidence. The simulation cap and matching readback for an enabled, conventionally mapped inverter limit are separate. A dash means unavailable.
- **Optimization** simulates one month. Modeled benefit includes avoided imports, sales with Urban, shortfall charge, expenses, wear and stored energy changes. Estimated export payout is sales less the shortfall charge. Check the bill for settlement. Matching results are grouped with all 14 rows retained in the full ranking.

## עברית

### התוכנית הנוכחית

ב־Solar פתחו את **היום ← התוכנית הנוכחית**. הכרטיס מציג את האסטרטגיה והסיבה לבחירתה, זמני טעינה, פריקה ויצוא זמינים, יעד הטעינה והעתודה. השוו את שעת החישוב המקומית ואת הגרסה לאישור של SEM. ההמלצה נשארת גלויה גם במצב ידני. הגרסה הקודמת נשמרת בזיכרון עד לטעינה מחדש של האינטגרציה.

ב־SEM מתגי היצוא, תעריף הלילה ופריקת הבוקר מסומנים כשהם בשליטת Solar Forecast. ‏ON ו־OFF מציינים החלטה שאומתה. מקף מציין שאין אישור כעת. כדי לחזור להגדרות הידניות השמורות, כבו את בקרת המודל דרך **Solar ← אופטימיזציה**. בקרת היבוא נשארת עצמאית.

לאחר הפעלה SEM ממתין לדיווח פיזי נוסף. כשהשליטה בידי Solar, מצב ידני שמור של תעריף הלילה לבדו אינו מפעיל שוב את הסצנה. בדקו בנפרד את אישור התוכנית ואת קריאות הממיר.

### בדיקת סיבת ההשהיה

פתחו את **היום** ב־Solar או את **בקרה לפי מודל** ב־SEM. ההודעה ״יצוא בשעות היום ממתין לשמש״ מתייחסת ליעד היום. החלטת הלילה יכולה לשמור על הטעינה, לאפשר שימוש רגיל או להמתין לתחילת ההנחה. שעות ההנחה נקבעות לפי לוח הספק. כשהחיבור מתנתק או תוקף ההחלטה פג, האישור מוסר.

- **לאחר הפעלה.** SEM ממתין לדיווח שני מהחיישן הפיזי לפחות שנייה אחרי הראשון. אם החיישן לא היה זמין, הבדיקה חוזרת. מצב ששוחזר לבדו אינו מספיק.
- **ערך קבוע.** בזוגות מוכרים SEM בודק ברישום של HA את הפלטפורמה והמזהה הייחודי של שתי הישויות, את היחידות ואת ההתאמה בין הקריאות. עבור העתודה הזוג הוא `number.battery_reserved_soc_for_backup` ו־`sensor.battery_reserved_soc_for_backup`. השדה `last_reported` של החיישן הפיזי קובע את עדכניות הדיווח. פער בערכים, יחידות שגויות או מקור לא זמין מונעים אישור.
- **ממתינים לקריאת BMS.** בדקו את זמני הדיווח של שתי מגבלות הזרם שלהלן. הסף של 1,200 שניות חל גם בלילה. הזמן המוצג מתייחס לדגימת האבחון האחרונה. דיווח חדש מאפשר ל־SEM לבחון שוב את כל התנאים.

- `sensor.bms_max_charging_current`
- `sensor.bms_max_discharging_current`

בשעות החשכה, כשאין הצעת יצוא ליום, SEM יכול לאשר החלטת לילה נפרדת לאחר אימות התחזית והקריאות. לפני תחילת ההנחה מוצג ״מחוץ לשעות ההנחה״. המתנה לשמש כשלעצמה אינה מתירה יצוא או מכירת בוקר.

מצב **ON** מאפשר פעולות לפי תוכנית מאומתת. **OFF** מחזיר את המצבים הידניים. מגבלת יצוא מאושרת של אפס או היעדר אימות לשחזור מדויק של מגבלת הטעינה חוסמים בקרת יצוא ומכירות בוקר לפי המודל. החלטת לילה נפרדת משאירה את מגבלת הטעינה ללא שינוי.

רק לשני חיישני Modbus המאומתים של מגבלות זרם הטעינה והפריקה של ה־BMS מותר גיל דיווח של עד 1,200 שניות כולל. SEM תומך בדגימה כל 600 שניות בלי לשנות את התזמון. חוסר זמינות, יחידות שגויות או אי־התאמה חוסמים החלטה מיד. למתח הסוללה ולקריאה החוזרת של מגבלת הספק הפריקה נשמר הסף של 90 שניות.

**פעולה והגנות** במצב ON המודל בוחר אם להפעיל בקרת יצוא ומה היעד הזמני. היעד הידני נשמר. יש לבדוק את המגבלה המאושרת בהגדרות המיטוב, שיוך המונים, פעולות הסצנות ולוח ההנחה של הספק ב־SEM. השוואה חודשית אינה מפעילה פקודות.

החלטות הלילה והבוקר תקפות עד 20 דקות ממועד החישוב בנפרד מהצעת היום. בחצות המחיר מתעדכן לפי התאריך, ותאריך הפתיחה של חלון ההנחה נשמר. עלות הקנייה מושווית להכנסה מיצוא שעליה מוותרים, להפסדים ולבלאי. רק קיטום צפוי מפחית עלות זו. תשלומים קבועים אינם מופחתים ממנה.

פריקה כדאית יכולה להתחיל פעם אחת בדקה שהוגדרה לפני הזריחה. נדרשים נתוני טעינה, טמפרטורה ומגבלות BMS עדכניים, עדות למקור סולארי בלבד, הספק תואם, סף טעינה בחומרה שאינו נמוך מיעד העצירה ודרך חזרה מאומתת. SEM בודק את המצב ומבקש עצירה בתום החלון, באובדן האימות או בהפעלה מחדש. המודל אינו מתכנת טיימר בחומרה. יש לוודא את פעולת הסצנות וההגנות במכשיר לפני ההפעלה.

### תחזית דינמית

במסך **היום** מוצג יום השמש הבא. החישוב מבוסס על שעות מדידה מלאות מתוך 28 הימים הקודמים. נדרשים שבעה ימים תקינים לפחות ושלוש מדידות לכל שעה. מרווח הצריכה בכל שעה הוא ההפרש החיובי בין האחוזון ה־75 לממוצע. תחזית חלשה למחר יכולה להוסיף עד 10% מהקיבולת. החישוב כולל את הדקה המדויקת של תחילת ההנחה, שעות בוקר יקרות וימים ללא הנחה.

רזרבת הגיבוי של Sungrow והקיבולת השימושית קובעות את הגבול התחתון. הצורך בטעינה תלוי בצריכת הבית ובייצור הזמין. כשיש עודף, יעד ברירת המחדל הוא 90%. מפחיתים ממנו 80% מהעודף שניתן לאגור לאחר צריכה, מגבלות הספק והפסדים, תוך שמירה על הרזרבה. הצריכה לפני השיא מפנה מקום. היתרה עוברת את חצות. תרחיש נפרד מעריך קליטת עודף עד לקיבולת מלאה. היעד אינו משנה את מגבלות מערכת ניהול הסוללה.

במסך **מיטוב** פתחו את התרחישים החודשיים ובחרו **השוואה** בחישוב הדינמי. המגבלה כאן משמשת להשוואה בלבד. לכל החלופות טעינה התחלתית זהה. שווי השינוי במלאי הוא השינוי באנרגיה בצד הזרם הישר כפול נצילות הפריקה ותעריף הקנייה הנמוך בניכוי בלאי, עם מחיר מזערי אפס. ההשוואה מבוססת על ערך אחיד עד לרזרבה ומציגה את הטעינה הצפויה בסוף התקופה. הסכום כולל חיסכון בצריכת הבית, רכישה, מכירה עם תוספת אורבנית פעם אחת, תשלום על חוסר, בלאי והוצאות. התכנון החודשי מתעדכן בכל יום עד סוף החודש. בחירת מצב לילה לפי מחיר ומכירה בבוקר הן הדמיות בלבד.

עדכנו דרך HACS את Solar Yield Forecast לגרסה 1.26.0 ואת Sungrow Energy Manager לגרסה 4.9.0. הפעילו מחדש את Home Assistant פעם אחת ורעננו את הדף. מרווחי הדגימה, מגבלות ההספק, העתודה, התעריפים וההגדרות הידניות נשמרים. בקרת היבוא נשארת עצמאית.

לשונית **היום** ב־Solar זמינה למנהלים. ב־SEM מופיעה **בקרה לפי מודל** מתחת למדידות. יעד היצוא, תחום הסטייה, ההשהיה והצעד מוצגים יחד.

- במצב ON מצב יעד היום והחלטת הלילה מוצגים בנפרד.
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

При часовом запросе Solar и SEM могут удерживать только уже принятый план до окончания его срока и максимум 30 секунд после границы часа. Новых команд в это время нет. Ошибка проверки или потеря телеметрии прекращает удержание. При включённом управлении по модели SEM читает точный максимум зарядки. Если лимит лежит вне сетки шага и его точное восстановление не подтверждено, SEM оставляет лимит без изменений, приостанавливает изменение цели экспорта и сохраняет штатную цель в настройках.

Счётчики и локальный пересчёт каждые пять минут не сдвигают часовую проверку. В 20:00 по местному времени Solar запрашивает данные для вечернего снимка. После сбоев повторяет через 5, 10, 20, 40 и далее 60 минут с учётом более долгого Retry-After. Время успешной проверки, получения полного ответа, изменения содержимого и локального пересчёта доступны отдельно в диагностике. При наличии валидаторов HTTP проверка может вернуть 304. Иначе Solar сверяет весь ответ. Полная сверка обязательна при смене даты и после шести часов.

При сбое основного запроса до истечения трёх часов с успешной проверки доступен осторожный режим. Требуются непрерывный профиль до конца дня, свежие экспорт, SOC, резерв и лимит заряда. Действует только базовая цель SEM без новых прогнозных продаж и принудительных разрядов. По истечении срока или при пробелах прогнозное управление приостанавливается. Штатные защиты, тариф и настройки сохраняются. При перезапуске нужен новый ответ.

## Open-Meteo · EN

During an hourly request, Solar and SEM may retain an already accepted plan until its original expiry, for at most 30 seconds past the hour. No new control commands are issued during this hold. Failed checks or missing telemetry end the hold. With Model Control on, SEM reads an exact charge maximum. If the limit falls outside the step grid and exact restoration is unverified, SEM leaves the limit unchanged, pauses model export adjustments and preserves the configured base target.

Meter events and the five-minute local calculation leave hourly checks intact. Solar schedules an evening check at 20:00 local time. Failures back off for 5, 10, 20, 40, then 60 minutes or longer if Retry-After requires it. Diagnostics distinguish successful validation, full retrieval, changed content and local calculation. HTTP validators enable 304 responses. Otherwise Solar compares the full response, also required on date rollover and after six hours.

A failed primary check allows conservative operation for less than three hours since the last success. This requires coverage through today and fresh export, SOC, reserve and charge-limit readings. Only the SEM baseline applies, with no new forecast sales or forced discharges. Gaps or expiry suspend forecast control. Normal guards, tariff and settings remain in force. Restart requires a new response.

## Open-Meteo · HE

בבדיקה השעתית ניתן לשמור רק תוכנית שכבר אושרה, עד תום התוקף המקורי ולכל היותר 30 שניות מעבר לשעה. בזמן ההמתנה אין פקודות חדשות. כשל בבדיקה או אובדן נתונים מפסיקים את ההמתנה. בבקרה לפי מודל SEM קורא את ערך הטעינה המרבי המדויק. אם הערך חורג ממדרגות הכוונון ואין אישור לשחזור מדויק, SEM שומר את המגבלה ללא שינוי, משהה את בקרת היצוא לפי המודל ושומר את יעד הבסיס בהגדרות.

עדכוני המונים והחישוב המקומי כל חמש דקות אינם דוחים את הבדיקה השעתית. הבדיקה בערב מתוזמנת לשעה 20:00 המקומית. אחרי כשל מנסים שוב אחרי 5, 10, 20, 40 ואז 60 דקות, או מאוחר יותר לפי Retry-After. האבחון מפריד בין בדיקה מוצלחת, קבלת נתונים מלאים, שינוי בתוכן וחישוב מקומי. אם השרת מאפשר אימות HTTP תיתכן תשובת 304. אחרת מתבצעת השוואה מלאה, וכן בחילוף התאריך ואחרי שש שעות.

בכשל של השירות הראשי מתאפשר מצב שמרני עד פחות משלוש שעות מהבדיקה המוצלחת האחרונה. נדרשים כיסוי עד סוף היום ונתונים עדכניים של ייצוא, טעינה, רזרבה ומגבלת טעינה. חל רק יעד הבסיס של SEM ללא מכירות חדשות לפי תחזית או פריקות כפויות. בחוסר נתונים או בתום הזמן בקרת התחזית מושהית. ההגנות, התעריף וההגדרות נשמרים. לאחר הפעלה מחדש נדרשת תשובה חדשה.
