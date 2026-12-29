## Solar Yield Forecast 1.18.0

### Русский

В **Энергобалансе** расчётный ориентир и долгосрочный прогноз теперь плавно меняются на границах месяцев. Модель распределяет по дням энергию каждого месяца с учётом сезонных поправок станции. Показания счётчиков, сохранённые прогнозы и ближайший прогноз погоды остаются без изменений.

При наличии погодного архива расчёт сохраняет месячную энергию до ограничений. Распределение по часам влияет на заряд батареи и потери при ограничении экспорта, поэтому итоговая выработка и финансовый прогноз могут немного измениться. Дополнительная настройка не нужна.

### English

**Energy balance** now smooths the climate reference and long-range generation forecast across month boundaries. The model distributes each month’s energy over its days and applies the station’s seasonal adjustments to the forecast. Meter readings, saved forecasts and the live weather forecast stay unchanged.

With a weather archive, the model preserves each month’s energy before curtailment. The timing of production affects battery charging and export limits, so usable generation and projected revenue can change slightly. No setup is needed.

### עברית

ב**מאזן האנרגיה** ערכי הייחוס האקלימיים ותחזית הייצור לטווח ארוך משתנים כעת בהדרגה במעבר בין חודשים. המודל מפזר את האנרגיה החודשית בין הימים ומביא בחשבון את הכיול העונתי של המערכת בתחזית. קריאות המונים, התחזיות השמורות ותחזית מזג האוויר לטווח הקצר נשארות ללא שינוי.

כאשר ארכיון מזג האוויר זמין, כמות האנרגיה החודשית לפני מגבלות הייצור נשמרת. התפלגות הייצור לאורך היום משפיעה על טעינת הסוללה ועל מגבלת היצוא, ולכן הייצור הצפוי והתחזית הכספית עשויים להשתנות מעט. אין צורך בהגדרה נוספת.
