## Русский

Solar проверяет Open-Meteo раз в час независимо от показаний счётчиков. Проверка источника, получение полного набора, изменение прогноза и локальный пересчёт отмечаются отдельно. В настройках видны сохранённое место или координаты. Страну и город можно искать на русском, английском и иврите.

При часовом запросе Solar и SEM могут удерживать только уже принятый план до окончания его срока и максимум 30 секунд после границы часа. Новых команд в это время нет. Ошибка проверки или потеря телеметрии прекращает удержание. При включённом управлении по модели SEM читает точный максимум зарядки. Если лимит лежит вне сетки шага и его точное восстановление не подтверждено, SEM оставляет лимит без изменений, показывает паузу и сохраняет штатную цель в настройках.

Для совместной работы обновите Solar Yield Forecast до 1.23.0 и Sungrow Energy Manager до 4.6.0. Если источник недоступен, при полном покрытии и свежих показаниях доступна только базовая цель, без новых продаж и принудительных разрядов по прогнозу. Через три часа с успешной проверки прогнозное управление приостанавливается. Со старой версией сохраняется 30-минутное ограничение.

## English

Solar checks Open-Meteo hourly, independently of meter updates. Source validation, full download, changed content and local calculation have separate timestamps. Settings show the saved place or coordinates. Search countries and cities in Russian, English or Hebrew.

During an hourly request, Solar and SEM may retain an already accepted plan until its original expiry, for at most 30 seconds past the hour. No new control commands are issued during this hold. Failed checks or missing telemetry end the hold. With Model Control on, SEM reads an exact charge maximum. If the limit falls outside the step grid and exact restoration is unverified, SEM leaves the limit unchanged, shows a pause and preserves the configured base target.

Pair Solar Yield Forecast 1.23.0 with Sungrow Energy Manager 4.6.0. During an outage only the base target is available with complete coverage and fresh readings. No new forecast sales or forced discharges are allowed. Forecast control pauses three hours after the last successful check. Older peers retain the 30-minute cutoff.

## עברית

Solar בודק את Open-Meteo מדי שעה ללא תלות בעדכוני המונים. זמני הבדיקה, ההורדה המלאה, שינוי התחזית והחישוב המקומי מוצגים בנפרד. ההגדרות מציגות את המקום השמור או הקואורדינטות. ניתן לחפש מדינה ועיר ברוסית, באנגלית ובעברית.

בבדיקה השעתית ניתן לשמור רק תוכנית שכבר אושרה, עד תום התוקף המקורי ולכל היותר 30 שניות מעבר לשעה. בזמן ההמתנה אין פקודות חדשות. כשל בבדיקה או אובדן נתונים מפסיקים את ההמתנה. בבקרה לפי מודל SEM קורא את ערך הטעינה המרבי המדויק. אם הערך חורג ממדרגות הכוונון ואין אישור לשחזור מדויק, SEM שומר את המגבלה ללא שינוי, מציג השהיה ושומר את יעד הבסיס בהגדרות.

יש לעדכן יחד את Solar Yield Forecast לגרסה 1.23.0 ואת Sungrow Energy Manager לגרסה 4.6.0. בכשל של השירות ניתן להשתמש רק ביעד הבסיס עם כיסוי מלא וקריאות עדכניות, ללא מכירות חדשות או פריקות כפויות לפי התחזית. בקרת התחזית מושהית שלוש שעות אחרי הבדיקה המוצלחת האחרונה. בגרסאות ישנות נשמרת מגבלת 30 הדקות.
