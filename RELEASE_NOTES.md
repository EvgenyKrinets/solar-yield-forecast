## 1.9.0 · Сравнение стратегий / Strategy comparison / השוואת תרחישים

- **RU** — Две линии окупаемости, разница в ₪ и месяцах, помесячная детализация. Фактические потоки полных месяцев отмечены отдельно от модели. Добавлены приоритет экспорта, сохранённый избыток и временная проверка летнего пика. Заряд и разряд задаются раздельно. Проверьте новое значение мощности заряда (28 кВт по умолчанию). Ограничение ночного сценария в 6 кВт удалено.
- **EN** — Compare current and best tested operation side by side. See meter coverage, surplus captured, benefit and months saved. Review the new available charge power (28 kW by default). The legacy power setting now applies to discharge only. No fixed 6 kW overnight cap.
- **HE** — השוואה בין התפעול הנוכחי לתרחיש הטוב שנבדק, כולל כיסוי מדידות, ניצול עודפים, הפרש בשקלים ובחודשי החזר. בדקו את הספק הטעינה החדש (28 קילוואט כברירת מחדל). הערך הקודם משמש לפריקה בלבד. הוסרה המגבלה הקבועה של 6 קילוואט בלילה.

Update through HACS, restart Home Assistant and refresh the browser. Keep the existing integration entry and recorder history. No inverter commands or data migration.
