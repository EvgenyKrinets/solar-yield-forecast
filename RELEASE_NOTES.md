## 1.8.0 · Energy balance / Энергобаланс / מאזן אנרגיה

- **RU** — В панели Solar Forecast администратору доступен энергобаланс с историей, сравнением выработки, месячными нормативами, доплатой Urban, штрафами, расходами, батареей, сценариями и окупаемостью. Настройте счётчики энергии, цены по месяцам, скидку и инвестиции через параметры интеграции. Существующую запись и сенсоры выработки сохраните. Формат локального архива не менялся. Управления инвертором нет.
- **EN** — Open Energy balance as administrator. Configure separate grid and battery meters, monthly export targets, dated prices, discount hours and costs. Compare saved readings, export bonuses, penalties, battery use and payback scenarios. Keep the existing entry and PV sensors. No storage migration or inverter control.
- **HE** — מנהלי מערכת יכולים לפתוח את מאזן האנרגיה, להגדיר מונים נפרדים, יעדי יצוא, תעריפים לפי חודש, שעות הנחה ועלויות, ולהשוות בין תרחישים. יש לשמור על רשומת האינטגרציה וחיישני הייצור הקיימים. אין שינוי בפורמט הארכיון ואין שליטה בממיר.

Update the entire integration folder and restart Home Assistant. Refresh the browser. Hourly Recorder sums are required for grid settlement. Missing readings do not trigger penalties. Review the README before interpreting estimates.
