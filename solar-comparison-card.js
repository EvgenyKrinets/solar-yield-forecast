/* Solar Comparison Card: day-aligned Sungrow power and 30-day forecast. */
// Integrate recorder states as a step function, splitting at UTC quarter hours.
// Unknown/unavailable gaps up to ten minutes are linearly bridged; longer
// gaps break coverage so missing measurements are never hidden.
function solarQuarterHours(rows, unit, now = Date.now()) {
  const step = 900000, maxInterpolatedGap = 600000, bins = new Map();
  const samples = rows.map(s => ({time: Date.parse(s.last_updated || s.last_changed),
    value: s.state === null || s.state === '' ? NaN : Number(s.state),
    unit: String(s.attributes?.unit_of_measurement || unit).toLowerCase()}))
    .filter(s => Number.isFinite(s.time)).sort((a,b) => a.time-b.time);
  const watts = s => Number.isFinite(s?.value) && s.value >= 0 && ['kw','w'].includes(s.unit)
    ? s.value * (s.unit === 'kw' ? 1000 : 1) : NaN;
  const addSegment = (segmentStart, end, fromWatts, toWatts=fromWatts) => {
    const duration=end-segmentStart;
    for (let t=segmentStart; t<end;) {
      const binStart = Math.floor(t/step)*step, stop = Math.min(end,binStart+step);
      const bin = bins.get(binStart) || {energy:0, covered:0};
      // Integrate the linear bridge exactly over this part of the quarter.
      const a=duration ? (t-segmentStart)/duration : 0;
      const b=duration ? (stop-segmentStart)/duration : 0;
      bin.energy += ((fromWatts+(toWatts-fromWatts)*a)+(fromWatts+(toWatts-fromWatts)*b))/2*(stop-t);
      bin.covered += stop-t;
      bins.set(binStart,bin); t=stop;
    }
  };
  for (let i=0;i<samples.length;i++) {
    const currentWatts=watts(samples[i]);
    if (Number.isFinite(currentWatts)) {
      addSegment(samples[i].time,Math.min(samples[i+1]?.time ?? now,now),currentWatts);
      continue;
    }
    const gapStart=samples[i].time;
    let lastInvalid=i;
    while (lastInvalid+1<samples.length && !Number.isFinite(watts(samples[lastInvalid+1]))) lastInvalid++;
    const previous=samples[i-1], next=samples[lastInvalid+1];
    const previousWatts=watts(previous), nextWatts=watts(next);
    if (Number.isFinite(previousWatts) && Number.isFinite(nextWatts) &&
        next.time-gapStart<=maxInterpolatedGap) {
      addSegment(gapStart,Math.min(next.time,now),previousWatts,nextWatts);
    }
    i=lastInvalid;
  }
  return [...bins].filter(([t,b]) => t+step<=now && b.covered===step)
    .map(([t,b]) => ({time:t+step/2, power_w:b.energy/step, energy_kwh:b.energy/3600000000}));
}
// Shape-preserving cubic curves pass through every measured point. Limiting
// tangents avoids invented peaks/negative power; missing quarters stay gaps.
// This changes only SVG geometry, never the interval values or energy totals.
function solarSmoothPath(points, x, y, smooth = true, baseline = null) {
  const groups = [];
  for (const point of points) {
    const group = groups[groups.length - 1], previous = group?.[group.length - 1];
    if (!previous || point[0] <= previous[0] || point[0] - previous[0] > .26) groups.push([point]);
    else group.push(point);
  }
  const xy = p => `${x(p[0]).toFixed(2)},${y(p[1]).toFixed(2)}`;
  return groups.map(group => {
    let path = 'M' + xy(group[0]);
    const slopes = group.slice(1).map((p, i) => (p[1] - group[i][1]) / (p[0] - group[i][0]));
    const tangent = group.map((p, i) => {
      if (i === 0) return slopes[0] || 0;
      if (i === group.length - 1) return slopes[i - 1] || 0;
      const a = slopes[i - 1], b = slopes[i];
      return a * b > 0 ? 2 * a * b / (a + b) : 0;
    });
    for (let i = 1; i < group.length; i++) {
      const a = group[i - 1], b = group[i], dx = (b[0] - a[0]) / 3;
      path += smooth ? ` C${xy([a[0] + dx, a[1] + dx * tangent[i - 1]])} ${xy([b[0] - dx, b[1] - dx * tangent[i]])} ${xy(b)}` : ' L' + xy(b);
    }
    // Close each contiguous section separately so the fill cannot bridge gaps
    // or extend today's observations into the forecast part of the day.
    if (baseline !== null) path += ` L${xy([group[group.length - 1][0], baseline])} L${xy([group[0][0], baseline])} Z`;
    return path;
  }).join(' ');
}
function solarTimeLabel(hour) {
  const minutes=Math.max(0,Math.min(1440,Math.round(hour*60)));
  return String(Math.floor(minutes/60)).padStart(2,'0')+':'+String(minutes%60).padStart(2,'0');
}
// Preserve the card and controls: replacing the entire shadow tree resets
// scrolling/focus in the HA mobile webview, especially in expanded mode.
function solarPatch(parent, template) {
  [...template.childNodes].forEach((next,i)=>{
    const old=parent.childNodes[i];
    if(!old){parent.append(next.cloneNode(true));return;}
    if(old.nodeType!==next.nodeType||old.nodeName!==next.nodeName||next.classList?.contains('chart-wrap')){
      old.replaceWith(next.cloneNode(true));return;
    }
    if(next.nodeType===3){if(old.textContent!==next.textContent)old.textContent=next.textContent;return;}
    if(next.nodeType!==1)return;
    for(const attr of [...old.attributes])if(!next.hasAttribute(attr.name)&&!(old.tagName==='DETAILS'&&attr.name==='open'))old.removeAttribute(attr.name);
    for(const attr of [...next.attributes])if(old.getAttribute(attr.name)!==attr.value)old.setAttribute(attr.name,attr.value);
    if(next.tagName==='INPUT'&&old.value!==next.value)old.value=next.value;
    solarPatch(old,next);
  });
  while(parent.childNodes.length>template.childNodes.length)parent.lastChild.remove();
}
const solarDay = (date,timeZone='Asia/Jerusalem') => new Intl.DateTimeFormat('en-CA', {timeZone,year:'numeric',month:'2-digit',day:'2-digit'}).format(date);
function solarShift(day, amount, unit='day') {
  const d=new Date(day+'T12:00:00Z');
  if(unit==='month'){d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()+amount);}
  else if(unit==='year'){d.setUTCMonth(0,1);d.setUTCFullYear(d.getUTCFullYear()+amount);}
  else d.setUTCDate(d.getUTCDate()+amount);
  return d.toISOString().slice(0,10);
}
// Convert a local calendar midnight with the offset at that date (including DST).
function solarMidnight(day,timeZone='Asia/Jerusalem') {
  let t=Date.parse(day+'T00:00:00Z');
  for(let i=0;i<3;i++){
    const parts=new Intl.DateTimeFormat('en-CA',{timeZone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date(t));
    const v=Object.fromEntries(parts.map(p=>[p.type,p.value]));
    t+=Date.parse(day+'T00:00:00Z')-Date.parse(`${v.year}-${v.month}-${v.day}T${v.hour}:${v.minute}:${v.second}Z`);
  }
  return t;
}
// Historical originals are never replaced by a current/retrospective forecast.
function solarHistoricalDays(attrs, mode='best') {
  const result={};
  const priority={day_ahead:0,morning:1,late_start:2};
  for(const row of (attrs.forecast_ledger_history||[])){
    if(!(row.kind in priority))continue;
    if(mode!=='best'&&row.kind!==mode)continue;
    if(row.kwh==null||!Number.isFinite(Number(row.kwh))||Number(row.kwh)<0)continue;
    if(!result[row.date]||priority[row.kind]<priority[result[row.date].kind])result[row.date]=row;
  }
  return result;
}
const SOLAR_SNAPSHOTS = {
  day_ahead: {label:'Накануне', color:'#a855f7', dash:'7 4'},
  morning: {label:'Утром', color:'#087f9c', dash:'2 3'},
  late_start: {label:'Поздний запуск — вне оценки точности', color:'#a855f7', dash:'7 4'},
};
const solarPowerPoint = p => p?.power_w != null && Number.isFinite(Date.parse(p.time))
  && Number.isFinite(Number(p.power_w)) && Number(p.power_w) >= 0;

const SOLAR_TEXT = [
 ['Мощность станции','Plant power','הספק המערכת'],
 ['За период','Period totals','סיכום לתקופה'],
 ['По счётчику','Meter reading','לפי מונה'],
 ['Оценка за день','Full-day estimate','הערכה יומית'],

 ['Текущий пересчёт','Current estimate','חישוב נוכחי'],
 ['Отклонения по часам','Hourly deviations','סטיות לפי שעה'],
 ['Локальное время','Local time','זמן מקומי'],
 ['Отклонения доступны за часы с четырьмя общими 15-минутными интервалами.','Deviations are available for hours with four matching 15-minute intervals.','הסטיות מוצגות לשעות עם ארבעה מקטעים תואמים בני 15 דקות.'],
 ['Разница в процентах рассчитана от факта.','The percentage difference uses actual yield as the denominator.','ההפרש באחוזים מחושב ביחס לייצור בפועל.'],
 ['На графике дня сохранённые прогнозы подписаны временем выпуска. Почасовое сравнение учитывает только интервалы с данными.','Saved forecasts on the day chart show their issue times. Hourly comparisons use intervals with available data.','התחזיות השמורות בגרף היומי כוללות את שעות הפרסום. ההשוואה לפי שעה מבוססת על מקטעים עם נתונים.'],
 ['Интеграл мощности','Integrated power','אינטגרל ההספק'],
 ['Интервалов мощности с данными','Power intervals with data','מקטעי הספק עם נתונים'],
 ['Смещение учитывает знак разницы между прогнозом и фактом.','Bias preserves the sign of the difference between forecast and actual.','הטיה שומרת על סימן ההפרש בין התחזית לייצור בפועל.'],

 ['Версия интеграции','Integration version','גרסת האינטגרציה'],
 ['Солнечные панели','Solar panels','פאנלים סולאריים'],['Язык','Language','שפה'],['Авто','Auto','אוטומטי'],['Нет доступного прогноза','No forecast available','אין תחזית זמינה'],
 ['Точность первоначального прогноза','Original forecast accuracy','דיוק התחזית המקורית'],
 ['Пока нет завершённых дней для сравнения.','No completed days are available for comparison yet.','עדיין אין ימים שהסתיימו לצורך השוואה.'],
 ['Нет данных за выбранный период.','No data for the selected period.','אין נתונים לתקופה שנבחרה.'],
 ['Выберите другой период или время составления прогноза.','Choose another period or forecast issue time.','בחרו תקופה אחרת או מועד אחר ליצירת התחזית.'],
 ['Данные появятся после завершения дня с заранее сохранённым прогнозом.','Results appear after a day with an advance forecast has ended.','התוצאות יופיעו לאחר סיום יום שעבורו נשמרה תחזית מראש.'],
 ['Как читать показатели','Understanding the metrics','איך לקרוא את המדדים'],
 ['Ошибка — сумма абсолютных отклонений, делённая на суммарную фактическую выработку.','Error is the sum of absolute deviations divided by total actual yield.','השגיאה היא סכום הסטיות המוחלטות חלקי סך הייצור בפועל.'],
 ['Положительное смещение означает завышенный прогноз.','Positive bias means the forecast is too high.','הטיה חיובית מציינת תחזית גבוהה מהייצור בפועל.'],
 ['Сравниваются только завершённые дни с известным итогом.','Only completed days with a known total are compared.','ההשוואה כוללת רק ימים שהסתיימו עם סיכום ידוע.'],
 ['Обновление модели не меняет сохранённые прогнозы.','Recalculation does not change saved forecasts.','חישוב מחדש אינו משנה תחזיות שנשמרו.'],
 ['Накануне, после 20:00','Previous evening, after 20:00','בערב הקודם, אחרי 20:00'],['До начала генерации','Before generation starts','לפני תחילת הייצור'],
 ['Поздний запуск — вне оценки точности','Late start — excluded from accuracy scoring','הפעלה מאוחרת — לא נכללת במדדי הדיוק'],
 ['Нет сохранённого первоначального прогноза. Исторический пересчёт не заменяет исходный прогноз.','No original forecast was saved. A retrospective calculation cannot replace it.','לא נשמרה תחזית מקורית. חישוב בדיעבד אינו מחליף אותה.'],
 ['Фиксированный прогноз','Fixed forecast','תחזית קבועה'],['Зафиксированный прогноз','Fixed forecast','תחזית קבועה'],['Зафиксированный','Fixed','קבועה'],
 ['Выработка','Yield','ייצור'],['Уточнённый итог','Updated daily estimate','הערכת ייצור יומית מעודכנת'],['О прогнозе','About this forecast','על התחזית'],
 ['Предыдущий день','Previous day','היום הקודם'],['Предыдущий период','Previous period','התקופה הקודמת'],['Следующий период','Next period','התקופה הבאה'],
 ['Выбрать дату','Choose date','בחירת תאריך'],['Сбросить масштаб','Reset zoom','איפוס זום'],['Сбросить Zoom','Reset zoom','איפוס זום'],
 ['Развернуть график','Expand chart','הגדלת הגרף'],['Свернуть','Collapse','צמצום'],['Сегодня','Today','היום'],
 ['Всё время','All time','כל התקופה'],['Неделя','Week','שבוע'],['Месяц','Month','חודש'],['Интервал','Date range','טווח תאריכים'],['День','Day','יום'],['Год','Year','שנה'],
 ['Накануне','Previous evening','בערב הקודם'],['Утром','Morning','בבוקר'],['PV · факт','PV · actual','PV · בפועל'],['PV (факт)','PV (actual)','PV (בפועל)'],
 ['Факт − прогноз','Actual − forecast','בפועל פחות התחזית'],['Факт − прогноз','Actual − forecast','בפועל פחות התחזית'],
 ['Дата','Date','תאריך'],['Прогноз','Forecast','תחזית'],['Факт','Actual','בפועל'],['Версия','Version','גרסה'],
 ['Ошибка','Error','שגיאה'],['Смещение','Bias','הטיה'],['Дней','Days','ימים'],['дней','days','ימים'],
 ['Прогноз выработки на','Yield forecast for','תחזית ייצור עבור'],['Загрузка истории…','Loading history…','טעינת היסטוריה…'],
 ['Нет данных за выбранную дату','No data for the selected date','אין נתונים לתאריך שנבחר'],
 ['Мощность вчера, сегодня и прогноз','Previous day, actual and forecast power','הספק ביום הקודם, בפועל ובתחזית'],['Выработка за выбранный период','Yield for the selected period','ייצור בתקופה שנבחרה'],
 ['Сравнение по совпадающим завершённым дням','Comparison of matching completed days','השוואת ימים תואמים שהסתיימו'],
 ['Нет подходящих пар.','No matching days.','אין ימים תואמים.'],['Факт за доступные дни','Actual yield for available days','ייצור בפועל בימים הזמינים'],
 ['Поздних запусков','Late starts','הפעלות מאוחרות'],['вне сравнения','excluded from comparison','לא נכללות בהשוואה'],
 ['Пропуски не заменяются нулями.','Missing values are not replaced with zeros.','נתונים חסרים אינם מוחלפים באפסים.'],
 ['Неполный период не является полным итогом.','A partial period is not a complete total.','תקופה חלקית אינה סיכום מלא.'],
 ['Нажмите столбец для детализации.','Select a bar for details.','לחצו על עמודה להצגת פירוט.'],
 ['Начало интервала должно быть не позже конца.','The start date must not be after the end date.','תאריך ההתחלה אינו יכול להיות אחרי תאריך הסיום.'],
 ['Выберите интервал не больше 10 лет.','Choose a range of no more than 10 years.','בחרו טווח של עד 10 שנים.'],
 ['исторический прогноз','fixed forecast','תחזית קבועה'],['текущий прогноз','current forecast','תחזית נוכחית'],['нет данных','no data','אין נתונים'],
 ['дней с данными','days with data','ימים עם נתונים'],['дней факта','actual days','ימים עם נתוני אמת'],['дней прогноза','forecast days','ימים עם תחזית'],
 ['факт','actual','בפועל'],['прогноз','forecast','תחזית'],['кВт·ч','kWh','קוט״ש'],['кВт','kW','קילוואט'],
 ['Пропуск измерений — соединение для ориентира','Missing measurements — visual guide only','מדידות חסרות — חיבור להמחשה בלבד'],
 ['Энергия за 15 мин','Energy per 15 min','אנרגיה ב־15 דקות'],['Отклонение','Deviation','סטייה'],
 ['Не удалось обновить погоду','Weather update failed','עדכון מזג האוויר נכשל'],['причина не указана','no reason provided','לא צוינה סיבה'],
 ['Срок действия предыдущего прогноза истёк.','The previous forecast has expired.','תוקף התחזית הקודמת פג.'],
 ['Показан предыдущий прогноз — данные устарели.','Showing the previous forecast — weather data is stale.','מוצגת התחזית הקודמת — נתוני מזג האוויר אינם עדכניים.'],
 ['Последняя загрузка','Last update','עדכון אחרון'],['История','History','היסטוריה'],
 ['Дальний ансамблевый прогноз — точность ниже','Long-range ensemble forecast — lower confidence','תחזית אנסמבל לטווח ארוך — ודאות נמוכה יותר'],['Основной прогноз погоды','Main weather forecast','תחזית מזג האוויר הראשית'],
 ['Помощь по графику','Chart help','עזרה לגרף'],
 ['Разведите два пальца для увеличения. Перемещайте увеличенный график пальцем. Двойное нажатие сбрасывает масштаб.','Pinch to zoom. Drag to pan a zoomed chart. Double-tap to reset.','הרחיקו שתי אצבעות להגדלה. גררו כדי להזיז גרף מוגדל. הקשה כפולה מאפסת את הזום.'],
 ['Мощность усредняется за 15 минут. Короткие пропуски до 10 минут восстанавливаются между соседними измерениями; более длинные остаются пустыми.','Power is averaged over 15 minutes. Gaps up to 10 minutes are interpolated between adjacent readings; longer gaps stay empty.','ההספק הוא ממוצע של 15 דקות. פערים עד 10 דקות מושלמים בין מדידות סמוכות; פערים ארוכים יותר נשארים ריקים.'],
 ['Полосатые столбцы — дальний прогноз с меньшей точностью.','Striped bars indicate a less certain long-range forecast.','עמודות מפוספסות מציינות תחזית רחוקה עם ודאות נמוכה יותר.'],
 ['С','From','מתאריך'],['По','To','עד תאריך']
];
function solarLanguage(hass, choice='auto') {
  const requested=choice==='auto'?String(hass?.locale?.language||hass?.language||'en').toLowerCase():choice;
  return requested.startsWith('ru')?'ru':requested.startsWith('he')?'he':'en';
}
function solarTranslate(text, language) {
  if(language==='ru')return text;
  const map=new Map(SOLAR_TEXT.map(row=>[row[0],row[language==='he'?2:1]]));
  if(map.has(text.trim()))return text.replace(text.trim(),map.get(text.trim()));
  const keys=[...map.keys()].filter(k=>k.length>2).sort((a,b)=>b.length-a.length);
  const pattern=keys.map(k=>k.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|');
  return text.replace(new RegExp(pattern,'g'),key=>map.get(key));
}
function solarTranslateDOM(root, language) {
  for(const el of root.querySelectorAll('*')){
    if(['STYLE','SCRIPT'].includes(el.tagName)||el.matches('[data-user-title], .language-picker'))continue;
    for(const child of el.childNodes)if(child.nodeType===3)child.textContent=solarTranslate(child.textContent,language);
    for(const attr of ['title','aria-label'])if(el.hasAttribute(attr))el.setAttribute(attr,solarTranslate(el.getAttribute(attr),language));
  }
}
function solarPlotWidth(card){
  const outer=Math.round(card.getBoundingClientRect().width||850);
  const inset=card.hasAttribute?.('embedded')&&!card.hasAttribute('expanded')?0:32;
  return outer-inset-(outer-inset<=690?18:32);
}
function solarIcon(name){
  const paths={
    back:'M15 5l-7 7 7 7',next:'M9 5l7 7-7 7',
    expand:'M3 9V3h6M15 3h6v6M3 15v6h6M15 21h6v-6',
    shrink:'M9 3v6H3M21 9h-6V3M3 15h6M15 21v-6h6M9 15v6',
    settings:'M3 6h5m4 0h9M3 18h10m4 0h4M8 3h4v6H8zM13 15h4v6h-4z',
    curve:'M3 18V5m0 14h18M6 14c4 0 3-8 7-8s3 7 8 7',
    sun:'M12 7a5 5 0 1 1 0 10 5 5 0 0 1 0-10M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
    moon:'M20.9 14a9 9 0 0 1-11-11A9.2 9.2 0 1 0 20.9 14Z',
    globe:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M3 12h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18Z',
    menu:'M3 6h18M3 12h18M3 18h18',close:'M5 5l14 14M19 5L5 19',rail:'M3 4h18v16H3zM9 4v16',
    more:'M5 12h.1M12 12h.1M19 12h.1',refresh:'M20 4v6h-6M4 20v-6h6M20 10a8 8 0 0 0-15-2M4 14a8 8 0 0 0 15 2',
    grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    export:'M4 7h16l-4-4M20 17H4l4 4',
    cloud:'M6 18a4 4 0 0 1 0-8 6 6 0 0 1 11.5 0A4 4 0 1 1 18 18Z',
    wallet:'M4 5h14v4M4 5a2 2 0 0 0 0 4h17v11H5a2 2 0 0 1-2-2V7m18 6h-6v3h6',
    battery:'M2 6h18v12H2zM23 10v4M12 9l-3 3h4l-3 3',
    trend:'M3 19h18M4 14l5-5 4 3 7-8M15 4h5v5',
    optimize:'M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12l8-8M16 8V4l4-2v2h2l-2 4Z',
    tariff:'M3 4h18v16H3zM3 10h18M10 10v10M7 7h.1M14 15h3',
    bill:'M5 3h14v18l-4-2-3 2-3-2-4 2zM9 8h6M9 12h6',
    clock:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l3 2',
    sunrise:'M2 18h20M5 21h14M6 17a6 6 0 0 1 12 0M12 3v5M9 6l3-3 3 3M3 10l2 2m14 0 2-2',
    info:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 11v5m0-9v.5',
    reset:'M4 4v6h6M4 10a8 8 0 1 1 1 7',
    calendar:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16M8 14h2m4 0h2M8 17h2'
  };
  return '<svg class="ui-icon" aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+paths[name]+'"/></svg>';
}

const SOLAR_UI=`/* One set of surfaces, control states, metrics and table rules for all three roots. */
.syf {
  --bg:#f5f7fb; --card:#fff; --ink:#16253d; --mut:#586983; --line:#e0e6ef;
  --soft:#f1f4f9; --a:#2556c3; --t:#eaf1ff; --good:#087e67; --gold:#9d5f0b; --red:#b33546;
  --primary:#295cd2; --shadow:0 2px 4px #122f5904,0 5px 16px #122f5903;
  --radius:17px; --gutter:clamp(16px,2.35vw,36px); --space:18px;
  color-scheme:light; color:var(--ink); background:var(--bg);
  font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,system-ui,Arial,sans-serif;
  font-variant-numeric:tabular-nums; overflow-wrap:anywhere; -webkit-font-smoothing:antialiased;
  -webkit-text-size-adjust:100%; text-size-adjust:100%;
}
.syf.dark {
  color-scheme:dark; --bg:#0e1522; --card:#172132; --ink:#edf3ff; --mut:#aabbd1;
  --line:#2b3a50; --soft:#202e43; --a:#a4c2ff; --t:#223962;
  --good:#5ad9b6; --gold:#fdc476; --red:#ff9fa8; --shadow:none;
}
*,*::before,*::after{box-sizing:border-box}
[hidden]{display:none!important}
h1,h2,h3,p{margin:0}
h1,h2,h3{font-weight:650;line-height:1.3;letter-spacing:-.028em;text-wrap:balance;color:var(--ink)}
h1{font-size:clamp(21px,2vw,29px)}
h2,h3{font-size:18px}
p,small,footer,.small,.mut{color:var(--mut)}
p{line-height:1.65;margin-block:10px}
small,footer,.small{font-size:13px;line-height:1.55}
small{display:block}
button,input,select,summary,.day{
  font:inherit; color:var(--ink); min-block-size:44px; min-inline-size:44px; max-inline-size:100%;
  cursor:pointer; -webkit-tap-highlight-color:transparent; touch-action:manipulation;
}
button,input,select{
  background:var(--card); border:1px solid var(--line); border-radius:10px; padding:8px 13px;
  font-weight:550; transition:background-color .16s,border-color .16s,color .16s,box-shadow .16s;
}
input{cursor:text}
input[type=date]{direction:ltr}
button svg, .ui-icon{vertical-align:middle;flex:none}
button:disabled{opacity:.45;cursor:default}
@media(hover:hover){
 button:not(:disabled):not(.on):hover,select:hover,summary:hover,.day:hover{background:var(--soft);color:var(--a)}
 input:hover{border-color:var(--mut)}
}
button:active:not(:disabled){box-shadow:inset 0 0 0 2px var(--a)}
button.on,.primary{background:var(--primary);border-color:var(--primary);color:white}
:focus-visible{outline:3px solid var(--a);outline-offset:-3px}
summary{padding:11px 4px;font-weight:600;line-height:1.55;color:var(--mut);border-radius:8px}
summary::marker{color:var(--a)}
details[open]>summary{color:var(--ink)}
section,.surface,.yield-kpi{
  min-width:0;border:1px solid var(--line);border-radius:var(--radius);background:var(--card);
  box-shadow:var(--shadow);padding:clamp(16px,1.65vw,24px);
}
.grid,.yield-summary{display:grid;gap:var(--space);grid-template-columns:repeat(4,minmax(0,1fr))}
.metric,.yield-kpi{
  min-width:0;display:flex;flex-direction:column;align-items:stretch;gap:9px;
  padding:clamp(14px,1.4vw,21px);--tone:var(--a);text-align:start;
}
.metric .row,.kpi-top{display:flex;align-items:center;justify-content:space-between;gap:7px;font-size:14px;font-weight:550;line-height:1.35;color:var(--mut)}
.metric .row svg,.kpi-top svg{
  width:34px;height:34px;padding:7px;border-radius:11px;color:var(--tone);
  background:color-mix(in srgb,var(--tone) 9%,var(--card));flex:none;
}
.metric>strong,.yield-kpi>b{font-size:clamp(27px,2.48vw,38px);font-weight:650;letter-spacing:-.045em;line-height:1.18;align-self:flex-start;max-width:100%}
.metric strong small,.yield-kpi b small{display:inline;font-size:14px;font-weight:500;letter-spacing:0}
.metric>small,.yield-kpi time,.yield-kpi>span{color:var(--mut);font-size:13px;line-height:1.45}
.metric>small{margin-block-start:auto}
table{width:100%;border-collapse:collapse;text-align:end;line-height:1.45}
th,td{text-align:end;padding:13px 10px;border-bottom:1px solid var(--line);font-size:14px}
th{font-size:13px;color:var(--mut);font-weight:600;background:var(--soft)}
td:first-child,th:first-child{text-align:start}
tbody tr:hover,tr.sel{background:var(--t)}
tbody tr:last-child td{border-bottom:0}
.scroll,.hourly-scroll,.data-table{container-type:inline-size;margin-block-start:14px}
@container(max-width:760px){
 table,tbody,tr{display:block}
 thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 tbody tr{border:1px solid var(--line);border-radius:12px;padding:4px 12px;margin-block-end:10px}
 tbody :is(td,th),tbody :is(td,th):first-child{display:flex;align-items:center;gap:8px;justify-content:space-between;text-align:end;white-space:normal;padding:9px 0;border-block-end:1px solid var(--line)}
 tbody :is(td,th):last-child{border:0}
 tbody :is(td,th)::before{content:attr(data-label);flex:1 1 45%;text-align:start;color:var(--mut);font-size:13px}
 tbody :is(td,th):first-child{color:var(--a);font-weight:650;background:transparent}
}
.tip,.chart-tooltip{
  z-index:10;background:#14223a;color:white;pointer-events:none;
  border-radius:12px;box-shadow:0 12px 32px #0016372a;font-size:13px;line-height:1.7;
  max-width:100%;padding:12px 16px;letter-spacing:0;
}
@media(max-width:700px){
 .syf{--radius:14px;--space:12px;--gutter:12px}
 h2,h3{font-size:17px}
 input,select{font-size:16px}
 .metric,.yield-kpi{padding:13px;gap:6px}
 .metric .row,.kpi-top{font-size:13px}
 .metric .row svg,.kpi-top svg{width:26px;height:26px;padding:5px;border-radius:8px}
 .metric>strong,.yield-kpi>b{font-size:clamp(22px,5.9vw,28px)}
 .metric strong small,.yield-kpi b small{font-size:12px}
 .metric>small,.yield-kpi time,.yield-kpi>span{font-size:12px}
}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition:none!important;animation:none!important}}
`;
class SolarComparisonCard extends HTMLElement {
  connectedCallback() {
    this._resizeObserver = new ResizeObserver(([entry]) => {
      // Expanding details changes height only. Replacing the SVG then would
      // detach active touches and tooltips. A hidden card has no usable width.
      if (entry.contentRect.width > 0 &&
          Math.round(this.getBoundingClientRect().width) !== this._renderedWidth) this._render();
    });
    this._resizeObserver.observe(this);
  }
  disconnectedCallback() { this._resizeObserver?.disconnect(); }
  static getStubConfig() { return {size:'wide'}; }

  setConfig(config) {
    this.config = {
      title: 'Солнечные панели',
      pv_entity: 'sensor.total_dc_power',
      forecast_entity: 'sensor.solar_yield_forecast_power_profile_today',
      day_forecast_entity: 'sensor.solar_yield_forecast_today',
      diagnostic_entity: 'sensor.solar_yield_forecast_model_status',
      energy_entity: 'sensor.daily_pv_generation',
      size: 'wide',
      smooth: true,
      ...config
    };
    this._root = this.shadowRoot || this.attachShadow({mode: 'open'});
    this._history = null;
    this._forecast = null;
    this._compact = this.config.size === 'compact';
    this._date = '';
    this._selected=solarDay(new Date());this._period='day';this._view=[0,24];this._visible=[true,true,true];this._forecastRange=8;
    this._render();
  }
  set hass(hass) {
    const previous = this._hass;
    this._hass = hass;
    if(!this.hasAttribute('embedded'))this._dark=!!hass.themes?.darkMode;
    if (!this._root) return;
    const today=solarDay(new Date(),this._timeZone());
    if(!previous)this._selected=today;
    if (this._date !== today || (!this._loading && (!this._lastFetch || Date.now() - this._lastFetch > 300000))) {
      this._date = today;
      this._fetch();
    }
    if (!previous || previous.themes?.darkMode!==hass.themes?.darkMode || previous.language!==hass.language || previous.locale?.language!==hass.locale?.language || [this.config.forecast_entity, this.config.day_forecast_entity, this.config.diagnostic_entity].some(id => previous.states[id] !== hass.states[id])) this._render();
  }
  _timeZone(){
    return this.config?.time_zone||this._hass?.states?.[this.config?.day_forecast_entity]?.attributes?.site_configuration?.time_zone||this._hass?.config?.time_zone||Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
  }
  _chooseLanguage(value){
    this._chosenLanguage=value;
    try{localStorage.setItem('solar-yield-language',value);}catch{}
    this._render();
    this.dispatchEvent(new CustomEvent('solar-language-changed',{bubbles:true,composed:true}));
  }
  _languageChoice(){
    if(this._chosenLanguage)return this._chosenLanguage;
    try{return localStorage.getItem('solar-yield-language')||this.config.language||'auto';}catch{return this.config.language||'auto';}
  }
  _language(){return solarLanguage(this._hass,this._languageChoice());}
  async _fetch() {
    if (!this._hass || this._period!=='day') return;
    const request=(this._request||0)+1;this._request=request;
    this._loading = true;
    this._lastFetch = Date.now();
    try {
      const tz=this._timeZone();
      const end = new Date(Math.min(Date.now(),solarMidnight(solarShift(this._selected,1),tz)));
      const start = new Date(solarMidnight(solarShift(this._selected,-1),tz));
      this._historyEnd=end.getTime();
      const historyPromise=start<end ? this._hass.callApi('GET',
        'history/period/' + encodeURIComponent(start.toISOString()) +
        '?filter_entity_id=' + encodeURIComponent(this.config.pv_entity) +
        '&end_time=' + encodeURIComponent(end.toISOString()) + '&minimal_response') : Promise.resolve([]);
      const profilePromise=this._hass.callApi('GET','solar_yield_forecast/profile/'+encodeURIComponent(this._selected));
      const [historyResult,profileResult] = await Promise.allSettled([historyPromise,profilePromise]);
      if(request!==this._request)return;
      const errors=[];
      if(historyResult.status==='fulfilled'){
        const rows=historyResult.value;
        this._history = Array.isArray(rows) ? (rows[0] || []) : [];
      }else errors.push(historyResult.reason);
      if(profileResult.status==='fulfilled'){
        const profile=profileResult.value;
        this._forecast = Array.isArray(profile?.points) ? profile.points : [];
        this._original = profile?.original || null;
        this._snapshots = profile?.snapshots || {};
        this._archivedPower = profile?.actual_points || [];
      }else errors.push(profileResult.reason);
      this._error=errors.length ? errors.map(e=>e?.message||e?.body?.message||String(e)).join(' · ') : null;
    } catch (e) {
      if(request!==this._request)return;
      this._error = e?.message || e?.body?.message || (typeof e === 'string' ? e : 'Не удалось обновить историю. Повторная попытка через 5 минут.');
      this._history = this._history || [];
    }
    this._loading = false;
    this._render();
  }
  _svg() {
    const tz=this._timeZone();
    const f=new Intl.DateTimeFormat('en-GB',{timeZone:tz,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
    const dayFmt=new Intl.DateTimeFormat('en-CA',{timeZone:tz,year:'numeric',month:'2-digit',day:'2-digit'});
    const today=this._selected;
    const yesterday=solarShift(today,-1);
    const unit=(this._hass?.states?.[this.config.pv_entity]?.attributes?.unit_of_measurement||'W').toLowerCase();
    const power=new Map((this._archivedPower||[]).filter(solarPowerPoint).map(p=>[Date.parse(p.time),Number(p.power_w)]));
    for(const p of solarQuarterHours(this._history||[],unit,this._historyEnd||Date.now())){
      power.set(p.time,p.power_w);
    }
    const localPoint=(time, watts)=>{
      const d=new Date(time),[hour,minute]=f.format(d).split(':').map(Number);
      return [hour+minute/60+d.getSeconds()/3600,watts];
    };
    const actual=[[],[]];
    for(const [time,watts] of power){
      const day=dayFmt.format(new Date(time));
      if(day===today||day===yesterday)actual[day===today?1:0].push(localPoint(time,watts));
    }
    this._measuredPower=power;
    const toSeries=points=>points.filter(solarPowerPoint)
      .filter(p=>dayFmt.format(new Date(p.time))===today)
      .map(p=>localPoint(Date.parse(p.time),Number(p.power_w)))
      .sort((a,b)=>a[0]-b[0]);
    const dayState=this._hass?.states?.[this.config.day_forecast_entity];
    const expired=dayState?.state==='unavailable'&&dayState?.attributes?.weather_status==='stale';
    const liveDay=today>=solarDay(new Date(),tz);
    const points=expired||!liveDay?[]:(this._forecast ?? [...(this._hass?.states?.[this.config.forecast_entity]?.attributes?.points||[]),...(this._hass?.states?.[this.config.forecast_entity.replace(/today$/, 'tomorrow')]?.attributes?.points||[])]);
    const series=[...actual,toSeries(points)].map((line,i)=>this._visible[i]?line.sort((a,b)=>a[0]-b[0]):[]);
    this._originalSeries=this._savedForecasts().flatMap(([kind,snapshot])=>{
      const line=toSeries(snapshot.points||[]);
      return line.length?[[kind,line]]:[];
    });
    this._series=series;
    const visibleOriginals=this._hideOriginal?[]:this._originalSeries;
    const max=Math.max(1000,...series.flat().map(p=>p[1]),...visibleOriginals.flatMap(([,line])=>line.map(p=>p[1])))*1.08;
    const W=Math.max(240,solarPlotWidth(this)),H=this.config?.size==='compact'?260:350,l=52,r=26,t=28,b=40;
    this._plotGeometry={W,H,l,r,t,b};
    const [lo,hi]=this._view;
    const xx=x=>l+(W-l-r)*(x-lo)/(hi-lo);
    const yy=y=>t+(H-t-b)*(1-y/max);
    let svg='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Мощность вчера, сегодня и прогноз">';
    for(let i=0;i<=4;i++){
      const y=max*i/4,py=yy(y);
      svg+='<line x1="'+l+'" x2="'+(W-r)+'" y1="'+py+'" y2="'+py+'" stroke="currentColor" opacity=".16" stroke-dasharray="3 4"/>';
      svg+='<text x="'+(l-8)+'" y="'+(py+4)+'" text-anchor="end" fill="currentColor" font-size="13">'+(y/1000).toFixed(1)+'</text>';
    }
    svg+='<text x="'+l+'" y="14" fill="currentColor" font-size="12">кВт</text>';
    for(let h=lo;h<=hi+.001;h+=(hi-lo)/(W<540?4:8))svg+='<text x="'+xx(h)+'" y="'+(H-14)+'" text-anchor="middle" fill="currentColor" font-size="13">'+solarTimeLabel(h)+'</text>';
    svg+='<defs><linearGradient id="solar-area" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#5384ff" stop-opacity=".30"/><stop offset="1" stop-color="#5384ff" stop-opacity=".025"/></linearGradient><clipPath id="plot-clip"><rect x="'+l+'" y="'+t+'" width="'+(W-l-r)+'" height="'+(H-t-b)+'"/></clipPath></defs><g clip-path="url(#plot-clip)">';
    const colors=['#8194ad','#3264db','#11977d'];
    series.forEach(line=>line.sort((a,b)=>a[0]-b[0]));
    if(this._visible[1] && actual[1].length)svg+='<path class="today-area" d="'+solarSmoothPath(actual[1],xx,yy,this.config.smooth!==false,0)+'" fill="url(#solar-area)" stroke="none"/>';
    series.forEach((line,i)=>{
      if(!line.length)return;
      if(i<2)for(let j=1;j<line.length;j++){
        const a=line[j-1],b=line[j],gap=b[0]-a[0];
        if(gap>.26&&gap<=1)svg+='<path class="history-gap" d="M'+xx(a[0])+','+yy(a[1])+' L'+xx(b[0])+','+yy(b[1])+'" fill="none" stroke="'+colors[i]+'" stroke-width="2" stroke-dasharray="4 5" opacity=".65"><title>Пропуск измерений — соединение для ориентира</title></path>';
      }
      const d=solarSmoothPath(line,xx,yy,this.config.smooth!==false);
      svg+='<path class="series-line" data-series="'+['yesterday','today','forecast'][i]+'" d="'+d+'" fill="none" stroke="'+colors[i]+'" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>';
    });
    for(const [kind,line] of visibleOriginals){
      const style=SOLAR_SNAPSHOTS[kind];
      svg+='<path class="original-line" data-kind="'+kind+'" d="'+solarSmoothPath(line,xx,yy,this.config.smooth!==false)+'" fill="none" stroke="'+style.color+'" stroke-width="2.5" stroke-dasharray="'+style.dash+'"><title>'+style.label+'</title></path>';
    }
    svg+='</g>';
    svg+='<line class="cursorline" x1="0" y1="'+t+'" x2="0" y2="'+(H-b)+'" stroke="currentColor" stroke-dasharray="4 4" opacity="0"/>';
    svg+='</svg>';
    return solarTranslate(svg,this._language());
  }
  _savedForecasts(){
    const snapshots={...this._snapshots};
    if(this._original?.kind && !snapshots[this._original.kind])snapshots[this._original.kind]=this._original;
    return Object.keys(SOLAR_SNAPSHOTS).filter(kind=>snapshots[kind]).map(kind=>[kind,snapshots[kind]]);
  }
  _forecastSummary(esc){
    const state=this._hass.states[this.config.day_forecast_entity];
    const actual=state?.attributes?.daily_actuals?.[this._selected];
    const today=solarDay(new Date(),this._timeZone());
    const current=this._selected===today && Number.isFinite(Number(state?.state))?state.state:null;
    const forecasts=this._savedForecasts();
    const fmt=v=>v!=null&&Number.isFinite(Number(v))?Number(v).toFixed(1):'—';
    const signed=v=>(v>0?'+':'')+fmt(v);
    const issued=new Intl.DateTimeFormat(this._language(),{dateStyle:'short',timeStyle:'short',timeZone:this._timeZone()});
    const items=forecasts.map(([kind,snapshot])=>{
      const delta=this._selected<today&&actual!=null&&snapshot.kwh!=null?actual-snapshot.kwh:null;
      const date=Date.parse(snapshot.recorded_at);
      const difference=delta===null?'':`<span>Факт − прогноз <bdi>${signed(delta)} кВт·ч${actual>0?' / '+signed(100*delta/actual)+'%':''}</bdi></span>`;
      return `<div class="yield-kpi fixed-kpi ${kind}"><div class="kpi-top">${SOLAR_SNAPSHOTS[kind].label}${solarIcon(kind==='morning'?'sunrise':'clock')}</div><b>${fmt(snapshot.kwh)} <small>кВт·ч</small></b><time${Number.isFinite(date)?' datetime="'+new Date(date).toISOString()+'"':''}>${Number.isFinite(date)?esc(issued.format(date)):'—'}</time>${difference}</div>`;
    });
    return `<div class="summary yield-summary">
      <div class="yield-kpi actual-kpi"><div class="kpi-top">Выработка${solarIcon('sun')}</div><b>${fmt(actual)} <small>кВт·ч</small></b><span>${actual==null?'—':'По счётчику'}</span></div>
      ${current!==null?'<div class="yield-kpi live-estimate"><div class="kpi-top">Текущий пересчёт'+solarIcon('curve')+'</div><b>'+fmt(current)+' <small>кВт·ч</small></b><span>Оценка за день</span></div>':''}
      ${items.join('')}</div><div class="snapshot-info">${items.length?(this._selected<today?'Разница в процентах рассчитана от факта.':''):'Нет сохранённого первоначального прогноза. Исторический пересчёт не заменяет исходный прогноз.'}</div>`;
  }
  _hourlyComparison(){
    const tz=this._timeZone();
    const start=solarMidnight(this._selected,tz);
    const end=solarMidnight(solarShift(this._selected,1),tz);
    const forecasts=this._savedForecasts().map(([kind,snapshot])=>[
      kind,new Map((snapshot.points||[]).filter(solarPowerPoint).map(p=>[Date.parse(p.time),Number(p.power_w)])),
    ]);
    if(!this._measuredPower?.size&&!forecasts.length)return '';
    const hourLabel=new Intl.DateTimeFormat(this._language(),{timeZone:tz,hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZoneName:'short'});
    const fmt=v=>v==null?'—':(v>0?'+':'')+v.toFixed(2);
    let count=0,energy=0;
    const rows=[];
    for(let hour=start;hour<end;hour+=3600000){
      const times=[0,1,2,3].map(i=>hour+450000+i*900000);
      const actual=times.map(t=>this._measuredPower?.get(t));
      const cohorts=forecasts.map(([,points])=>times.map(t=>points.get(t)));
      const measured=actual.filter(v=>v!==undefined);
      count+=measured.length;
      energy+=measured.reduce((a,b)=>a+b,0)/4000;
      if(![actual,...cohorts].some(line=>line.some(v=>v>0)))continue;
      const total=measured.length===4?measured.reduce((a,b)=>a+b,0)/4000:null;
      const difference=cohorts.map(line=>total!==null&&line.every(v=>v!==undefined)?total-line.reduce((a,b)=>a+b,0)/4000:null);
      rows.push(`<tr><th scope="row">${hourLabel.format(hour)}</th><td>${total?.toFixed(2)??'—'}</td>${difference.map(v=>'<td><bdi>'+fmt(v)+'</bdi></td>').join('')}</tr>`);
    }
    return `<details class="chart-help hourly-comparison"><summary>Отклонения по часам</summary>
      <p>Интеграл мощности · ${count?energy.toFixed(2)+' кВт·ч':'—'} · Интервалов мощности с данными · ${count}/${(end-start)/900000}</p>
      <p>Отклонения доступны за часы с четырьмя общими 15-минутными интервалами.</p>
      ${rows.length?'<div class="hourly-scroll"><table><thead><tr><th>Локальное время</th><th>Факт · кВт·ч</th>'+forecasts.map(([kind])=>'<th>'+SOLAR_SNAPSHOTS[kind].label+'<br>Факт − прогноз · кВт·ч</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>':''}</details>`;
  }
  _accuracy(esc){
    const attrs=this._hass.states[this.config.day_forecast_entity]?.attributes||{};
    const days=this._accuracyDays??7,kind=this._cohort||'day_ahead';
    const today=solarDay(new Date(),this._timeZone()),start=solarShift(today,-days);
    const all=(attrs.forecast_ledger_history||[]).filter(r=>r.completed&&['morning','day_ahead'].includes(r.kind));
    const rows=all.filter(r=>r.kind===kind&&r.date>=start&&r.date<today).reverse();
    if(!all.length)return '<section class="accuracy-empty"><h3>Точность первоначального прогноза</h3><p>Пока нет завершённых дней для сравнения.</p><p class="small">Данные появятся после завершения дня с заранее сохранённым прогнозом.</p></section>';
    const summary=attrs.forecast_ledger_summary?.[kind+'_'+days]||{};
    const fmt=v=>v!=null&&Number.isFinite(Number(v))?Number(v).toFixed(1):'—';
    const controls='<div class="accuracy-controls"><div role="group" aria-label="Интервал">'+[7,30].map(n=>'<button data-accuracy-days="'+n+'" aria-pressed="'+(n===days)+'">'+n+' дней</button>').join('')+'</div><div role="group" aria-label="Прогноз">'+[['day_ahead','Накануне'],['morning','Утром']].map(([k,label])=>'<button data-cohort="'+k+'" aria-pressed="'+(kind===k)+'">'+label+'</button>').join('')+'</div></div>';
    const table=rows.length?'<p>Ошибка: <b>'+fmt(summary.wape_percent)+'%</b> · Смещение: '+(summary.bias_percent>0?'+':'')+fmt(summary.bias_percent)+'% · Дней: '+(summary.samples||0)+'</p><div class="data-table"><table><thead><tr><th>Дата</th><th>Прогноз</th><th>Факт</th><th>Факт − прогноз</th></tr></thead><tbody>'+rows.map(r=>'<tr><td><button data-open-day="'+esc(r.date)+'">'+esc(r.date)+'</button></td><td>'+fmt(r.kwh)+'</td><td>'+fmt(r.actual_kwh)+'</td><td>'+fmt(r.deviation_kwh)+' кВт·ч / '+fmt(r.deviation_percent)+'%</td></tr>').join('')+'</tbody></table></div>':'<p class="accuracy-empty">Нет данных за выбранный период.</p><p class="small">Выберите другой период или время составления прогноза.</p>';
    return '<section><h3>Точность первоначального прогноза</h3>'+controls+table+'<details class="chart-help"><summary>Как читать показатели</summary><p>Ошибка — сумма абсолютных отклонений, делённая на суммарную фактическую выработку.</p><p>Смещение учитывает знак разницы между прогнозом и фактом. Положительное смещение означает завышенный прогноз.</p><p>Сравниваются только завершённые дни с известным итогом.</p><p>Обновление модели не меняет сохранённые прогнозы.</p></details></section>';
  }
  _render(){
    if(!this._root||!this._hass||this._touching)return;
    this._renderedWidth=Math.round(this.getBoundingClientRect().width);
    const todayForecast=this._hass.states[this.config.day_forecast_entity];
    const diagnostics=this._hass.states[this.config.diagnostic_entity]?.attributes;
    const weatherDetails=todayForecast?.attributes?.weather_status?todayForecast.attributes:diagnostics;
    const weatherStatus=weatherDetails?.weather_status;
    const weatherUpdated=weatherDetails?.forecast_updated_at;
    const allDays=todayForecast?.state==='unavailable'&&weatherStatus==='stale'?[]:(todayForecast?.attributes?.daily_forecast||[]);
    const days=allDays.slice(0,this._forecastRange||8);
    const max=Math.max(1,...days.map(d=>Number(d.kwh)||0));
    const esc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[c]));
    const scroll=[];
    for(let el=this;el;el=el.parentElement||el.getRootNode()?.host){scroll.push([el,el.scrollLeft,el.scrollTop]);}
    const template=document.createElement('template');
    template.innerHTML=`
      <style>${SOLAR_UI}
:host{display:block;min-width:0;width:100%}
:host([hidden]){display:none}
:host([expanded]){position:fixed;inset:0;z-index:1000;height:100dvh;overflow:auto;background:var(--card-background-color,#fff)}
ha-card.syf{display:block;container-type:inline-size;border:0;box-shadow:none;border-radius:0;padding:16px}
:host([embedded]) ha-card.syf{padding:0}
:host([expanded]) ha-card.syf{padding:max(14px,env(safe-area-inset-top)) max(14px,env(safe-area-inset-right)) max(14px,env(safe-area-inset-bottom)) max(14px,env(safe-area-inset-left));min-height:100%}
:host([embedded]) :is(.language-bar,.standalone-title){display:none}
.language-bar,.forecast-head,.accuracy-controls,.tools,.date-nav,.legend,.periods,.forecast-range,.accuracy-controls>div,.chart-title,.filter-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.language-bar{font-size:13px;color:var(--mut);margin-bottom:14px}
.standalone-title{font-size:22px;margin-bottom:18px}
.filter-row,.chart-title,.forecast-head{justify-content:space-between}
.filter-row{margin-bottom:var(--space);gap:12px}
.periods,.forecast-range,.accuracy-controls>div{gap:3px;padding:3px;border:1px solid var(--line);background:var(--soft);border-radius:13px}
.periods button,.forecast-range button,.accuracy-controls button{background:transparent;border:1px solid transparent;font-size:14px;padding:7px 13px;color:var(--mut)}
:is(.periods,.forecast-range,.accuracy-controls) button[aria-pressed=true]{background:var(--card);color:var(--a);box-shadow:0 1px 4px #0e295318;border-color:var(--line);font-weight:650}
.date-nav{flex-wrap:nowrap;gap:0;border:1px solid var(--line);border-radius:11px;background:var(--card);max-width:100%}
.date-nav :is(input,button){padding:4px;border:0;background:none;display:grid;place-items:center}
.date-nav input{text-align:center;min-width:0;width:156px;font-size:15px;font-weight:600}
.date-nav:dir(rtl) svg{transform:scaleX(-1)}
.tools label{max-width:100%}
.tools label input,.history-mode{margin-inline-start:6px}
.panel-tools{justify-content:end}
.yield-summary{grid-template-columns:repeat(auto-fit,minmax(min(196px,100%),1fr));margin-bottom:var(--space)}
.yield-kpi b{direction:ltr}
.yield-kpi time{direction:ltr;align-self:flex-start}
.live-estimate{--tone:var(--good)}
.fixed-kpi{--tone:#8952c1}.fixed-kpi.morning{--tone:#0b819e}
.snapshot-info{color:var(--mut);font-size:13px}
.chart-surface{padding:0;overflow:visible}
.chart-title{padding:14px 20px 0}
.chart-title .tools button{color:var(--mut);padding:6px;display:grid;place-items:center;border:0}
.chart-wrap{position:relative;margin:14px 15px 0;touch-action:pan-y}
.chart-wrap.zoomed{touch-action:none}
.chart-wrap>svg{display:block;width:100%;height:auto;color:var(--mut);direction:ltr}
.chart-wrap>svg text{font-weight:450}
.series-line[data-series=yesterday]{stroke-width:2;stroke-dasharray:5 5}
.series-line[data-series=today]{stroke-width:3}
.original-line{stroke-width:1.8}
.chart-tooltip{position:absolute;display:none;white-space:normal}
.chart-tooltip svg{width:10px;height:10px}
.legend{font-size:14px;padding:0 16px 12px;justify-content:center;gap:4px 12px}
.legend button{display:flex;align-items:center;text-align:start;gap:8px;padding:6px 8px;border:0;color:var(--ink);font-weight:500}
.legend button[aria-pressed=false]{color:var(--mut);text-decoration:line-through}
.toggle{background:var(--series);height:10px;width:10px;border-radius:50%;flex:none}
[aria-pressed=false] .toggle{background:transparent;box-shadow:inset 0 0 0 2px var(--mut)}
.forecast-block,.chart-help,section,.weather-warning,.empty,.status-load{margin-top:var(--space)}
.chart-help{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:5px 16px}
.chart-surface>.chart-help{border:0;border-top:1px solid var(--line);border-radius:0 0 var(--radius) var(--radius);margin:0}
section .chart-help{border:0;padding:0}
.weather-warning{color:var(--ink);background:var(--soft);border-inline-start:4px solid var(--gold);padding:14px 18px}
.empty,.accuracy-empty,.small{color:var(--mut)}
.unit{font-size:13px;letter-spacing:0;font-weight:500;color:var(--mut)}
.bars{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:14px;align-items:end;margin-top:18px}
.day{border-radius:10px;display:flex;align-items:center;justify-content:flex-end;flex-direction:column;font-size:13px;gap:8px;height:164px;padding-bottom:4px}
.day>span{color:var(--mut)}
.day b{font-size:14px;font-weight:600}
.bar{width:66%;max-width:58px;background:linear-gradient(#20ab93,#11977d);border-radius:6px 6px 2px 2px;min-height:2px}
.ensemble .bar{background:repeating-linear-gradient(135deg,#11977d 0 5px,#85ccbe 5px 9px)}
.accuracy-controls{gap:12px;margin:14px 0}
.period-comparison{line-height:1.65;padding:14px;background:var(--t);border-radius:10px;margin:12px 0}
.dense-chart{max-height:378px;overflow:auto;display:grid;gap:7px;margin-top:8px;padding:2px}
.dense-chart button{display:grid;grid-template-columns:84px minmax(0,1fr);gap:8px;padding:9px;background:var(--soft);border:0;text-align:start;font-size:13px;align-items:center}
.dense-chart .series{display:grid;gap:5px}
.dense-chart .series span{display:flex;align-items:center;gap:7px}
.dense-chart i{height:6px;border-radius:3px;flex-shrink:1}
.dense-chart bdi{font-weight:500}
@container(max-width:930px){
 .filter-row{gap:10px}.periods{flex-basis:100%}.periods button{flex:1;padding-inline:7px}
 .yield-summary:has(>:nth-child(4)){grid-template-columns:repeat(2,minmax(0,1fr))}
}
@container(max-width:690px){
 .bars{grid-template-columns:repeat(4,minmax(0,1fr));gap:12px 6px}
 .forecast-head{align-items:start}
 .yield-summary:not(:has(>:only-child)){grid-template-columns:repeat(2,minmax(0,1fr))}
 .yield-kpi .kpi-top{font-size:13px}
 .yield-kpi{padding:12px}
 .periods{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
 .tools label{display:grid;gap:6px}
 .tools label input,.history-mode{margin:0}
 .chart-title{padding:10px 12px 0}
 .legend{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;padding:0 8px 10px}
 .legend button{font-size:13px;padding:5px}
 .chart-wrap{margin:12px 8px 0}
 .installed-version{flex-basis:100%}
 .date-nav{flex:1}.date-nav input{flex:1;width:96px;font-size:16px}
 .panel-tools{flex:1 0 100%;justify-content:space-between}
 .data-table td button{padding:6px}
}
@container(max-width:365px){
 .yield-kpi .kpi-top svg{display:none}
 .yield-kpi>b{font-size:22px}
 .yield-kpi b small{font-size:12px}
 .yield-summary{gap:8px}
 .periods button{font-size:13px;padding-inline:3px}
 .date-nav button{min-width:44px}
 .panel-tools{gap:6px}
 .panel-tools .now{padding:6px;font-size:13px}
 .chart-title h3{font-size:15px}
 .chart-title .tools{gap:0}
 .chart-title{gap:4px}
}
@container(max-width:285px){
 .periods,.bars{grid-template-columns:repeat(2,minmax(0,1fr))}
 .panel-tools{display:grid;grid-template-columns:1fr;width:100%}
 .yield-summary:not(:has(>:only-child)){grid-template-columns:1fr}
 .day{min-width:0}
}
      </style><ha-card class="syf ${this._dark?'dark':''}" lang="${this._language()}" dir="${this._language()==='he'?'rtl':'ltr'}"><div class="language-bar"><span class="installed-version" style="margin-inline-end:auto">Версия интеграции: ${esc(todayForecast?.attributes?.integration_version||diagnostics?.integration_version||'—')}</span><label for="solar-language">Язык</label><select id="solar-language" class="language-picker" aria-label="Язык">${[['auto','Авто'],['ru','Русский'],['en','English'],['he','עברית']].map(([k,label])=>'<option value="'+k+'" '+(this._languageChoice()===k?'selected':'')+'>'+label+'</option>').join('')}</select></div><h3 class="standalone-title" ${this.config.title!=='Солнечные панели'?'data-user-title':''}>${esc(this.config.title)}</h3>
      <div class="filter-row"><div class="periods">${[['day','День'],['week','Неделя'],['month','Месяц'],['year','Год'],['range','Интервал'],['all','Всё время']].map(([key,label])=>`<button data-period="${key}" aria-pressed="${this._period===key}">${label}</button>`).join('')}</div>
      <div class="tools panel-tools"><div class="date-nav"><button data-step="-1" aria-label="Предыдущий период" ${['all','range'].includes(this._period)?'disabled':''}>${solarIcon('back')}</button><input aria-label="Выбрать дату" type="date" value="${this._selected}"><button data-step="1" aria-label="Следующий период" ${['all','range'].includes(this._period)?'disabled':''}>${solarIcon('next')}</button></div><button class="now">Сегодня</button></div></div>
      ${this._period==='range'?'<div class="tools"><label>С <input class="range-start" type="date" value="'+(this._rangeStart||solarShift(this._selected,-29))+'"></label><label>По <input class="range-end" type="date" value="'+(this._rangeEnd||this._selected)+'"></label></div>':''}
      ${this._period!=='day'?'<div class="tools"><label>Прогноз <select class="history-mode">'+[['best','Зафиксированный'],['day_ahead','Накануне'],['morning','Утром']].map(([k,label])=>'<option value="'+k+'" '+((this._historyMode||'best')===k?'selected':'')+'>'+label+'</option>').join('')+'</select></label></div>':''}
      ${this._period==='day'?this._forecastSummary(esc):''}
      <div class="surface chart-surface">
      <div class="chart-title"><h3>${this._period==='day'?'Мощность станции':'За период'}</h3>
      <div class="tools"><button class="reset" title="Сбросить Zoom" aria-label="Сбросить Zoom">${solarIcon('reset')}</button><button class="expand" aria-label="${this.hasAttribute('expanded')?'Свернуть':'Развернуть график'}">${solarIcon(this.hasAttribute('expanded')?'shrink':'expand')}</button></div></div>
      <div class="chart-wrap ${this._view[1]-this._view[0]<24?'zoomed':''}">${this._period==='day'?this._svg():this._energySvg()}<div class="chart-tooltip"></div></div>
      <div class="legend">${['Предыдущий день','PV · факт',this._period==='day'?'Текущий пересчёт':'Прогноз'].map((label,i)=>`<button ${i===0&&this._period!=='day'?'hidden':''} data-toggle="${i}" aria-pressed="${this._visible[i]}" style="--series:${['#8194ad','#3264db','#11977d'][i]}"><span class="toggle"></span>${label}</button>`).join('')}<button class="original-toggle" aria-pressed="${!this._hideOriginal}" style="--series:#a855f7"><span class="toggle"></span>Фиксированный прогноз</button></div>
      ${this._period==='day'?this._hourlyComparison():''}</div>
      ${this._period==='day'&&!this._series.some(x=>x.length)&&(this._hideOriginal||!this._originalSeries?.length)?'<div class="empty">Нет данных за выбранную дату</div>':''}
      ${['stale','unavailable'].includes(weatherStatus)?'<div class="weather-warning" role="status" >Не удалось обновить погоду: '+esc(weatherDetails?.last_refresh_error?.message||'причина не указана')+'. '+(weatherStatus==='unavailable'?'':todayForecast?.state==='unavailable'?'Срок действия предыдущего прогноза истёк.':'Показан предыдущий прогноз — данные устарели.')+' Последняя загрузка: '+esc(weatherUpdated||'—')+'</div>':''}
      ${this._loading?'<div class="small">Загрузка истории…</div>':''}
      <div class="surface forecast-block"><div class="forecast-head"><h3 class="more">Прогноз выработки на ${this._forecastRange===30?'30':'8'} дней <span class="unit">· кВт·ч</span></h3><div class="forecast-range"><button data-forecast-range="8" aria-pressed="${this._forecastRange!==30}">8 дней</button><button data-forecast-range="30" aria-pressed="${this._forecastRange===30}">Месяц</button></div></div>
      <div class="bars ${this._forecastRange===30?'month':''}">${days.map(d=>`<div role="button" tabindex="0" data-open-day="${esc(d.date)}" class="day ${d.source==='ensemble'?'ensemble':''}" title="${d.source==='ensemble'?'Дальний ансамблевый прогноз — точность ниже':'Основной прогноз погоды'}"><b>${esc(d.kwh)} </b><div class="bar" style="height:${Math.max(2,100*(Number(d.kwh)||0)/max)}px"></div><span>${esc((d.date||'').slice(5))}</span></div>`).join('')}</div>
      ${!days.length?'<p class="empty">Нет доступного прогноза</p>':''}
      </div>
      ${this._accuracy(esc)}
      <details class="chart-help"><summary>Помощь по графику</summary><p>На графике дня сохранённые прогнозы подписаны временем выпуска. Почасовое сравнение учитывает только интервалы с данными.</p><p>Разведите два пальца для увеличения. Перемещайте увеличенный график пальцем. Двойное нажатие сбрасывает масштаб.</p><p>Мощность усредняется за 15 минут. Короткие пропуски до 10 минут восстанавливаются между соседними измерениями; более длинные остаются пустыми.</p><p>Полосатые столбцы — дальний прогноз с меньшей точностью.</p></details>
      ${this._error?'<p class="small">История: '+esc(this._error)+'</p>':''}
      </ha-card>`;
    solarTranslateDOM(template.content,this._language());
    for(const table of template.content.querySelectorAll('table')){
      const labels=[...table.tHead.rows[0].cells].map(cell=>cell.textContent);
      for(const row of table.tBodies[0].rows){
        [...row.cells].forEach((cell,i)=>cell.dataset.label=labels[i]);
      }
    }
    solarPatch(this._root,template.content);
    for(const [el,x,y] of scroll){el.scrollLeft=x;el.scrollTop=y;}
    this._bindControls();
    const wrapper=this._root.querySelector('.chart-wrap'), svg=wrapper?.querySelector('svg');
    const tip=wrapper?.querySelector('.chart-tooltip'), guide=wrapper?.querySelector('.cursorline');
    if(svg && tip && this._period==='day'){
      this._bindZoom(wrapper);
      const move=ev=>{
        if(this._touching)return;
        const rect=svg.getBoundingClientRect();
        const g=this._plotGeometry||{W:850,l:55,r:16};
        const px=Math.max(g.l,Math.min(g.W-g.r,(ev.clientX-rect.left)*g.W/rect.width));
        const hour=Math.min(23.875,Math.floor((this._view[0]+(px-g.l)/(g.W-g.l-g.r)*(this._view[1]-this._view[0]))*4)/4+0.125);
        const near=(line)=>{
          if(!line?.length)return null;
          let p=line.reduce((a,b)=>Math.abs(a[0]-hour)<Math.abs(b[0]-hour)?a:b);
          return Math.abs(p[0]-hour)<=0.126?p[1]:null;
        };
        const values=(this._series||[]).map(near);
        const fixed=this._hideOriginal?[]:this._originalSeries.map(([kind,line])=>[kind,near(line)]);
        if(values.every(v=>v===null)&&fixed.every(([,watts])=>watts===null)){tip.style.display='none';if(guide)guide.setAttribute('opacity','0');return;}
        const timeHour=Math.floor(hour),timeMin=Math.floor((hour-timeHour)*4)*15;
        tip.innerHTML='<b>'+String((timeHour+Math.floor(timeMin/60))%24).padStart(2,'0')+':'+String(timeMin%60).padStart(2,'0')+'</b><div><span aria-hidden="true" style="color:#8194ad"><svg class="ui-icon" aria-hidden="true"><circle cx="5" cy="5" r="4" fill="currentColor"/></svg></span> Предыдущий день: '+(values[0]===null?'—':(values[0]/1000).toFixed(2)+' кВт')+'</div><div><span aria-hidden="true" style="color:#3264db"><svg class="ui-icon" aria-hidden="true"><circle cx="5" cy="5" r="4" fill="currentColor"/></svg></span> PV (факт): '+(values[1]===null?'—':(values[1]/1000).toFixed(2)+' кВт')+'</div><div><span aria-hidden="true" style="color:#11977d"><svg class="ui-icon" aria-hidden="true"><circle cx="5" cy="5" r="4" fill="currentColor"/></svg></span> Текущий пересчёт: '+(values[2]===null?'—':(values[2]/1000).toFixed(2)+' кВт')+'</div>';
        if(values[1]!==null) tip.innerHTML+='<div>Энергия за 15 мин: '+(values[1]/4000).toFixed(3)+' кВт·ч</div>';
        for(const [kind,watts] of fixed){
          const style=SOLAR_SNAPSHOTS[kind];
          if(watts!==null)tip.innerHTML+='<div><span aria-hidden="true" style="color:'+style.color+'"><svg class="ui-icon" aria-hidden="true"><circle cx="5" cy="5" r="4" fill="currentColor"/></svg></span> '+style.label+' · '+(watts/1000).toFixed(2)+' кВт</div>';
        }
        solarTranslateDOM(tip,this._language());
        tip.style.display='block';
        tip.style.left=Math.max(0,Math.min(rect.width-tip.offsetWidth,(ev.clientX-rect.left)+12))+'px';
        tip.style.top='8px';
        if(guide){guide.setAttribute('x1',px);guide.setAttribute('x2',px);guide.setAttribute('opacity','0.5');}
      };
      svg.addEventListener('pointermove',move);
      svg.addEventListener('pointerdown',move);
      svg.addEventListener('pointerleave',()=>{tip.style.display='none';if(guide)guide.setAttribute('opacity','0');});
    }
  }
  _select(day, period=this._period){
    if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||!Number.isFinite(Date.parse(day)))return;
    this._selected=day;this._period=period;this._view=[0,24];this._history=[];this._forecast=null;this._original=null;this._snapshots={};this._archivedPower=[];this._error=null;
    this._request=(this._request||0)+1;this._loading=false;
    this._fetch();this._render();
  }
  _bindControls(){
    this._root.querySelectorAll('[data-open-day]').forEach(el=>{const open=()=>this._select(el.dataset.openDay,'day');el.onclick=open;el.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();open();}};});
    const picker=this._root.querySelector('.language-picker');
    if(picker)picker.onchange=ev=>this._chooseLanguage(ev.target.value);
    this._root.querySelectorAll('[data-period]').forEach(el=>el.onclick=()=>this._select(this._selected,el.dataset.period));
    this._root.querySelectorAll('[data-step]').forEach(el=>el.onclick=()=>this._select(solarShift(this._selected,Number(el.dataset.step)*(this._period==='week'?7:1),this._period)));
    this._root.querySelector('input[type=date]').onchange=ev=>this._select(ev.target.value);
    for(const field of ['start','end']){
      const input=this._root.querySelector('.range-'+field);
      if(input)input.onchange=ev=>{if(/^\d{4}-\d{2}-\d{2}$/.test(ev.target.value)){this[field==='start'?'_rangeStart':'_rangeEnd']=ev.target.value;this._render();}};
    }
    const historyMode=this._root.querySelector('.history-mode');
    if(historyMode)historyMode.onchange=ev=>{this._historyMode=ev.target.value;this._render();};
    this._root.querySelector('.now').onclick=()=>this._select(solarDay(new Date(),this._timeZone()));
    this._root.querySelector('.reset').onclick=()=>{this._view=[0,24];this._render();};
    const originalToggle=this._root.querySelector('.original-toggle');
    if(originalToggle)originalToggle.onclick=()=>{this._hideOriginal=!this._hideOriginal;this._render();};
    this._root.querySelectorAll('[data-accuracy-days]').forEach(el=>el.onclick=()=>{this._accuracyDays=Number(el.dataset.accuracyDays);this._render();});
    this._root.querySelectorAll('[data-cohort]').forEach(el=>el.onclick=()=>{this._cohort=el.dataset.cohort;this._render();});
    this._root.querySelector('.expand').onclick=()=>{this.toggleAttribute('expanded');this._render();};
    this._root.querySelectorAll('[data-toggle]').forEach(el=>el.onclick=()=>{const i=Number(el.dataset.toggle);this._visible[i]=!this._visible[i];this._render();});
    this._root.querySelectorAll('[data-forecast-range]').forEach(el=>el.onclick=()=>{this._forecastRange=Number(el.dataset.forecastRange);this._render();});
    this._root.querySelectorAll('[data-date]').forEach(el=>{
      const open=()=>this._select(el.dataset.date,this._period==='year'||this._period==='all'?'month':'day');
      el.onclick=open;el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open();}};
    });
  }
  _energySvg(){
    const attrs=this._hass.states[this.config.day_forecast_entity]?.attributes||{};
    const actual=attrs.daily_actuals||{}, forecast=Object.fromEntries((attrs.daily_forecast||[]).map(d=>[d.date,d.kwh]));
    const originals=solarHistoricalDays(attrs,this._historyMode||'best');
    const today=solarDay(new Date(),this._timeZone());
    let start=this._selected,end;
    if(this._period==='week'){
      const weekday=new Date(start+'T12:00:00Z').getUTCDay();start=solarShift(start,-((weekday+6)%7));end=solarShift(start,7);
    }else if(this._period==='month'){start=start.slice(0,7)+'-01';end=solarShift(start,1,'month');}
    else if(this._period==='year'){start=start.slice(0,4)+'-01-01';end=solarShift(start,1,'year');}
    else if(this._period==='range'){start=this._rangeStart||solarShift(this._selected,-29);end=solarShift(this._rangeEnd||this._selected,1);}
    else{start=Object.keys({...actual,...forecast,...originals}).sort()[0]||start;end=solarShift(Object.keys({...actual,...forecast,...originals}).sort().at(-1)||start,1);}
    if(start>=end)return '<div class="empty">Начало интервала должно быть не позже конца.</div>';
    if((Date.parse(end)-Date.parse(start))/86400000>3660)return '<div class="empty">Выберите интервал не больше 10 лет.</div>';
    const groups=new Map(),monthly=['year','all'].includes(this._period)||(Date.parse(end)-Date.parse(start))/86400000>62;
    let pairedActual=0,pairedForecast=0,pairedCount=0,lateCount=0;
    for(let day=start;day<end;day=solarShift(day,1)){
      const key=monthly?day.slice(0,7)+'-01':day;
      const g=groups.get(key)||{date:key,a:null,f:null,p:null,count:0,pc:0};
      if(actual[day]!=null&&Number.isFinite(Number(actual[day]))){g.a=(g.a??0)+Number(actual[day]);g.count++;}
      if(day>=today&&forecast[day]!=null&&Number.isFinite(Number(forecast[day])))g.f=(g.f??0)+Number(forecast[day]);
      const original=originals[day];
      if(original){
        g.p=(g.p??0)+Number(original.kwh);g.pc++;
        const valid=original.kind==='day_ahead'||original.kind==='morning';
        if(!valid)lateCount++;
        if(valid&&day<today&&actual[day]!=null&&Number.isFinite(Number(actual[day]))&&Number(actual[day])>=0){
          pairedActual+=Number(actual[day]);pairedForecast+=Number(original.kwh);pairedCount++;
        }
      }
      groups.set(key,g);
    }
    const rows=[...groups.values()],W=Math.max(240,solarPlotWidth(this)),H=300,l=46,r=12,b=50,t=26;
    const max=Math.max(1,...rows.flatMap(d=>[this._visible[1]?d.a:0,this._visible[2]?d.f:0,this._hideOriginal?0:d.p]))*1.1;
    const x=i=>l+(W-l-r)*(i+.5)/Math.max(1,rows.length),y=v=>H-b-(H-t-b)*v/max;
    const bw=Math.max(.5,Math.min(22,(W-l-r)/Math.max(1,rows.length)*.25));
    let svg=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Выработка за выбранный период"><text x="${l}" y="16" fill="currentColor" font-size="12">кВт·ч</text>`;
    for(let i=0;i<=4;i++)svg+=`<line x1="${l}" x2="${W-r}" y1="${y(max*i/4)}" y2="${y(max*i/4)}" stroke="currentColor" opacity=".12"/><text x="${l-6}" y="${y(max*i/4)+4}" text-anchor="end" fill="currentColor" font-size="11">${(max*i/4).toFixed(0)}</text>`;
    // When columns would be too narrow for touch, keep the same buckets and drill-down.
    const dense=(W-l-r-24)/rows.length<48;
    if(dense)svg='<div class="unit">кВт·ч</div><div class="dense-chart" role="group" aria-label="Выработка за выбранный период">';
    rows.forEach((d,i)=>{
      const label=`${d.date}: факт ${d.a===null?'нет данных':d.a.toFixed(1)+' кВт·ч'}, исторический прогноз ${d.p===null?'нет данных':d.p.toFixed(1)+' кВт·ч'}, текущий прогноз ${d.f===null?'нет данных':d.f.toFixed(1)+' кВт·ч'}; дней факта: ${d.count}, дней прогноза: ${d.pc}`;
      if(dense){
        const bars=[[this._visible[1],d.a,'#3264db'],[!this._hideOriginal,d.p,'#a855f7',true],[this._visible[2],d.f,'#11977d']]
          .filter(([visible,value])=>visible&&value!==null)
          .map(([,value,color,historical])=>`<span><i${historical?' data-historical="true"':''} style="background:${color};width:${Math.max(0,value/max*100)}%"></i><bdi>${value.toFixed(1)}</bdi></span>`).join('');
        svg+=`<button data-date="${d.date}" aria-label="${label}" title="${label}"><bdi>${monthly?d.date.slice(0,7):d.date}</bdi><span class="series">${bars||'—'}</span></button>`;
        return;
      }
      svg+=`<g data-date="${d.date}" tabindex="0" role="button" aria-label="${label}"><title>${label}</title><rect x="${x(i)-(W-l-r)/rows.length/2}" y="${t}" width="${(W-l-r)/rows.length}" height="${H-b-t}" fill="transparent"/>`;
      if(d.a!==null&&this._visible[1])svg+=`<rect x="${x(i)-1.5*bw}" y="${y(d.a)}" width="${bw}" height="${Math.max(0,H-b-y(d.a))}" rx="2" fill="#3264db"/>`;
      if(d.p!==null&&!this._hideOriginal)svg+=`<rect data-historical="true" x="${x(i)-.5*bw}" y="${y(d.p)}" width="${bw}" height="${Math.max(0,H-b-y(d.p))}" rx="2" fill="#a855f7"/>`;
      if(d.f!==null&&this._visible[2])svg+=`<rect x="${x(i)+.5*bw}" y="${y(d.f)}" width="${bw}" height="${Math.max(0,H-b-y(d.f))}" rx="2" fill="#11977d"/>`;
      if(i%Math.max(1,Math.ceil(rows.length/(W<540?7:14)))===0)svg+=`<text x="${x(i)}" y="${H-24}" text-anchor="middle" font-size="11" fill="currentColor">${monthly?d.date.slice(2,7):d.date.slice(8)}</text>`;
      svg+='</g>';
    });
    svg+=dense?'</div>':'</svg>';
    return `<div class="summary">${start} — ${solarShift(end,-1)}</div>${svg}<div class="period-comparison">Сравнение по совпадающим завершённым дням: ${pairedCount}. ${pairedCount?'Прогноз: '+pairedForecast.toFixed(1)+' кВт·ч · Факт: '+pairedActual.toFixed(1)+' кВт·ч · Факт − прогноз: '+(pairedActual-pairedForecast).toFixed(1)+' кВт·ч'+(pairedActual>0?' / '+(100*(pairedActual-pairedForecast)/pairedActual).toFixed(1)+'%':''):'Нет подходящих пар.'}</div><div class="small">Факт за доступные дни: ${rows.some(d=>d.a!==null)?rows.reduce((sum,d)=>sum+(d.a||0),0).toFixed(1)+' кВт·ч':'нет данных'}. Поздних запусков: ${lateCount} (вне сравнения). Пропуски не заменяются нулями. Неполный период не является полным итогом. Нажмите столбец для детализации.</div>`;
  }
  _bindZoom(wrapper){
    const fraction=clientX=>{
      const rect=wrapper.getBoundingClientRect(),g=this._plotGeometry;
      return Math.max(0,Math.min(1,((clientX-rect.left)*g.W/rect.width-g.l)/(g.W-g.l-g.r)));
    };
    const redraw=(lo,span)=>{
      span=Math.max(1,Math.min(24,span));lo=Math.max(0,Math.min(24-span,lo));this._view=[lo,lo+span];
      wrapper.classList.toggle('zoomed',span<24);
      // Keep the touch target and its listeners mounted for the entire gesture.
      const old=wrapper.querySelector('svg');
      const doc=new DOMParser().parseFromString(this._svg(),'image/svg+xml');
      // Patch descendants in place; Safari keeps delivering to the original target.
      solarPatch(old,doc.documentElement);
      wrapper.querySelector('.chart-tooltip').style.display='none';
    };
    let gesture;
    wrapper.addEventListener('touchstart',e=>{
      this._touching=true;
      const touches=[...e.touches];
      gesture={view:[...this._view],x:touches[0].clientX};
      if(touches.length===2){
        gesture.distance=Math.max(1,Math.hypot(touches[1].clientX-touches[0].clientX,touches[1].clientY-touches[0].clientY));
        gesture.center=fraction((touches[0].clientX+touches[1].clientX)/2);e.preventDefault();
      }
    },{passive:false});
    wrapper.addEventListener('touchmove',e=>{
      if(!gesture)return;
      const span=gesture.view[1]-gesture.view[0];
      if(e.touches.length===2&&gesture.distance){
        e.preventDefault();
        const next=Math.max(1,Math.min(24,span*gesture.distance/Math.max(1,Math.hypot(e.touches[1].clientX-e.touches[0].clientX,e.touches[1].clientY-e.touches[0].clientY))));
        redraw(gesture.view[0]+gesture.center*span-fraction((e.touches[0].clientX+e.touches[1].clientX)/2)*next,next);
      }else if(e.touches.length===1&&span<24){e.preventDefault();redraw(gesture.view[0]+(fraction(gesture.x)-fraction(e.touches[0].clientX))*span,span);}
    },{passive:false});
    const finish=e=>{
      if(!e.touches.length){gesture=null;this._touching=false;this._render();}
      else if(e.touches.length===1){gesture={view:[...this._view],x:e.touches[0].clientX};}
    };
    wrapper.addEventListener('touchend',finish);wrapper.addEventListener('touchcancel',()=>{gesture=null;this._touching=false;this._render();});
    wrapper.ondblclick=()=>{this._view=[0,24];this._render();};
    wrapper.addEventListener('wheel',e=>{
      if(!e.ctrlKey&&!e.metaKey)return;e.preventDefault();
      const span=this._view[1]-this._view[0],next=Math.max(1,Math.min(24,span*Math.exp(e.deltaY*.005))),f=fraction(e.clientX);
      redraw(this._view[0]+f*(span-next),next);
      clearTimeout(this._zoomTimer);this._zoomTimer=setTimeout(()=>this._render(),150);
    },{passive:false});
  }
  getGridOptions(){return this.config?.size === 'compact' ? {columns:6,rows:6,min_rows:4} : {columns:'full',rows:8,min_rows:5};}
  getCardSize(){return this.config?.size === 'compact' ? 5 : 8;}
}
if(!customElements.get('solar-comparison-card'))customElements.define('solar-comparison-card',SolarComparisonCard);
window.customCards=window.customCards||[];
if(!window.customCards.some(card=>card.type==='solar-comparison-card'))window.customCards.push({type:'solar-comparison-card',name:'Solar Comparison — широкий',description:'На всю ширину секции, три кривые и прогноз до 30 дней',preview:true,documentationURL:'https://github.com/EvgenyKrinets/solar-yield-forecast'});
if(!window.customCards.some(card=>card.type==='solar-comparison-compact'))window.customCards.push({type:'solar-comparison-compact',name:'Solar Comparison — компактный',description:'Компактный график для обычной колонки',preview:true});

class SolarComparisonCompactCard extends SolarComparisonCard {
  static getStubConfig() { return {size:'compact'}; }
  setConfig(config) {
    super.setConfig({ ...config, size: 'compact' });
  }
}
if(!customElements.get('solar-comparison-compact')) customElements.define('solar-comparison-compact', SolarComparisonCompactCard);

const SOLAR_PANEL_TAG='solar-yield-forecast-panel-v1-26-0';
const SOLAR_MANAGED_DASHBOARD='solar-yield-forecast-dashboard';

function solarPanelCardConfig(config={}) {
  return {
    type:'custom:solar-comparison-card',
    title:config.title||'Solar Yield Forecast',
    pv_entity:config.pv_entity||'sensor.total_dc_power',
    forecast_entity:config.forecast_entity||'sensor.solar_yield_forecast_power_profile_today',
    day_forecast_entity:config.day_forecast_entity||'sensor.solar_yield_forecast_today',
    diagnostic_entity:config.diagnostic_entity||'sensor.solar_yield_forecast_model_status',
    energy_entity:config.energy_entity||'sensor.daily_pv_generation',
    time_zone:config.time_zone,
    size:'wide',
    smooth:true,
    solar_yield_forecast_managed:true
  };
}

function solarManagedDashboardConfig(config={}) {
  return {
    title:'Solar Yield Forecast',
    views:[{
      title:'Solar Yield Forecast',
      path:'overview',
      icon:'mdi:solar-power-variant',
      type:'panel',
      cards:[solarPanelCardConfig(config)]
    }]
  };
}

// SEM display v1. Keep the standalone cards independent of load order.
function modelDisplay(entity, states, connected, now=Date.now()/1000) {
  const a=entity?.attributes;
  if(connected===false || !['on','off'].includes(entity?.state) || a?.restored ||
     a?.sem_model_control!==true || typeof a.model_status!=='string')return null;
  const on=entity.state==='on',d=a.display,legacy=d===undefined;
  const w=v=>Number.isInteger(v)&&v>=0&&v<=17000&&v%100===0;
  const grid=legacy?states['switch.sem_grid_target']?.state==='on':d?.grid===true;
  const raw=states['number.sem_export_target']?.state;
  const base=legacy?(String(raw??'').trim()?Number(raw):null):d?.base_w;
  const peer=d?.solar, expiry=a.expires_at;
  const compatible=legacy||d?.version===1;
  const holding=peer?.weather_contract===2&&peer.weather==='checking'&&now-peer.updated>=3600;
  const limit=peer?.weather_contract===2?(holding?3630:3600):1800;
  const fresh=peer?.version===1&&[undefined,1,2].includes(peer.weather_contract)&&
    (peer.weather==='fresh'||holding)&&Number.isFinite(peer.updated)&&
    peer.updated<=now&&now-peer.updated<limit;
  const lease=w(a.target_w)&&Number.isFinite(expiry)&&now<expiry&&expiry<=now+1800&&
    Number.isFinite(a.gain)&&a.gain>=0;
  const revision=typeof d?.revision==='string'&&/^[a-f0-9]{32}$/.test(d.revision)?d.revision:null;
  const dispatch=compatible&&d?.dispatch?.schema===1?d.dispatch:null;
  const outputs=dispatch?.outputs,explicit=!!dispatch&&Object.hasOwn(dispatch,'outputs');
  const outputLive=(grid,night,morning)=>!explicit||(
    Number.isFinite(dispatch.outputs_until)&&now<dispatch.outputs_until&&dispatch.outputs_until<=now+1200&&
    dispatch.paired===true&&dispatch.owner==='solar'&&outputs?.grid===grid&&outputs.night===night&&outputs.morning===morning);
  const verified=!legacy&&compatible&&d?.restore_blocked!==true&&fresh&&peer.accepted===true&&revision&&
    d.running===true&&w(base)&&outputLive(true,false,false);
  const active=on&&a.model_status==='active'&&grid&&lease&&!!(legacy||verified);
  let status=a.model_status,reason=a.reason;
  if(!['restoring','error'].includes(status)){
    if(!on)status=reason==='manual'?'manual':'off';
    else if(!compatible){status='unknown';reason='version'}
    else if(!grid){status='paused';reason=d?.dispatch?.owner==='solar'?(a.reason||'night'):'grid_off'}
    else if(status==='active'&&!active){
      status='paused';
      reason=!lease?'invalid_plan':peer?.version!==1?'version':!fresh?'weather':'unconfirmed';
    }else if(!['waiting','paused','active'].includes(status))status='unknown';
  }
  const baseline=compatible&&w(base)?base:null;
  const blocked=d?.restore_blocked===true;
  const usingBase=grid&&!blocked&&d?.running===true&&!['grid_off','forced','write_failed','telemetry'].includes(reason)&&
    ['paused','off','manual'].includes(a.model_status)&&
    a.target_w==null&&['paused','off','manual'].includes(status);
  const weather=compatible&&peer?.version===1?peer.weather:null;
  const updated=Number.isFinite(peer?.updated)?peer.updated:null;
  const current=on&&fresh&&!holding&&dispatch?.paired===true&&dispatch.owner==='solar';
  const live=end=>Number.isFinite(end)&&now<end&&end<=now+1200;
  // A night decision is independent of a daytime target and of its expiry.
  const separate=dispatch&&Object.hasOwn(dispatch,'night_verified')&&reason==='night';
  const nightLive=!!(current&&separate&&status==='paused'&&dispatch.policy==='verified'&&
    dispatch.night_verified===true&&live(dispatch.night_until)&&typeof dispatch.night==='boolean'&&
    dispatch.grid===false&&dispatch.morning!==true&&dispatch.confirmed!==true&&outputLive(false,dispatch.night,false)&&
    ((typeof dispatch.night_window==='string'&&dispatch.night_window.trim())||
     (dispatch.night_window===null&&!dispatch.night)));
  const policyLive=!!(current&&!separate&&reason!=='telemetry'&&live(dispatch.expires)&&
    (dispatch.policy==='verified'&&outputLive(dispatch.grid,dispatch.night,false)||
     dispatch.confirmed===true&&outputLive(false,false,true)));
  const actionEnd=nightLive?dispatch.night_until:policyLive?dispatch.expires:null;
  const planEnd=active?Math.min(expiry,legacy?expiry:updated+limit):null;
  return {on,status,reason,active,legacy,revision,blocked,base:baseline,weather,updated,limit,
    dispatch,nightLive,policyLive,
    readback:active&&typeof d?.charge_readback==='boolean'?d.charge_readback:null,
    target:active?a.target_w:null, effective:active?a.target_w:usingBase?baseline:null,
    gain:active?a.gain:null, expiry:active?expiry:null,
    deadline:actionEnd||planEnd?Math.min(actionEnd??Infinity,planEnd??Infinity,updated==null?Infinity:updated+limit,
      explicit?dispatch.outputs_until:Infinity):null};
}

function modelDetail(view,lang) {
  if(view?.status!=='paused')return '';
  const p=view.dispatch;
  if(view.nightLive){
    const decision=!p.night_window?['Вне часов скидки','Outside discount hours','מחוץ לשעות ההנחה']:
      p.night?['Сохранение заряда ночью подтверждено','Night hold confirmed','שמירת טעינה בלילה אושרה']:
      ['Ночной план подтверждён без сохранения заряда','Night plan confirmed without hold','תוכנית הלילה אושרה ללא שמירת טעינה'];
    return ['Дневной экспорт ждёт солнца','Daytime export awaits sunlight','יצוא בשעות היום ממתין לשמש'][lang]+' · '+decision[lang];
  }
  if(view.reason!=='telemetry'||!p)return '';
  const names={
    reserve:['Резерв батареи','Backup reserve','עתודת סוללה'],
    charge:['Лимит зарядки','Charge limit','מגבלת טעינה'],
    bms_charge:['Лимит тока зарядки BMS','BMS charge current limit','מגבלת זרם טעינה של BMS'],
    bms_discharge:['Лимит тока разряда BMS','BMS discharge current limit','מגבלת זרם פריקה של BMS'],
    voltage:['Напряжение батареи','Battery voltage','מתח הסוללה'],
    temperature:['Температура батареи','Battery temperature','טמפרטורת הסוללה'],
    export:['Мощность импорта и экспорта','Grid import and export power','הספק יבוא ויצוא מהרשת'],
    limit:['Лимит экспорта','Export limit','מגבלת יצוא'],
    soc:['Заряд батареи','Battery SOC','רמת טעינה'],
    discharge:['Лимит разряда','Discharge limit','מגבלת פריקה'],
    mode:['Режим инвертора','Inverter mode','מצב הממיר']
  };
  const problems={
    stale:['данные устарели','stale reading','קריאה ישנה'],
    unavailable:['нет данных','unavailable','אין נתונים'],
    mismatch:['показания расходятся','readings disagree','הקריאות אינן תואמות'],
    startup:['ждём первый опрос после запуска','awaiting first poll after startup','ממתינים לקריאה ראשונה לאחר ההפעלה'],
    invalid:['некорректное значение','invalid reading','קריאה שגויה'],
    unverified:['нет подтверждения','unverified','ללא אימות']
  };
  const issue=p.telemetry_issue;
  if(!Object.hasOwn(names,issue))return '';
  const parts=[['Пауза','Paused','השהיה'][lang],names[issue][lang],
    (Object.hasOwn(problems,p.telemetry_problem)?problems[p.telemetry_problem]:problems.unverified)[lang]];
  const seconds=[' с',' s',' שנ׳'][lang];
  if(Number.isSafeInteger(p.telemetry_age)&&p.telemetry_age>=0)
    parts.push(['возраст ','age ','גיל הקריאה '][lang]+p.telemetry_age+seconds);
  if(Number.isSafeInteger(p.telemetry_limit)&&p.telemetry_limit>0)
    parts.push(['порог ','limit ','סף '][lang]+p.telemetry_limit+seconds);
  if(issue==='bms_charge'||issue==='bms_discharge')
    parts.push(['Ждём опрос BMS','Waiting for a BMS reading','ממתינים לקריאת BMS'][lang]);
  return parts.join(' · ');
}

function modelReading(states, id, unit) {
  const entity=states[id], a=entity?.attributes, value=Number(entity?.state);
  if(!id||a?.restored||!['string','number'].includes(typeof entity?.state)||
     !String(entity.state).trim()||!Number.isFinite(value)||value<0)return null;
  if(unit==='%'&&value>100)return null;
  // HA may omit last_reported. Never infer staleness just from last_changed.
  if(unit==='W'&&id.startsWith('sensor.')&&entity.last_reported){
    const age=Date.now()-Date.parse(entity.last_reported);
    if(!Number.isFinite(age)||age<0||age>120000)return null;
  }
  if(unit==='W'&&a?.unit_of_measurement==='kW')return value*1000;
  return a?.unit_of_measurement===unit?value:null;
}

function modelForecast(state, lang, zone) {
  const words={
    age:['Прогнозу 30 минут или больше','Forecast at least 30 minutes old','גיל התחזית לפחות 30 דקות'],
    checking:['Проверяем погоду','Checking weather','בדיקת מזג אוויר'],
    overdue:['Проверка погоды просрочена','Weather check overdue','בדיקת מזג האוויר באיחור'],
    expired:['Прошло 3 часа без проверки','No successful check for 3 hours','חלפו 3 שעות ללא בדיקה מוצלחת'],
    cached:['Сохранённый прогноз · последняя проверка','Cached forecast · last check','תחזית שמורה · בדיקה אחרונה'],
    profile:['Неполный или некорректный профиль мощности','Incomplete or invalid power profile','פרופיל הספק חסר או לא תקין'],
    missing:['Нет корректной даты прогноза','Missing or invalid forecast time','זמן תחזית חסר או שגוי'],
    clock:['Дата прогноза в будущем','Forecast timestamp in the future','זמן התחזית בעתיד'],
    source:['Источник пометил прогноз устаревшим','Source marked the forecast stale','המקור סימן תחזית ישנה'],
    error:['Ошибка обновления прогноза','Forecast refresh failed','עדכון התחזית נכשל'],
    fresh:['Прогноз актуален','Forecast current','התחזית עדכנית']
  };
  const time=state?.updated,age=Date.now()/1000-time;
  let code=state?.weather;
  if((code==='fresh'||code==='checking')&&age>=(state?.limit||1800))code='age';
  if(code==='age'&&state?.limit>=3600)code='overdue';
  if(code==='cached'&&age>=10800)code='expired';
  if(['fresh','cached','checking'].includes(code)&&age<0)code='clock';
  const title=words[code]?.[lang];
  if(typeof title!=='string')return '';
  if(!Number.isFinite(time)||Math.abs(time)>8640000000000)return title;
  return title+' · '+new Date(time*1000).toLocaleString(['ru','en','he'][lang],
    {timeZone:zone,day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
}

const SOLAR_PAGES = {
  '-2':['sun','Сегодня','Today','היום'],
  '-1':['curve','Прогноз','Forecast','תחזית'],
  0:['grid','Обзор','Overview','סקירה'],
  1:['sun','Выработка','Generation','ייצור'],
  3:['cloud','Годовые сценарии','Annual scenarios','תרחישים שנתיים'],
  4:['wallet','Финансы','Finances','כספים'],
  5:['battery','Батарея','Battery','סוללה'],
  6:['trend','Окупаемость','Payback','החזר השקעה'],
  7:['optimize','Оптимизация','Optimization','מיטוב'],
  8:['tariff','Тарифы и параметры','Rates & parameters','תעריפים ופרמטרים'],
  9:['bill','Сверка со счётом','Bill comparison','השוואה לחשבון']
};
const SOLAR_MENU=[-1,-2,0,1,5,4,7,8];
class SolarYieldForecastPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:'open'});
    this._page=-1;
    this.shadowRoot.innerHTML=`<style>${SOLAR_UI}
:host{display:block;min-width:0;height:100dvh;max-height:100%;container-type:inline-size}
.shell{height:100%;display:grid;grid-template-columns:248px minmax(0,1fr);transition:grid-template-columns .22s ease;isolation:isolate}
.shell.compact{grid-template-columns:78px minmax(0,1fr)}
aside{display:flex;flex-direction:column;min-height:0;padding:0 14px;border-inline-end:1px solid var(--line);background:var(--card);position:relative;overflow:hidden auto}
.brand,.bar,.utilities,.range,.rail-bottom,.app-name,aside button,.lang{display:flex;align-items:center}
.brand{flex:none;height:82px;gap:10px;padding:0 5px;white-space:nowrap}
.brand b{font-size:17px;font-weight:720;letter-spacing:-.04em;line-height:1.12}
.brand small{font-size:12px;font-weight:550;letter-spacing:.06em}
.logo{width:38px;height:38px;flex:none}
.bare,aside button{background:none;border-color:transparent;display:inline-flex;align-items:center;justify-content:center;padding:0;color:var(--mut)}
#toggleNav{margin-inline-start:auto}
nav{display:flex;flex:1;flex-direction:column;min-height:44px;gap:4px;position:relative}
nav button,.settings{width:100%;padding-inline:13px;justify-content:start;gap:13px;text-align:start;white-space:nowrap;letter-spacing:-.008em;flex:none;height:46px}
nav button[aria-current],#more.active{background:var(--t);color:var(--a);font-weight:650}
nav button[aria-current]::after{content:"";width:6px;height:6px;border-radius:50%;margin-inline-start:auto;background:var(--a)}
nav [data-page="8"]{margin-block-start:auto}
nav>.divider{height:1px;background:var(--line);margin:11px 7px;flex:none}
.caption{font-size:11px;letter-spacing:.105em;font-weight:650;text-transform:uppercase;padding:12px 12px 7px;color:var(--mut);white-space:nowrap}
.rail-bottom{flex:none;flex-direction:column;align-items:stretch;border-block-start:1px solid var(--line);gap:4px;padding:8px 0 15px;margin-top:8px}
.rail-bottom small{font-size:12px;padding:3px 14px}
#more{margin-top:auto}
#extra{position:absolute;inset-inline:0;bottom:50px;max-height:calc(100% - 50px);border:1px solid var(--line);border-radius:14px;background:var(--card);padding:5px;overflow:auto;box-shadow:0 8px 32px #10193422;z-index:2}
#extra button{white-space:normal;height:auto}
nav:has(#extra:not([hidden]))>button[data-page]{visibility:hidden}
.workspace{min-width:0;min-height:0;display:flex;flex-direction:column}
#modelControl{flex:none;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px var(--gutter);border-bottom:1px solid var(--line);background:var(--card);font-size:15px;line-height:1.35}
#modelControl small{display:block;color:var(--mut);font-size:13px;margin-top:2px}
#modelSwitch{direction:ltr;flex:none;display:flex;align-items:center;justify-content:center;border:0;min-height:44px;min-width:70px;position:relative;background:transparent;padding:0 10px 0 31px;font-size:12px;font-weight:750;color:white;isolation:isolate}
#modelSwitch::before,#modelSwitch::after{content:"";position:absolute;z-index:-1}
#modelSwitch::before{inset:6px 0;background:#637184;border-radius:20px}
#modelSwitch::after{left:4px;width:24px;height:24px;border-radius:50%;background:white}
#modelSwitch[aria-checked=true]{padding:0 31px 0 10px}
#modelSwitch[aria-checked=true]::before{background:#08734b}
#modelSwitch[aria-checked=true]::after{left:auto;right:4px}
#modelSwitch:disabled{opacity:.65}
header{flex:none;padding:0 var(--gutter);border-block-end:1px solid var(--line);background:var(--card)}
.bar{gap:16px;min-height:81px;max-width:1440px;margin:auto}
.app-name{display:block;min-width:0}
.app-name small{font-size:12px;letter-spacing:.02em}
h1{outline:none!important}
.utilities,.range{gap:8px}
.utilities{margin-inline-start:auto}
.lang{position:relative;gap:6px;font-weight:650;color:var(--mut)}
.lang select{position:absolute;inset:0;opacity:0;width:100%}
.lang{min-width:68px;min-height:44px;padding:8px;border-radius:10px;justify-content:center}
.lang:focus-within{outline:2px solid var(--a)}
.lang:hover{background:var(--soft)}
#theme,#refresh{border:1px solid var(--line);background:var(--card)}
.range{border-inline-end:1px solid var(--line);padding-inline-end:14px}
main{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.report{height:100%}
iframe{display:block;border:0;width:100%;height:100%;min-width:0}
.status{margin:var(--gutter);font-size:16px}
.today{max-width:calc(1480px + 2 * var(--gutter));padding:var(--gutter);margin:auto;display:grid;gap:16px;overflow-wrap:anywhere}
.today section{min-width:0;margin:0;padding:clamp(14px,2vw,24px)}
.live-banner{border-inline-start:5px solid var(--mut)}
.live-banner[data-mode=active]{border-inline-start-color:var(--good)}
.live-banner[data-mode=paused]{border-inline-start-color:var(--gold)}
.live-banner b{font-size:13px;color:var(--mut)}
.live-banner h2{margin-block:8px;font-size:clamp(19px,2vw,26px)}
.today p{margin:6px 0 0;color:var(--mut);font-size:14px;line-height:1.45}
.live-strip,.live-columns{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}
.live-strip{grid-template-columns:repeat(6,minmax(0,1fr))}
.live-strip section{display:flex;flex-direction:column;justify-content:space-between;padding:16px}
.today bdi{font-weight:650;font-variant-numeric:tabular-nums;flex-shrink:0}
.live-strip bdi{display:block;margin-top:8px;font-size:clamp(18px,1.65vw,26px)}
.live-row{display:flex;gap:12px;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line);min-height:48px;padding-block:8px;font-size:15px}
.live-columns p{margin-top:16px}
.plan-wrap{max-width:calc(1480px + 2 * var(--gutter));margin:auto;padding:var(--gutter) var(--gutter) 0}
#currentPlan{padding:clamp(14px,1.65vw,23px);padding-block-end:6px;container-type:inline-size}
.plan-title,.plan-pair,.plan-past,.plan-label{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 12px;justify-content:space-between}
.plan-title{line-height:1.35}
.plan-title h2{font-size:clamp(19px,1.55vw,24px)}
.plan-label{justify-content:start;align-items:center;gap:9px}
.plan-label b{font-size:13px;color:var(--a);border-radius:8px;padding:3px 8px;background:var(--t)}
#currentPlan [data-state=accepted] .plan-label b{color:var(--good);background:color-mix(in srgb,var(--good) 10%,var(--card))}
.plan-pair{align-items:stretch;gap:16px;margin-block:14px}
.plan-pair>div{flex:1;min-width:0}
.plan-pair>div+div{border-inline-start:1px solid var(--line);padding-inline-start:16px}
#currentPlan p{margin:4px 0;line-height:1.45;font-size:14px}
#currentPlan bdi{unicode-bidi:isolate;font-variant-numeric:tabular-nums}
.plan-pair h3{margin-top:2px;font-size:16px}
.plan-pair [data-state=accepted] h3{color:var(--good)}
.plan-pair [data-state=paused] h3,.plan-stale{color:var(--gold)}
.plan-flows{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));background:var(--soft);border-radius:12px;gap:12px;padding:12px 14px}
.plan-flows bdi{display:block;font-size:clamp(16px,1.4vw,20px);font-weight:650;line-height:1.4}
.plan-flows small{line-height:1.4}
#currentPlan summary{display:flex;align-items:center;gap:8px;font-weight:600;color:var(--a);border-radius:8px;padding:4px 0;list-style:none}
#currentPlan summary::before{content:"";width:8px;height:8px;border-inline-end:2px solid;border-block-end:2px solid;transform:rotate(45deg);margin:0 5px 3px;flex:none}
#currentPlan summary::-webkit-details-marker{display:none}
#currentPlan details[open]>summary::before{transform:rotate(225deg);margin-block:4px 0}
#currentPlan details{border-top:1px solid var(--line)}
#currentPlan .plan-values{display:flex;flex-wrap:wrap;gap:3px 18px;line-height:1.5;margin:10px 0}
.plan-past{padding-block:6px;border-top:1px solid var(--line);color:var(--mut)}
.plan-past bdi{color:var(--ink);font-weight:600}
@container(max-width:715px){
  .plan-pair{display:grid;grid-template-columns:minmax(0,1fr);gap:10px;margin-block:10px}
  .plan-pair>div+div{padding:10px 0 0;border:none;border-top:1px solid var(--line)}
  .plan-flows{grid-template-columns:repeat(2,minmax(0,1fr));padding:10px 12px;gap:9px}
}
@media(max-width:1220px){.live-strip{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:760px){.live-columns{grid-template-columns:minmax(0,1fr)}.live-strip{grid-template-columns:repeat(2,minmax(0,1fr))}.today,.live-strip,.live-columns{gap:9px}.live-strip section{padding:12px}.live-row{font-size:14px}}
.forecast{padding:24px var(--gutter) max(32px,env(safe-area-inset-bottom));max-width:calc(1440px + 2 * var(--gutter));margin:auto}
.guide{margin-top:var(--space)}
.guide:not([open]){padding-block:6px}
#openNav,dialog:not([open]){display:none}
@container(min-width:901px){
 .compact .brand b,.compact .brand .logo,.compact aside button span,.compact nav button::after,.compact .caption,.compact .rail-bottom small{display:none}
 .compact aside button,.compact .brand{justify-content:center;padding:0}
 .compact #toggleNav{margin:0}
}
@container(max-width:900px){
 .shell,.shell.compact{display:block}
 .workspace{height:100%}
 #openNav{display:inline-flex;margin-inline-start:-8px}
 .bar{min-height:65px;gap:8px}
 .forecast{padding-top:14px}
 header{padding-block-start:env(safe-area-inset-top)}
 aside{height:100%;border:none;padding-top:env(safe-area-inset-top);padding-bottom:env(safe-area-inset-bottom)}
 .brand{height:68px}
 .rail-bottom{padding-bottom:8px}
 .utilities,.range{gap:5px}
 .range{padding-inline-end:8px}
}
dialog{background:var(--card);color:var(--ink);width:min(300px,92vw);max-width:none;height:100%;max-height:none;padding:0;margin:0;margin-inline-end:auto;border:0}
dialog::backdrop{background:#0c1e3980;backdrop-filter:blur(3px)}
dialog[open]{animation:enter .18s ease-out}
dialog:dir(rtl){--slide:100%}
@keyframes enter{from{transform:translateX(var(--slide,-100%))}}
@container(max-width:560px){
 .bar{flex-wrap:wrap;gap:4px;padding-block:8px}
 .bar .app-name{flex:1}
 .bar h1{font-size:19px}
 .utilities{display:contents}
 .range{order:3;flex:1 0 100%;border:0;padding:0;justify-content:flex-end}
 #year{flex:1}
 .lang{min-width:48px;padding:6px;font-size:13px}
 .lang svg{width:16px}
}
@media(max-height:540px){
 .brand{height:54px}.caption,.rail-bottom small{display:none}
 .rail-bottom{padding-block:2px;margin-block:2px}
 .bar{min-height:56px}
}

    </style>
    <div class="syf shell">
      <dialog id="drawer"></dialog>
      <aside>
        <div class="brand">
          <svg class="logo" viewBox="0 0 40 40" aria-hidden="true">
            <rect width="40" height="40" rx="12" fill="#183f90"/>
            <path fill="#ffd580" d="M9 22a11 11 0 0 1 22 0Z"/>
            <path d="M6 24h28M11 28h18M16 32h8" stroke="#fff" stroke-width="2" stroke-linecap="round"/>
          </svg>
          <b dir="ltr">Solar Yield<small>Forecast</small></b>
          <button class="bare" id="toggleNav" aria-controls="navigation"></button>
        </div>
        <nav id="navigation">
          <div class="caption"></div>
          <button id="more" aria-expanded="false" aria-controls="extra" hidden>${solarIcon('more')}<span></span></button>
          <div id="extra" hidden></div>
        </nav>
        <div class="rail-bottom"><button class="settings action" hidden>${solarIcon('settings')}<span></span></button><small></small></div>
      </aside>
      <div class="workspace">
        <header><div class="bar">
          <button class="bare" id="openNav" aria-haspopup="dialog" aria-controls="drawer">${solarIcon('menu')}</button>
          <div class="app-name"><small></small><h1 tabindex="-1"></h1></div>
          <div class="utilities">
            <div class="range" hidden>
              <select id="year"></select>
              <button class="bare" id="refresh">${solarIcon('refresh')}</button>
            </div>
            <label class="lang">${solarIcon('globe')}<span></span>
              <select id="uiLanguage"><option value="auto"></option><option value="ru">Русский</option><option value="en">English</option><option value="he">עברית</option></select>
            </label>
            <button id="theme" class="bare"></button>
          </div>
        </div></header>
        <div id="modelControl" hidden><div><strong id="modelTitle"></strong><small id="modelStatus" role="status"></small></div>
          <button id="modelSwitch" role="switch" aria-checked="false" aria-labelledby="modelTitle" aria-describedby="modelStatus" disabled>OFF</button></div>
        <main><div class="plan-wrap" hidden><section class="surface" id="currentPlan" aria-labelledby="currentPlanTitle"></section></div>
          <div class="today" hidden></div><div class="forecast"><details class="surface guide"><summary></summary><p></p></details></div></main>
      </div>
    </div>`;
    const $=this.$=selector=>this.shadowRoot.querySelector(selector);
    const rail=$('aside'),drawer=$('#drawer'),more=$('#more'),extra=$('#extra');
    this._buttons=SOLAR_MENU.map(page=>{
      const button=document.createElement('button');
      button.dataset.page=page;
      if(page===0)button.className='energy';
      button.innerHTML=solarIcon(SOLAR_PAGES[page][0])+'<span></span>';
      button.onclick=()=>this._navigate(page);
      $('nav').insertBefore(button,more);
      return button;
    });
    this._hideExtra=()=>{extra.hidden=true;more.setAttribute('aria-expanded','false')};
    more.onclick=()=>{
      if(!extra.hidden)return this._hideExtra();
      extra.hidden=false;
      more.setAttribute('aria-expanded','true');
      (extra.querySelector('[aria-current]')||extra.firstElementChild)?.focus();
    };
    drawer.onclose=this._hideExtra;
    drawer.onclick=e=>{if(e.target===drawer)drawer.close()};
    $('.shell').addEventListener('keydown',e=>{
      if(e.key==='Escape'&&!extra.hidden){e.preventDefault();this._hideExtra();more.focus()}
    });
    $('.shell').addEventListener('pointerdown',e=>{
      if(!more.contains(e.target)&&!extra.contains(e.target))this._hideExtra();
    });
    // WebKit blurs the focused overflow item before synthesizing a tap.
    // Close on actual keyboard focus outside navigation, not that blur.
    $('.shell').addEventListener('focusin',e=>{
      if(!$('nav').contains(e.target)&&e.target.matches(':focus-visible'))this._hideExtra();
    });
    $('#openNav').onclick=()=>{this._layout();drawer.showModal();this._fit();$('#toggleNav').focus()};
    $('#toggleNav').onclick=()=>{
      if(drawer.open)return drawer.close();
      $('.shell').classList.toggle('compact');
      this._navLabels();
      this._fit();
    };
    this._observer=new ResizeObserver(()=>this._layout());
    $('.settings').onclick=()=>this._openSettings();
    $('#year').onchange=()=>this._switchReportYear();
    $('#modelSwitch').onclick=event=>{if(event.isTrusted)this._switchModel()};
    $('#refresh').onclick=()=>this._loadBalance($('#year').value||'current');
    $('#theme').onclick=()=>{this._night=!this._isDark();this._sync()};
    $('#uiLanguage').onchange=e=>this._card._chooseLanguage(e.target.value);
    this.addEventListener('solar-language-changed',()=>this._sync());
  }
  connectedCallback(){
    this._observer.observe(this);
    this._observer.observe(this.$('nav'));
    this._resumeView=()=>{if(!document.hidden){this._checkPlanDate();this._paintModel();this._paintToday();this._loadToday()}};
    document.addEventListener('visibilitychange',this._resumeView);
    this._rollover=setInterval(this._resumeView,60000);
    this._checkPlanDate();
    this._layout();
  }
  disconnectedCallback(){
    this._observer.disconnect();clearInterval(this._rollover);
    document.removeEventListener('visibilitychange',this._resumeView);
    clearTimeout(this._todayTimer);clearTimeout(this._planTimer);
    clearTimeout(this._currentTimer);
  }
  _siteDay(){
    try{
      const date=new Intl.DateTimeFormat('sv-SE',{timeZone:this._config().time_zone||this._hass?.config?.time_zone});
      return date.format(new Date());
    }catch{return null}
  }
  _checkPlanDate(){
    if(this._page!==7||document.hidden||!this._canReport()||!this._balance?.querySelector('iframe'))return;
    if(this._backupId){
      const value=this._hass.states?.[this._backupId]?.state;
      if(value!==this._backupState){
        this._backupState=value;
        this._loadBalance(this.$('#year').value||'current');
        return;
      }
    }
    if(!this._reportDay)return;
    const now=this._siteDay();
    if(now&&now!==this._reportDay&&Number(this.$('#year').value)===Number(this._reportDay.slice(0,4))){
      this._reportDay=null;
      this._loadBalance('current');
    }
  }
  async _switchReportYear(){
    const year=this.$('#year').value,port=this._viewPort;
    if(!port||Number(year)!==this._reportYear+1)return this._loadBalance(year);
    // The old report can include a temporary December selection. Transfer
    // only its closing energy and discard all month overrides in the new year.
    const {port1,port2}=new MessageChannel();
    const energy=await new Promise(resolve=>{
      const timer=setTimeout(()=>resolve(null),3000);
      port1.onmessage=({data})=>{clearTimeout(timer);resolve(data)};
      port.postMessage({closingYear:this._reportYear},[port2]);
    });
    port1.close();
    if(port===this._viewPort&&year===this.$('#year').value&&this._canReport())this._loadBalance(year,energy);
  }
  _layout(){
    const $=this.$,mobile=this.clientWidth<=900,drawer=$('#drawer');
    if(this._mobile!==mobile){
      this._mobile=mobile;
      if(drawer.open)drawer.close();
      this._hideExtra();
      if(mobile)drawer.append($('aside'));
      else $('.shell').insertBefore($('aside'),$('.workspace'));
      this._navLabels();
    }
    this._fit();
  }
  _fit(){
    const $=this.$,nav=$('nav'),extra=$('#extra'),more=$('#more');
    if(!nav.clientHeight)return;
    const available=nav.clientHeight-$('.caption').offsetHeight;
    const items=this._buttons.filter(b=>!b.hidden);
    const slots=Math.floor(available/50);
    const shown=slots>=items.length?items.length:Math.max(0,slots-1);
    if(items.every((b,i)=>b.parentElement===(i<shown?nav:extra))&&more.hidden===(shown===items.length))return;
    this._hideExtra();
    items.forEach((button,i)=>i<shown?nav.insertBefore(button,more):extra.append(button));
    more.hidden=shown===items.length;
    more.classList.toggle('active',!!extra.querySelector('[aria-current]'));
  }
  _t(words){return words.split('|')[this._lang??0]}
  _label(button,title){button.title=title;button.setAttribute('aria-label',title)}
  _navLabels(){
    const $=this.$,compact=!this._mobile&&$('.shell').classList.contains('compact');
    const label=this._t('Навигация|Navigation|ניווט');
    for(const el of [$('#drawer'),$('nav'),$('#openNav')])this._label(el,label);
    const toggle=$('#toggleNav');
    toggle.innerHTML=solarIcon(this._mobile?'close':'rail');
    this._label(toggle,this._t(this._mobile?'Закрыть|Close|סגירה':compact?'Развернуть меню|Expand menu|הרחבת התפריט':'Свернуть меню|Collapse menu|כיווץ התפריט'));
    toggle.setAttribute('aria-expanded',String(!compact));
    this._label($('#more'),$('#more span').textContent=this._t('Ещё|More|עוד'));
  }
  _isDark(){return this._night??!!this._hass?.themes?.darkMode}
  _canReport(){return !!(this._hass?.user?.is_admin&&this._config().entry_id)}
  _navigate(page,fromReport=false){
    if(!Object.hasOwn(SOLAR_PAGES,page)||(page!==-1&&!this._canReport()))return;
    const $=this.$;
    if($('#drawer').open)$('#drawer').close();
    this._hideExtra();
    this._page=page;
    this._paintShell();
    $('main').scrollTop=0;
    if(page===7)this._loadToday();
    if(page===-2){
      this._loadToday();
    }else if(page===-1){
      this._card._render();
    }else if(!fromReport){
      if(!this._balance||!this._balance.querySelector('iframe'))this._loadBalance();
      else this._sendView(true);
    }
    $('h1').focus({preventScroll:true});
  }
  _sendView(navigate=false){
    if(this._page<0||!this._canReport())return;
    this._viewPort?.postMessage({page:this._page,lang:this._lang,dark:this._isDark(),navigate,
      currentCard:this._page===7&&this._today?.current_plan?.version===1});
  }
  _paintShell(){
    const $=this.$,can=this._canReport(),night=this._isDark(),lang=this._lang;
    const active=({3:1,6:7,9:4})[this._page]??this._page;
    const shell=$('.shell');
    shell.lang=['ru','en','he'][lang];
    shell.dir=$('header').dir=lang===2?'rtl':'ltr';
    shell.classList.toggle('dark',night);
    $('.forecast').hidden=this._page!==-1;
    $('.today').hidden=this._page!==-2;
    this._paintToday();
    if(this._balance)this._balance.hidden=this._page<0;
    $('.range').hidden=this._page<0;
    $('h1').textContent=SOLAR_PAGES[this._page][lang+1];
    const site=this._config().title;
    $('.app-name small').textContent=site&&site!=='Solar Yield Forecast'?site:'';
    $('.caption').textContent=this._t('Станция|Plant|תחנה');
    const settings=$('.settings');
    settings.hidden=!this._hass.user?.is_admin;
    this._label(settings,$('.settings span').textContent=this._t('Настройки|Settings|הגדרות'));
    $('.rail-bottom small').textContent='Solar Yield · v1.26.0';
    $('#uiLanguage option').textContent=this._t('Авто|Auto|אוטומטי');
    $('#uiLanguage').value=this._card._languageChoice();
    $('.lang span').textContent=shell.lang.toUpperCase();
    this._label($('#uiLanguage'),this._t('Язык|Language|שפה'));
    this._label($('#year'),this._t('Год|Year|שנה'));
    this._label($('#refresh'),this._t('Обновить|Refresh|רענון'));
    this._label($('#theme'),this._t('Тёмная тема|Dark theme|מצב כהה'));
    $('#theme').setAttribute('aria-pressed',String(night));
    $('#theme').innerHTML=solarIcon(night?'sun':'moon');
    this._buttons.forEach(button=>{
      const page=Number(button.dataset.page);
      button.hidden=page!==-1&&!can;
      this._label(button,button.querySelector('span').textContent=SOLAR_PAGES[page][lang+1]);
      if(page===active)button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    });
    $('#more').classList.toggle('active',!!$('#extra [aria-current]'));
    this._navLabels();
    this._fit();
    this._paintModel();
  }
  async _loadToday(){
    if(![-2,7].includes(this._page)||!this._canReport()||document.hidden)return;
    this._todaySeen=this._todayToken();
    const id=this._identity, request=this._todayRequest={};
    const hadCard=this._today?.current_plan?.version===1;
    const current=()=>id===this._identity&&request===this._todayRequest&&this._canReport();
    try{
      const path='solar_yield_forecast/balance/'+encodeURIComponent(this._config().entry_id)+'/today';
      const context=await this._hass.callApi('GET',path);
      if(current())this._today=context?.version===1?context:null;
    }catch{if(current())this._today=null}
    if(current()){
      this._todaySeen=this._todayToken();
      this._paintToday();
      if(this._page===7&&hadCard!==(this._today?.current_plan?.version===1)){
        this._sendView();
        this._paintModel();
      }
    }
  }
  _todayToken(){
    const id=this._today?.model_entity_id,state=this._modelState(id||null),p=state?.dispatch;
    return JSON.stringify([id,this._hass.connected,state?.on,state?.revision,state?.updated,
      p?.policy,p?.revision,p?.night_verified,p?.confirmed]);
  }
  _expiry(view,timer,callback){
    clearTimeout(this[timer]);
    const due=view?.deadline;
    if(due&&this.isConnected)
      this[timer]=setTimeout(callback,Math.max(1,due*1000-Date.now()+1));
  }
  _paintCurrent(){
    const wrap=this.$('.plan-wrap'),box=this.$('#currentPlan'),ctx=this._today,data=ctx?.current_plan;
    wrap.hidden=!this._canReport()||![-2,7].includes(this._page)||data?.version!==1;
    if(wrap.hidden){clearTimeout(this._currentTimer);return}
    const lang=['ru','en','he'][this._lang],tr=words=>this._t(words);
    const v=this._modelState(ctx.model_entity_id||null),p=v?.dispatch;
    const s=data.current,prior=data.previous,sem=data.sem,now=Date.now()/1000;
    const stamp=x=>typeof x==='string'&&/(Z|[+-]\d\d:\d\d)$/.test(x)?Date.parse(x)/1000:NaN;
    const rev=x=>typeof x==='string'&&/^[a-f0-9]{32}$/.test(x);
    const short=x=>rev(x)?'#'+x.slice(0,8):'—';
    const zone=this._config().time_zone||this._hass.config?.time_zone||data.timezone;
    const when=(iso,date=false)=>Number.isFinite(stamp(iso))?
      new Date(stamp(iso)*1000).toLocaleString(lang,{timeZone:zone,day:date?'2-digit':undefined,
        month:date?'2-digit':undefined,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}):'—';
    const finite=x=>Number.isFinite(x)&&x>=0;
    const amount=(x,unit,n=2)=>finite(x)?x.toLocaleString(lang,{maximumFractionDigits:n})+' '+unit:'—';
    const power=x=>finite(x)?amount(x/1000,tr('кВт|kW|קילוואט'),3):'—';
    const energy=x=>amount(x,tr('кВт·ч|kWh|קוט״ש'));
    const pct=x=>x<=100?amount(x,'%',1):'—';
    const money=x=>amount(x,'₪');
    const valid=rev(s?.revision)&&Number.isFinite(stamp(s.at));
    const end=Math.min(stamp(s?.at)+1200,stamp(data.valid_until));
    const fresh=valid&&data.fresh===true&&this._hass.connected!==false&&stamp(s.at)<=now&&now<end;
    const until=stamp(sem?.until),kind=sem?.kind;
    const day=kind==='day'&&v?.active&&!v.legacy&&sem.target_w===v.target&&sem.revision===v.revision&&
      sem.offer_revision===sem.revision&&sem.offer_target_w===sem.target_w&&until<=v.expiry+.001;
    const night=kind==='night'&&v?.nightLive&&sem.revision===p.revision&&sem.night===p.night&&
      sem.night_window===p.night_window&&until<=p.night_until+.001;
    const morning=kind==='morning'&&v?.policyLive&&p.policy==='morning'&&p.morning===true&&p.confirmed===true&&
      sem.revision===p.revision&&stamp(sem.start)<=now&&until<=p.expires+.001;
    // The planner's simulation and SEM's dispatch have independent revisions.
    // A matching power or time is never enough to confirm either lease.
    const accepted=!!(v?.on&&sem?.status==='accepted'&&rev(sem.revision)&&stamp(sem.at)<=now&&until>now&&
      (day||night||morning)&&(!p||!Object.hasOwn(p,'outputs')||until<=p.outputs_until+.001));
    const manual=!!v&&!v.on;
    const pending=!!(v?.on&&!accepted&&(sem?.status==='pending'||v.active||v.nightLive||v.status==='waiting'));
    const status=accepted?'accepted':manual?'manual':pending?'pending':'paused';
    const cost=night&&accepted&&p.night_window&&ctx.cost?.revision===p.revision&&
      ctx.cost.window===p.night_window&&ctx.cost.expires>now?ctx.cost:null;
    const deadline=Math.min(...[v?.deadline,until,end,cost?.expires].filter(t=>Number.isFinite(t)&&t>now));
    this._expiry(Number.isFinite(deadline)?{deadline}:null,'_currentTimer',()=>this._paintCurrent());
    const key=JSON.stringify([this._page,this._modelId,lang,zone,data,v,status,fresh,cost]);
    if(key===this._currentKey)return;
    this._currentKey=key;
    const open=new Set([...box.querySelectorAll('details[open]')].map(d=>d.className));
    const focus=this.shadowRoot.activeElement?.closest('details')?.className;
    const add=(parent,tag,cls='',text=null)=>{
      const el=document.createElement(tag);
      if(cls)el.className=cls;
      if(text!=null)el.textContent=text;
      parent.append(el);
      return el;
    };
    const line=(parent,parts,cls='')=>add(parent,'p',cls,parts.filter(Boolean).join(' · '));
    const details=(name,title)=>{
      const part=add(box,'details',name);
      part.open=open.has(name);
      const button=add(part,'summary','',title);
      if(focus===name)button.focus({preventScroll:true});
      return part;
    };
    const items=(parent,values)=>{
      const list=add(parent,'div','plan-values');
      for(const [title,value] of values){
        if(value==null)continue;
        const row=add(list,'span','',tr(title)+' ');
        add(row,'bdi','',value);
      }
    };
    box.replaceChildren();
    const title=add(box,'div','plan-title');
    title.dataset.state=status;
    const label=add(title,'div','plan-label');
    add(label,'h2','',tr('Текущий план|Current plan|תוכנית נוכחית')).id='currentPlanTitle';
    if(this._page!==7||!this._modelId)add(label,'b','',!v?tr('Нет связи|Unavailable|אין חיבור'):manual?
      tr('OFF · Вручную|OFF · Manual|כבוי · ידני'):tr('ON · По модели|ON · Model control|פעיל · לפי המודל'));
    if(valid){
      const meta=add(title,'small','',tr('Расчёт|Calculated|חישוב')+' · '+when(s.at,true)+' · ');
      add(meta,'bdi','',short(s.revision)).title=s.revision;
    }
    const pair=add(box,'div','plan-pair');
    const advice=add(pair,'div','plan-advice'),execution=add(pair,'div','plan-execution');
    execution.dataset.state=status;
    add(execution,'small','',tr('Управление SEM|SEM control|בקרת SEM'));
    const toggles=outputs=>[
      ['Экспорт|Export|יצוא','grid'],['Сохранение ночью|Night hold|שמירה בלילה','night'],
      ['Утренний разряд|Morning discharge|פריקת בוקר','morning']
    ].map(([text,k])=>tr(text)+' '+(typeof outputs?.[k]==='boolean'?outputs[k]?'ON':'OFF':'—'));
    const untilText=tr('до|until|עד')+' '+when(sem?.until);
    if(accepted){
      const mode=day?tr('Цель экспорта|Export target|יעד יצוא')+' '+power(sem.target_w):
        night?tr(!p.night_window?'Вне часов скидки|Outside discount hours|מחוץ לשעות ההנחה':
          sem.night?'Сохранить заряд ночью|Hold charge overnight|שמירה על הטעינה בלילה':
          'Без удержания заряда|No night hold|ללא שמירת טעינה'):
          tr('Утренний разряд|Morning discharge|פריקת בוקר');
      add(execution,'h3','',mode+' · '+untilText);
      const acceptedLine=line(execution,[tr('Принято SEM|Accepted by SEM|אושר על ידי SEM'),
        Number.isFinite(stamp(sem.at))?tr('расчёт|issued|חושב')+' '+when(sem.at):null,short(sem.revision)]);
      acceptedLine.title=sem.revision;
      if(morning)line(execution,[power(sem.power_w),energy(sem.energy_dc)+' DC',
        tr('Остановить при|Stop at|עצירה ב־')+' '+pct(sem.stop_pct)]);
      if(p?.outputs)line(execution,toggles(p.outputs));
    }else if(manual){
      add(execution,'h3','',tr('Действуют ручные настройки|Manual settings apply|הגדרות ידניות בתוקף'));
      if(p?.paired)line(execution,toggles({grid:p.manual_grid,night:p.manual_night,morning:p.manual_morning}));
      line(execution,[tr('Solar показывает только расчёт.|Solar provides estimates only.|Solar מציג חישוב בלבד.')]);
    }else{
      add(execution,'h3','',pending?tr('Ждём подтверждения SEM|Waiting for SEM confirmation|ממתינים לאישור SEM'):
        this._statusText(v));
      if(pending&&rev(sem?.revision)&&sem.status==='pending')
        line(execution,[tr('Последнее сообщение SEM|Last reported by SEM|דיווח אחרון של SEM'),short(sem.revision),kind==='day'?power(sem.target_w):null]);
      if(pending&&rev(sem?.offer_revision))
        line(execution,[tr('Новое предложение|New offer|הצעה חדשה'),short(sem.offer_revision),kind==='day'?power(sem.offer_target_w):null]);
      if(v?.on&&!pending)line(execution,[tr('Нет подтверждённого плана|No confirmed plan|אין תוכנית מאושרת')]);
    }
    add(advice,'small',fresh?'':'plan-stale',tr(!valid?'Рекомендация Solar|Solar recommendation|המלצת Solar':
      fresh?'Расчёт Solar до полуночи|Solar estimate until midnight|תחזית Solar עד חצות':
      'Прошлый расчёт · данные устарели|Previous estimate · outdated|חישוב קודם · הנתונים אינם עדכניים'));
    if(!valid){
      add(advice,'h3','',tr('Пока нет расчёта|No calculation yet|עדיין אין חישוב'));
      return;
    }
    const strategy=x=>{
      const options={
        base:'Приоритет экспорта|Export priority|עדיפות ליצוא',
        mean:'По средней нагрузке|Average demand|לפי צריכה ממוצעת',
        mean_hold:'Средняя нагрузка и ночной резерв|Average demand and night hold|צריכה ממוצעת ושמירת טעינה בלילה',
        p75:'Запас для высокой нагрузки · P75|Higher demand buffer · P75|מרווח לצריכה גבוהה · P75',
        p75_hold:'Запас P75 и ночной резерв|P75 buffer and night hold|מרווח P75 ושמירת טעינה בלילה',
        0:'Самопотребление|Self-consumption|צריכה עצמית',
        4:'Сохранить заряд ночью|Hold charge overnight|שמירה על הטעינה בלילה',
        5:'Ночная зарядка|Night charging|טעינת לילה',
        6:'Сначала экспорт|Export first|יצוא תחילה',
        7:'Экспорт и ночной резерв|Export and night hold|יצוא ושמירת טעינה בלילה',
        8:'50% лимита экспорта|50% of export limit|50% ממגבלת היצוא',
        9:'75% лимита экспорта|75% of export limit|75% ממגבלת היצוא'
      };
      const key=x.strategy==='fixed'?x.mode:x.strategy;
      return Object.hasOwn(options,key)?tr(options[key]):'—';
    };
    add(advice,'h3','',strategy(s));
    const horizon=Number.isInteger(s.horizon)&&s.horizon>0?
      s.horizon+' '+tr('дн.|days|ימים'):null;
    if(s.reason==='gain'&&finite(s.gain)){
      line(advice,[tr('Выгода к расчётной базе|Gain over simulation baseline|שיפור מול תרחיש הבסיס')+' '+money(s.gain),horizon]);
    }else if(s.reason==='baseline'){
      line(advice,[tr('Нет достаточной выгоды от смены стратегии|No material gain from switching|אין תועלת מספקת בשינוי התוכנית'),
        finite(s.threshold)?tr('порог|threshold|סף')+' '+money(s.threshold):null,horizon]);
    }else if(s.reason==='fixed'){
      line(advice,[tr('Выбор из фиксированных стратегий|Selected from fixed strategies|בחירה מתוך אסטרטגיות קבועות')]);
    }
    const windows=Array.isArray(s.windows)?s.windows.filter(w=>stamp(w?.end)>stamp(w?.start)):[];
    const kinds={pv:'Генерация|PV energy|ייצור',charge:'Заряд|Charge|טעינה',
      discharge:'Разряд|Discharge|פריקה',export:'Экспорт|Export|יצוא',discount:'Скидка|Discount|הנחה'};
    const range=w=>when(w.start)+'–'+when(w.end)+(w.start.slice(0,10)!==w.end.slice(0,10)?' (+1)':'');
    const flows=add(box,'div','plan-flows');
    for(const [kind,name] of Object.entries(kinds)){
      const slots=windows.filter(w=>w.kind===kind),first=slots[0];
      if(kind==='discount'){
        if(first){
          const discount=add(advice,'p','',tr(name)+' ');
          add(discount,'bdi','',range(first)).dir='ltr';
          if(typeof s.hold==='boolean')discount.append(' · '+
            tr(s.hold?'сохранить заряд|hold charge|שמירת טעינה':'без удержания|no hold|ללא שמירת טעינה'));
        }
        continue;
      }
      const tile=add(flows,'div','');
      tile.dataset.flow=kind;
      add(tile,'small','',tr(name));
      add(tile,'bdi','',energy(s[kind+'_kwh']));
      const more=slots.length-1+(Number.isSafeInteger(s.windows_more?.[kind])?s.windows_more[kind]:0);
      if(first)add(tile,'small','',range(first)+(more>0?' · +'+more:'')).dir='ltr';
    }
    items(box,[
      ['Цель SOC к закату|Sunset SOC target|יעד טעינה לשקיעה',finite(s.sunset_pct)?pct(s.sunset_pct):null],
      ['SOC к полуночи|Midnight SOC|טעינה בחצות',pct(s.end_pct)],
      [s.reserve_source==='manual'?'Резерв в модели|Model reserve|רזרבה במודל':'Резерв|Backup reserve|רזרבה',pct(s.reserve_pct)],
      ['Импорт|Import|יבוא',energy(s.import_kwh)]
    ]);
    const more=details('plan-schedule',tr('Время и параметры|Times and settings|שעות והגדרות'));
    const forecast=modelForecast(v,this._lang,zone);
    line(more,[forecast,zone]);
    if(accepted&&day)line(more,[
      tr('Выгода к базовой цели SEM|Estimated gain over SEM base|תועלת לעומת בסיס SEM')+' '+money(v.gain),
      tr('Сверка лимита зарядки в HA|HA charge limit readback|בדיקת מגבלת הטעינה ב־HA')+' '+(v.readback===null?'—':
        tr(v.readback?'совпадает|matches|תואמת':'расхождение|mismatch|אינה תואמת'))]);
    if(accepted)line(more,[tr('Подтверждение плана в SEM само по себе не доказывает запись в инвертор.|SEM acceptance alone does not prove a device write.|אישור SEM לבדו אינו מעיד על כתיבה לממיר.')]);
    if(cost&&[cost.purchase,cost.missed,cost.wear,cost.battery].every(finite)){
      line(more,[tr('Цена за кВт·ч|Cost per kWh|מחיר לקוט״ש'),
        tr('Сеть|Grid|רשת')+' '+amount(cost.purchase,'₪',5),
        tr('Батарея|Battery|סוללה')+' '+amount(cost.battery,'₪',5)+' = '+
        tr('упущенная продажа|foregone export|ויתור על יצוא')+' '+amount(cost.missed,'₪',5)+' + '+
        tr('износ|wear|בלאי')+' '+amount(cost.wear,'₪',5)]);
    }
    items(more,[
      ['Базовая цель SEM|SEM base target|יעד בסיס ב־SEM',power(v?.base)],
      ['Действующая цель SEM|Effective SEM target|יעד SEM בפועל',power(v?.effective)],
      ['Стартовая цель экспорта в расчёте|Initial simulated export target|יעד יצוא ראשוני בהדמיה',power(s.target_w)],
      ['База расчёта|Simulation baseline|בסיס ההדמיה',finite(s.base_w)?power(s.base_w):null],
      ['Начальный SOC|Opening SOC|טעינה התחלתית',pct(s.soc_pct)],
      ['Нижняя граница SOC|SOC floor|סף טעינה תחתון',pct(s.floor_pct)],
      ['Прогноз SOC к закату|Projected sunset SOC|תחזית טעינה בשקיעה',finite(s.predicted_sunset_pct)?pct(s.predicted_sunset_pct):null],
      ['Утренний разряд в расчёте|Simulated morning discharge|פריקת בוקר בהדמיה',energy(s.morning_kwh)],
      ['Заряд из сети в расчёте|Simulated grid charge|טעינה מהרשת בהדמיה',energy(s.grid_kwh)]
    ]);
    line(more,[tr('Окна по расчёту · энергия AC|Estimated windows · AC energy|חלונות משוערים · אנרגיית AC'),
      tr(s.source==='meters'?'нагрузка по счётчикам|meter-based load|צריכה לפי מונים':
        'нагрузка по модели|modeled demand|צריכה לפי המודל')]);
    const compare=(parent,name,value)=>{
      const row=add(parent,'div','plan-past');
      add(row,'span','',tr(name));
      const number=add(row,'bdi','',value);
      if(/^\d\d:\d\d/.test(value))number.dir='ltr';
    };
    for(const w of windows){
      if(!Object.hasOwn(kinds,w.kind))continue;
      compare(more,kinds[w.kind],range(w)+(finite(w.kwh)?' · '+energy(w.kwh):''));
    }
    for(const [kind,count] of Object.entries(s.windows_more||{})){
      if(Object.hasOwn(kinds,kind)&&Number.isSafeInteger(count)&&count>0)
        compare(more,kinds[kind],tr('Дополнительные интервалы|Additional windows|חלונות נוספים')+' · '+count);
    }
    if(!rev(prior?.revision)||prior.revision===s.revision||!(stamp(prior.at)<stamp(s.at)))return;
    const old=details('plan-previous',tr('Предыдущий расчёт|Previous calculation|חישוב קודם')+
      ' · '+when(prior.at,true)+' · '+short(prior.revision));
    old.querySelector('summary').title=prior.revision;
    line(old,[tr('Было и стало. Каждый расчёт охватывает остаток своего дня.|Before and after. Each calculation covers the remainder of its day.|לפני ואחרי. כל חישוב מתייחס ליתרת היום שלו.')]);
    const change=(name,format,key)=>{
      const value=x=>key?format(x[key]):format(x);
      const a=value(prior),b=value(s);
      if(a!=='—'||b!=='—')compare(old,name,a===b?a:a+(this._lang===2?' ← ':' → ')+b);
    };
    change('Стратегия|Strategy|אסטרטגיה',strategy);
    change('Цель экспорта в расчёте|Simulated export target|יעד יצוא בהדמיה',power,'target_w');
    for(const k of ['pv','charge','discharge','export'])change(kinds[k],energy,k+'_kwh');
    change('Цель SOC к закату|Sunset SOC target|יעד טעינה לשקיעה',pct,'sunset_pct');
    change('SOC к полуночи|Midnight SOC|טעינה בחצות',pct,'end_pct');
  }
  _paintToday(){
    this._paintCurrent();
    if(this._page!==-2||!this._canReport())return;
    const box=this.$('.today'), ctx=this._today||{}, states=this._hass.states||{};
    const config=solarPanelCardConfig(this._config()),lang=['ru','en','he'][this._lang];
    const zone=config.time_zone||this._hass.config?.time_zone;
    const v=this._modelState(ctx.model_entity_id||null);
    const confirmed=v?.active&&!v.legacy;
    const tr=s=>this._t(s),num=(x,n=2)=>x.toLocaleString(lang,{maximumFractionDigits:n});
    const fmt=(x,unit)=>Number.isFinite(x)?num(x)+' '+unit:'—';
    const kw=x=>fmt(x,tr('кВт|kW|קילוואט'));
    const power=x=>x==null?'—':kw(x/1000);
    const read=(id,unit='W')=>this._hass.connected===false?null:modelReading(states,id,unit);
    const match=ctx.soc&&ctx.reserve&&ctx.soc===ctx.reserve;
    const pct=id=>fmt(match||/\.battery_min_soc$/.test(id)?null:read(id,'%'),'%');
    const cap=read('sensor.export_power_limit'),configured=read('number.export_power_limit');
    const limit=states['switch.export_power_limit'];
    const inverter=ctx.export==='sensor.export_power'&&limit?.state==='on'&&!limit.attributes?.restored&&
      cap!=null&&cap===configured?cap:null;
    const status=this._statusText(v),forecast=modelForecast(v,this._lang,zone);
    const until=confirmed?new Date(v.expiry*1000).toLocaleTimeString(lang,
      {timeZone:zone,hour:'2-digit',minute:'2-digit'}):'';
    const metrics=[
      ['Генерация|PV power|ייצור',power(read(config.pv_entity))],
      ['Импорт|Import|יבוא',power(read('sensor.import_power'))],
      ['Экспорт|Export|יצוא',power(read(ctx.export))],
      ['Заряд · SOC|Battery SOC|טעינה · SOC',pct(ctx.soc)],
      ['Резерв|Backup reserve|רזרבה',pct(ctx.reserve)],
      ['Выработка за день|PV energy today|ייצור היום',fmt(read(config.energy_entity,'kWh'),tr('кВт·ч|kWh|קוט״ש'))]
    ];
    const rows=[
      ['Рекомендовано моделью|Model recommendation|המלצת המודל',confirmed?power(v.target):'—'],
      ['Настроено в SEM|SEM base target|יעד בסיס ב־SEM',power(v?.base)],
      ['Действующая цель|Effective target|יעד בפועל',power(v?.effective)]
    ];
    if(confirmed){
      rows.push(['Лимит зарядки · сверка в HA|Charge limit · HA readback|מגבלת טעינה · בדיקה ב־HA',
        v.readback===null?'—':tr(v.readback?'Совпадает|Matches|תואם':'Нет совпадения|No match|אין התאמה')],
        ['План принят до|Plan accepted until|התוכנית אושרה עד',until],
        ['Выгода относительно базы · до 3 дней|Estimate vs base · up to 3 days|אומדן מול הבסיס · עד 3 ימים',
          v.gain.toLocaleString(lang,{style:'currency',currency:'ILS'})]);
    }
    const limits=[
      ['Норматив IEC · эквивалент таблицы|IEC schedule equivalent|הספק מקביל לפי טבלת IEC',kw(ctx.iec_reference_kw)],
      ['Лимит в модели|Model cap|מגבלה במודל',kw(ctx.cap_kw)],
      ['Лимит инвертора · показание|Inverter limit readback|קריאת מגבלת הממיר',power(inverter)],
      ['Физический предел подключения|Physical connection limit|מגבלת חיבור פיזית','—']
    ];
    if(v?.dispatch?.paired&&Object.hasOwn(ctx,'permitted_kw'))
      limits.push(['Разрешённый экспорт в Solar|Permitted export in Solar|יצוא מאושר ב־Solar',
        ctx.permitted_kw>0?kw(ctx.permitted_kw):tr('Не задан · экспорт и утренняя продажа по модели заблокированы|Unset · model export and morning sales blocked|לא הוגדר · יצוא ומכירות בוקר לפי המודל חסומים')]);
    const raw=ctx.adaptive;
    const recent=(time,max)=>{const age=Date.now()-Date.parse(time);return age>=0&&age<max};
    const advice=raw&&this._hass.connected!==false&&read(ctx.reserve,'%')===raw.reserve_pct&&
      read(ctx.soc,'%')!=null&&recent(raw.at,1200000)&&recent(raw.checked,3600000)&&
      (!v?.weather||v.weather==='fresh')?raw:null;
    const valid=v?.policyLive||v?.nightLive;
    const windowId=v?.nightLive?v.dispatch.night_window:v?.dispatch?.window;
    const cost=valid&&windowId&&v.dispatch.revision===ctx.cost?.revision&&windowId===ctx.cost?.window&&
      Number.isFinite(ctx.cost?.expires)&&ctx.cost.expires>Date.now()/1000?ctx.cost:null;
    this._expiry(cost?{deadline:Math.min(v.deadline,cost.expires)}:v,'_todayTimer',()=>this._paintToday());
    const hasCard=ctx.current_plan?.version===1;
    const key=JSON.stringify([lang,v?.on,v?.status,status,forecast,metrics,rows,limits,advice,v?.dispatch,valid,cost,hasCard]);
    if(key===this._todayKey)return;
    this._todayKey=key;
    const add=(parent,tag,cls,value)=>{
      const node=document.createElement(tag);
      node.className=cls;
      if(value!=null)node.textContent=value;
      parent.append(node);
      return node;
    };
    box.replaceChildren();
    const banner=add(box,'section','live-banner');
    banner.hidden=hasCard;
    banner.dataset.mode=v?.nightLive?'night':v?.status||'unknown';
    add(banner,'b','',tr('Управление по модели|Model control|בקרה לפי המודל')+' · '+(v?v.on?'ON':'OFF':'—'));
    add(banner,'h2','',status);
    if(forecast)add(banner,'p','',forecast);
    if(v?.on&&!confirmed&&v.base!=null)
      add(banner,'p','',tr('Базовая цель SEM|SEM base target|יעד בסיס ב־SEM')+' · '+power(v.base));
    if(v?.on&&v.dispatch?.paired){
      const p=v.dispatch,live=p.policy==='verified'&&valid;
      const label=(name,x)=>tr(name)+' '+(x?'ON':'OFF');
      add(banner,'p','',tr('Владелец · Solar Forecast|Owner · Solar Forecast|שליטה · Solar Forecast')+' · '+
        tr('Импорт остаётся ручным|Import stays manual|יבוא ידני'));
      add(banner,'p','',p.confirmed&&valid?
        tr('Утренний разряд подтверждён|Morning discharge confirmed|פריקת בוקר מאושרת'):
        live?[label('Экспорт|Export|יצוא',p.grid),label('Сохранение ночью|Night hold|שמירה בלילה',p.night),
          label('Утренний разряд|Morning discharge|פריקה בבוקר',false)].join(' · '):
          tr('Нет подтверждённого решения на этот интервал|No confirmed decision for this interval|אין החלטה מאושרת לפרק זמן זה'));
      if(live&&cost&&[cost.purchase,cost.missed,cost.wear,cost.battery].every(Number.isFinite)){
        add(banner,'p','',tr('Цена за кВт·ч, ₪|Cost per kWh, ₪|מחיר לקוט״ש, ₪')+' · '+
          tr('Сеть|Grid|רשת')+' '+num(cost.purchase,5)+' · '+tr('Батарея|Battery|סוללה')+' '+num(cost.battery,5)+
          ' = '+tr('упущенная продажа|foregone export|ויתור על יצוא')+' '+num(cost.missed,5)+' + '+
          tr('износ|wear|בלאי')+' '+num(cost.wear,5));
      }
    }else if(v?.on)add(banner,'p','',tr('Новые утренние продажи заблокированы, в том числе на паузе.|New morning sales are blocked, even while paused.|מכירות בוקר חדשות חסומות גם בהשהיה.'));
    const strip=add(box,'div','live-strip');
    for(const [title,value] of metrics){
      const cell=add(strip,'section','');
      add(cell,'small','',tr(title));
      add(cell,'bdi','',value);
    }
    const columns=add(box,'div','live-columns');
    const group=(title,items,help)=>{
      const part=add(columns,'section','');
      add(part,'h2','',tr(title));
      for(const [label,value] of items){
        const row=add(part,'div','live-row');
        add(row,'span','',tr(label));
        add(row,'bdi','',value);
      }
      add(part,'p','',tr(help));
    };
    if(!hasCard)group('Экспорт в сеть|Grid export|יצוא לרשת',rows,confirmed?
      'SEM принял цель. Сверка в HA не подтверждает запись на инверторе. Выгода расчётная.|SEM accepted the target. HA readback cannot confirm an inverter write. The benefit is estimated.|SEM אישר את היעד. קריאת HA אינה מאשרת כתיבה לממיר. התועלת משוערת.':
      'Активный план не подтверждён. Сценарии на месяц доступны в разделе «Оптимизация».|No confirmed active plan. See Optimization for monthly scenarios.|אין תוכנית פעילה מאושרת. תרחישים חודשיים זמינים במיטוב.');
    if(advice?.goal){
      const g=advice.goal,energy=x=>fmt(x,tr('кВт·ч|kWh|קוט״ש'));
      const clock=x=>String(Math.floor(x/60)).padStart(2,'0')+':'+String(x%60).padStart(2,'0');
      const when=g.discount_minute==null?tr('до солнца|until sunshine|עד השמש'):clock(g.discount_minute);
      const label=tr('Запас на закат|Sunset reserve|מלאי בשקיעה')+' · '+g.date;
      group([label,label,label].join('|'),[
        ['Расход дома|House demand|צריכת הבית',energy(g.evening_kwh)+' · '+when],
        ['Дополнительно по счётчикам · P75|Extra from meters · P75|תוספת לפי מונים · P75',advice.high?energy(g.buffer_kwh):'—'],
        ['Утренний расход по полной цене|Full-rate morning load|צריכת בוקר בתעריף מלא',energy(g.morning_home_kwh)],
        ['Запас на облачность · DC|Cloud allowance · DC|רזרבה לעננות · DC',energy(g.risk_dc)],
        ['Нужно к закату · SOC|Sunset SOC needed|טעינה דרושה בשקיעה',fmt(g.sunset_pct,'%')],
        ['Прогноз на закат · SOC|Projected sunset SOC|תחזית טעינה בשקיעה',fmt(g.predicted_sunset_pct,'%')],
        ['Заряд в начале расчёта на день|Opening SOC for this forecast|טעינה בתחילת התחזית',fmt(g.carry_pct,'%')],
        ['Перенос на следующие сутки|SOC carried into next day|טעינה ליום הבא',fmt(g.next_pct,'%')]
      ],advice.load_source==='meters'?
        'Прогноз по счётчикам за 28 дней. P75 учитывает повышенный расход. До указанного времени действует обычная цена.|Based on the last 28 days of meters. P75 allows for higher use. The time marks the next discount.|לפי המונים ב־28 הימים האחרונים. האחוזון ה־75 מוסיף מרווח לצריכה גבוהה. הזמן מציין את ההנחה הבאה.':
        'Недостаточно данных счётчиков. Использована модель нагрузки.|Insufficient meter data. Using modeled demand.|אין די נתוני מונים. נעשה שימוש במודל צריכה.');
      group('Солнечный избыток · расчёт|Solar surplus · simulation|עודפי שמש · חישוב',[
        ['Предел в расчёте|Simulation limit|גבול בחישוב',kw(advice.cap_kw)],
        ['Избыток после потерь · DC|Surplus after losses · DC|עודף אחרי הפסדים · DC',energy(g.surplus_dc)],
        ['С учётом неопределённости|After uncertainty allowance|אחרי מרווח אי־ודאות',energy(g.reliable_dc)],
        ['Свободно сейчас · DC|Available now · DC|מקום כעת · DC',energy(advice.free_dc)],
        ['Ориентир при избытке|Surplus guide|יעד בעודף',fmt(advice.guide,'%')],
        ['Утром для приёма избытка|Morning room target|יעד בוקר לקליטת עודפים',g.surplus_dc>0?fmt(g.morning_pct,'%'):'—'],
        ['Нехватка места после расхода дома|Space needed after home use|מקום חסר אחרי צריכה',energy(g.release_dc)],
        ['Экспорт за горизонт|Horizon export|יצוא לתקופה',energy(advice.export_kwh)+' · '+advice.horizon+' '+tr('дн.|days|ימים')]
      ],advice.permitted?
        'Расчёт не запускает утреннюю продажу. Принятая цель отображается отдельно.|This simulation cannot start morning sales. The accepted target is shown separately.|ההדמיה אינה מפעילה מכירת בוקר. היעד המאושר מוצג בנפרד.':
        'Разрешённый экспорт не задан. Адаптивный расчёт доступен для просмотра. Продажа утром не запускается.|Permitted export is unset. Adaptive preview only, without morning sales.|היצוא המותר לא הוגדר. תחזית דינמית לצפייה בלבד, ללא מכירות בוקר.');
    }
    group('Мощность и ограничения|Power limits|מגבלות הספק',limits,
      'Таблица нормативов и показания инвертора не подтверждают разрешённую мощность подключения.|The schedule and inverter readings do not establish the permitted connection rating.|הטבלה ונתוני הממיר אינם אישור להספק החיבור המותר.');
  }
  _modelState(id=this._modelId){
    const states=this._hass?.states||{};
    return id?modelDisplay(states[id],states,this._hass.connected):null;
  }
  _statusText(state){
    if(!state)return this._t('Нет связи с SEM|SEM unavailable|אין קשר עם SEM');
    const reasons={
      version:'Несовместимые данные SEM и Solar|Incompatible SEM and Solar status|נתוני SEM ו־Solar לא תואמים',
      unconfirmed:'Нет подтверждения плана|Plan unconfirmed|אין אישור לתוכנית',
      no_plan:'Нет плана на сегодня|No valid plan for today|אין תוכנית תקפה להיום',
      scene_wait:'Проверяем режим инвертора|Checking inverter mode|בדיקת מצב הממיר',
      scene_conflict:'Режим изменён извне|External mode change|שינוי מצב חיצוני',
      morning:'Утреннее окно · контроль разряда|Morning discharge window|חלון פריקת בוקר',
      grid_off:'Включите Grid Target в SEM|Enable Grid Target in SEM|הפעילו Grid Target ב־SEM',
      no_source:'Нет связи с моделью|Model unavailable|המודל לא זמין',
      binding:'Проверьте привязку датчиков|Check sensor mapping|בדקו את שיוך החיישנים',
      battery:'Проверьте заряд и резерв|Check charge and reserve|בדקו טעינה ורזרבה',
      telemetry:'Нет свежих показаний|Waiting for readings|ממתינים לנתונים עדכניים',
      tariff:'Проверьте часы скидки|Check discount schedule|בדקו את שעות ההנחה',
      cached:'Осторожный режим · только базовая цель SEM|Conservative mode · SEM baseline only|מצב שמרני · יעד בסיס של SEM בלבד',
      weather:'Нет свежего прогноза|Waiting for forecast|ממתינים לתחזית עדכנית',
      night:'Ждём солнца|Waiting for sunlight|ממתינים לשמש',
      target:'Проверьте цель экспорта|Check export target|בדקו את יעד היצוא',
      forced:'Идёт принудительный режим|Forced mode running|מצב מאולץ פעיל',
      settling:'Выдерживаем интервал между сменами цели|Waiting before changing target|המתנה לפני שינוי יעד',
      restore_unverified:'Лимит зарядки сохранён · точное восстановление не подтверждено|Charge limit unchanged · exact restore unverified|מגבלת הטעינה נשמרה · שחזור מדויק לא אומת',
      write_failed:'Проверьте ошибку SEM|Check SEM error|בדקו שגיאה ב־SEM',
      invalid_plan:'План отклонён|Plan rejected|התוכנית נדחתה'
    };
    const titles={
      manual:'Ручное изменение · управляет SEM|Manual override · SEM control|שינוי ידני · בקרה של SEM',
      off:'Управляет SEM|Direct SEM control|בקרה ישירה של SEM',
      waiting:'Ждём расчёт плана|Waiting for plan|ממתינים לתוכנית',
      restoring:'SEM восстанавливает настройки|SEM is restoring settings|SEM משחזר הגדרות',
      error:reasons.write_failed,unknown:reasons.version
    };
    if(state.active){
      const value=(state.target/1000).toLocaleString(['ru','en','he'][this._lang]);
      if(state.legacy)return this._t('Цель SEM без сверки плана|SEM target, plan unverified|יעד SEM ללא אימות התוכנית')+' · '+value+' '+this._t('кВт|kW|קילוואט');
      return this._t('План действует|Plan active|התוכנית פעילה')+' · '+value+' '+this._t('кВт|kW|קילוואט');
    }
    const detail=modelDetail(state,this._lang);
    if(detail)return detail;
    if(state.blocked&&state.status==='paused')return this._t('Пауза|Paused|השהיה')+' · '+this._t(reasons.restore_unverified);
    if(state.status==='paused'&&state.reason==='cached')return this._t(reasons.cached);
    return this._t(titles[state.status]||'Пауза|Paused|השהיה')+
      (state.status==='paused'?' · '+this._t(Object.hasOwn(reasons,state.reason)?reasons[state.reason]:titles.waiting):'');
  }
  _checkedPlan(data){
    const state=this._modelState(),plan=data.daily_plan;
    if(!data.model_enabled&&!plan?.control&&!state?.on)return plan;
    const day=plan?.days?.[0];
    return state?.active&&data.model_enabled&&plan?.control&&day?.target_w===state.target&&
      (!state.legacy&&day.baseline_w===state.base&&plan.revision===state.revision)&&plan.date===this._siteDay()?plan:null;
  }
  _modelToken(state=this._modelState()){
    // Reading age can change every second. Update the caption without fetching the report again.
    const dispatch=state?.dispatch?{...state.dispatch,telemetry_age:undefined}:null;
    return JSON.stringify([this._modelId,state?.on,state?.status,state?.reason,state?.target,state?.expiry,state?.base,state?.gain,state?.weather,state?.updated,state?.revision,state?.blocked,dispatch]);
  }
  _paintModel(){
    const $=this.$,box=$('#modelControl'),sw=$('#modelSwitch');
    const visible=this._canReport()&&!!this._modelId;
    box.hidden=!visible||this._page!==7;
    if(!visible||![7,0].includes(this._page))return;
    const state=this._modelState(),on=!!state?.on;
    this._modelAge=state?.dispatch?.telemetry_age;
    const label=this._t('Управление по модели|Model control|בקרה לפי המודל');
    this._expiry(state,'_planTimer',()=>this._paintModel());
    const detail=state?.reason==='weather'?modelForecast(state,this._lang,this._config().time_zone||this._hass.config?.time_zone):'';
    const paused=on&&!state.active&&state.base!=null?
      ' · '+this._t('База SEM|SEM base|בסיס SEM')+' '+state.base+' W':'';
    const card=this._page===7&&this._today?.current_plan?.version===1;
    const message=this._modelError?this._t('Команда не подтверждена. Проверьте SEM.|Unconfirmed. Check SEM.|אין אישור. בדקו את SEM.'):
      this._modelBusy?this._t('Ждём подтверждения SEM…|Waiting for SEM…|ממתינים לאישור SEM…'):
      card?this._t('Импорт остаётся под ручным управлением|Import stays under manual control|היבוא נשאר בשליטה ידנית'):
      this._statusText(state)+(detail?' · '+detail:'')+paused;
    if($('#modelStatus').textContent!==message)$('#modelStatus').textContent=message;
    $('#modelTitle').textContent=label;
    sw.disabled=!state||!!this._modelBusy||!(state?.dispatch?.paired?this._hass.callApi:this._hass.callService);
    sw.textContent=state?(on?'ON':'OFF'):'—';
    sw.setAttribute('aria-checked',String(on));
    // Refresh the plan only. Never reset the selected month or billing form.
    const token=this._modelToken(state),port=this._viewPort;
    if(port&&this._modelSeen!==token&&!document.hidden){
      this._modelSeen=token;
      const empty={model_enabled:state?.on===true,daily_plan:null};
      port.postMessage({planUpdate:empty});
      const current=()=>this._viewPort===port&&this._canReport()&&this._modelSeen===token;
      this._hass.callApi('GET','solar_yield_forecast/balance/'+encodeURIComponent(this._config().entry_id)+'/current').then(data=>{
        if(!current())return;
        if(data.model_entity_id!==this._modelId||data.today!==this._reportDay){
          this._loadBalance('current');return;
        }
        port.postMessage({planUpdate:{model_enabled:data.model_enabled,daily_plan:this._checkedPlan(data)}});
      }).catch(()=>{if(current())this._modelSeen=null});
    }
  }
  async _switchModel(){
    const state=this._modelState(),id=this._modelId;
    if(!state||!id||this._page!==7||!this._canReport()||this._modelBusy)return;
    if(!state.on&&!window.confirm(this._t(state.dispatch?.paired?
      'Передать Solar управление экспортом, ночным режимом и утренним разрядом по проверенному плану? Импорт останется ручным. OFF возвращает ручные режимы.|Let Solar manage export, night mode and morning discharge with a verified plan? Import stays manual. OFF restores manual modes.|להעביר ל־Solar את היצוא, מצב הלילה ופריקת הבוקר לפי תוכנית מאומתת? היבוא יישאר ידני. כיבוי מחזיר את המצבים הידניים.':
      'Разрешить дневную цель SEM до выключения? Утренние продажи заблокированы.|Allow daytime SEM targets until OFF? Morning sales stay blocked.|לאפשר יעד יום ב־SEM עד לכיבוי? מכירות בוקר חסומות.')))return;
    this._modelBusy=true;
    this._modelError=false;
    this._paintModel();
    try{
      if(state.dispatch?.paired===true){
        await this._hass.callApi('POST','solar_yield_forecast/balance/'+encodeURIComponent(this._config().entry_id)+'/control',
          {enabled:!state.on,entity:id});
      }else{
        await this._hass.callService('switch',state.on?'turn_off':'turn_on',{entity_id:id});
      }
      for(let n=0;n<30&&this._modelId===id&&this._modelState()?.on===state.on;n++)
        await new Promise(resolve=>setTimeout(resolve,100));
      this._modelError=this._modelId===id&&this._modelState()?.on!==(!state.on);
    }catch{this._modelError=true}
    finally{this._modelBusy=false;this._paintModel()}
  }
  set panel(value){this._panel=value;this._sync();}
  get panel(){return this._panel;}
  set hass(value){this._hass=value;this._sync();}
  get hass(){return this._hass;}
  _config(){return this._panel?.config||{};}
  async _loadBalance(year='current',prior=null){
    if(!this._canReport()||this._page<0)return;
    const $=this.$;
    const entry=this._config().entry_id,user=this._hass.user.id;
    this._viewPort?.close();
    this._viewPort=null;
    this._billsPort?.close();
    if(!this._balance){
      this._balance=document.createElement('div');
      this._balance.className='report';
      $('main').append(this._balance);
    }
    this._modelId=null;this._paintModel();
    const pane=this._balance,choose=$('#year');
    const status=document.createElement('div');
    status.setAttribute('role','status');
    status.className='surface status';
    status.textContent=this._t('Загрузка…|Loading…|בטעינה…');
    pane.replaceChildren(status);
    const active=()=>this._canReport()&&this._balance===pane&&this._hass.user.id===user&&this._config().entry_id===entry;
    try{
      const [res,data]=await Promise.all([
        fetch('/api/solar_yield_forecast/balance.html?v=1.26.0'),
        this._hass.callApi('GET','solar_yield_forecast/balance/'+encodeURIComponent(this._config().entry_id)+'/'+year)
      ]);
      if(!res.ok)throw Error('Balance template unavailable');
      const html=await res.text();
      if(!active()||!pane.contains(status))return;
      choose.replaceChildren();
      if(Number.isFinite(prior)&&prior>=0&&prior<=data.options.capacity&&data.year===this._reportYear+1){
        data.prior_soc_kwh=prior;
      }
      this._backupId=data.reserve_entity||null;
      this._backupState=this._hass.states?.[this._backupId]?.state;
      this._reportYear=data.year;
      this._reportDay=data.today===this._siteDay()?data.today:null;
      this._modelId=/^switch\.[a-z0-9_]+$/.test(data.model_entity_id)?data.model_entity_id:null;
      this._modelSeen=this._modelToken();
      this._modelError=false;
      this._paintModel();
      this._paintCurrent();
      data.daily_plan=this._checkedPlan(data);
      delete data.model_entity_id;
      const now=Number(data.today.slice(0,4));
      for(let i=now+1;i>=Math.max(2000,Math.min(now-10,Number(data.options.commissioned?.slice(0,4)||now)));i--)
        choose.add(new Option(String(i),String(i),false,i===data.year));
      const frame=document.createElement('iframe');
      frame.setAttribute('sandbox','allow-scripts');
      frame.title='Solar Yield Forecast';
      const payload=JSON.stringify({...data,lang:this._lang,dark:this._isDark()}).replaceAll('<','\\u003c');
      frame.srcdoc=html.replace('/*SOLAR_UI*/',()=>SOLAR_UI)
        .replace('/*SOLAR_PAGE*/0',String(Math.max(0,this._page)))
        .replace('/*BALANCE_DATA*/null',()=>payload);
      // A dedicated port keeps billing data scoped to this admin frame.
      const key='solar-yield-bills:'+user+':'+entry;
      frame.addEventListener('load',()=>{
        if(!active()||!pane.contains(frame))return;
        const view=new MessageChannel();
        this._viewPort=view.port1;
        this._paintModel();
        this._viewPort.onmessage=({data})=>{
          if(active()&&pane.contains(frame)&&this._page>=0&&Number.isInteger(data?.page)&&data.page>=0)this._navigate(data.page,true);
        };
        frame.contentWindow.postMessage('syf-view','*',[view.port2]);
        this._sendView();
        const {port1,port2}=new MessageChannel();
        this._billsPort=port1;
        let simBusy=false;
        port1.onmessage=async({data:request})=>{
          if(!active()||!pane.contains(frame))return;
          if(request?.adaptiveMonth!==undefined){
            // A single read-only computation on this report's administrator port.
            // The frame cannot choose a URL, entity, HA action or year.
            const q=request.adaptiveMonth,seq=request.seq;
            if(!Number.isSafeInteger(seq)||!this._canReport()||simBusy||
               !Number.isInteger(q?.month)||q.month<1||q.month>12||
               !Number.isFinite(q.opening)||!Number.isFinite(q.cap)||
               !Array.isArray(q.days)||q.days.length>31||q.days.some(day=>!Array.isArray(day)||
                  day.length>100||day.some(row=>!Array.isArray(row)||row.length!==2||!row.every(Number.isFinite))))return;
            simBusy=true;
            let preview=null;
            try{
              preview=await this._hass.callApi('POST','solar_yield_forecast/balance/'+encodeURIComponent(entry)+'/'+data.year,
                {month:q.month,opening:q.opening,cap:q.cap,days:q.days,high:data.load_high_profiles?.[q.month-1]??data.load_high??null});
            }catch{}finally{simBusy=false}
            if(active()&&this._canReport()&&pane.contains(frame))port1.postMessage({preview,seq});
            return;
          }
          if(request?.paybackYear!==undefined){
            const y=request.paybackYear,start=data.options.commissioned;
            const first=Number(start?.slice(0,4));
            const last=Math.max(now+1,first+Number(!start?.endsWith('-01-01')));
            if(!Number.isInteger(y)||!first||y<Math.max(2000,first)||y>Math.min(2100,last))return;
            try{
              const r=await this._hass.callApi('GET','solar_yield_forecast/balance/'+encodeURIComponent(entry)+'/'+y);
              // Send only the inputs for this comparison across the existing admin port.
              const fields=['year','today','rates','targets','grid','pv','forecast','profiles','climate','seasons',
                'day_offsets','offset','clocks','timeline','tariff_windows','load_profiles','load_profile',
                'reserve_pct','reserve_source'];
              const report=Object.fromEntries(fields.map(k=>[k,r[k]]));
              if(active()&&pane.contains(frame))port1.postMessage({paybackYear:y,report});
            }catch{if(active())port1.postMessage({paybackYear:y,report:null});}
            return;
          }
          const year=request.year;
          if(Number.isInteger(year)&&year>=2000&&year<=now){
            try{
              const report=await this._hass.callApi('GET','solar_yield_forecast/balance/'+encodeURIComponent(entry)+'/'+year);
              if(active())port1.postMessage({year,report:{grid:report.grid,rates:report.rates,targets:report.targets}});
            }catch{port1.postMessage({year,report:null});}
            return;
          }
          try{
            if(Array.isArray(request.save))localStorage.setItem(key,JSON.stringify(request.save));
            port1.postMessage({saved:JSON.parse(localStorage.getItem(key)||'[]'),
              notice:request.save?'Сохранено|Saved|נשמר':''});
          }catch{port1.postMessage({notice:'Локальное хранилище недоступно|Browser storage unavailable|אין גישה לאחסון מקומי'});}
        };
        if(active())frame.contentWindow.postMessage('syf-bills','*',[port2]);
      },{once:true});
      status.remove();pane.append(frame);
    }catch{
      status.textContent=this._t('Не удалось загрузить баланс. Нажмите «Обновить».|Could not load energy balance. Select Refresh.|טעינת המאזן נכשלה. לחצו על רענון.');
    }
  }
  _openSettings(){
    history.pushState(null,'','/config/integrations/integration/solar_yield_forecast');
    window.dispatchEvent(new Event('location-changed'));
  }
  _sync(){
    if(!this._hass)return;
    const $=this.$;
    const identity=JSON.stringify([this._hass.user?.id,this._config().entry_id]);
    if(!this._canReport()||this._identity!==identity){
      this._today=this._todayKey=this._todayRequest=null;
      $('.today').replaceChildren();
      this._currentKey=this._todaySeen=null;
      $('#currentPlan').replaceChildren();
      $('.plan-wrap').hidden=true;
      clearTimeout(this._currentTimer);
      clearTimeout(this._todayTimer);clearTimeout(this._planTimer);
      this._balance?.remove();
      this._balance=null;
      this._reportDay=null;
      this._modelId=null;this._modelError=false;
      this._backupId=null;
      this._reportYear=null;
      this._page=-1;
      this._viewPort?.close();
      this._viewPort=null;
      this._billsPort?.close();
      $('#year').replaceChildren();
      this._identity=identity;
    }
    if(this._backupId)this._checkPlanDate();
    if(this._modelId){
      const state=this._modelState();
      if(this._modelSeen!==this._modelToken(state)){this._modelError=false;this._paintModel()}
      else if(this._modelAge!==state?.dispatch?.telemetry_age)this._paintModel();
    }
    const config=solarPanelCardConfig(this._config());
    const signature=JSON.stringify(config);
    if(!this._card){
      this._card=document.createElement('solar-comparison-card');
      this._card.setAttribute('embedded','');
      $('.forecast').prepend(this._card);
    }
    if(this._signature!==signature){
      this._card.setConfig(config);
      this._signature=signature;
    }
    const wasDark=this._card._dark;
    this._card._dark=this._isDark();
    this._card.hass=this._hass;
    if(wasDark!==this._card._dark)this._card._root.querySelector('ha-card')?.classList.toggle('dark',this._card._dark);
    const language=this._lang=['ru','en','he'].indexOf(this._card._language());
    const help=$('.guide');
    const uiKey=JSON.stringify([language,this._card._languageChoice(),identity,this._canReport(),!!this._hass.user?.is_admin,this._isDark(),config.title]);
    if(uiKey!==this._uiKey){
      this._uiKey=uiKey;
      this._paintShell();
      this._sendView();
    }
    this._paintToday();
    if(this._today?.current_plan?.version===1&&this._todaySeen!==this._todayToken())this._loadToday();
    help.dir=language===2?'rtl':'ltr';
    help.querySelector('summary').textContent=['Как читать прогноз','Reading the forecast','איך לקרוא את התחזית'][language];
    help.querySelector('p').textContent=[
      'Мощность в кВт показывает, сколько станция выдаёт в данный момент. Выработка в кВт·ч — энергия за выбранный период. Текущий прогноз обновляется вместе с погодой. Для проверки точности сравните сохранённый прогноз с показаниями за тот же день.',
      'Power in kW is the output at a given moment. Energy in kWh is the total over a period. The live forecast changes with weather updates. Compare the saved forecast with readings for the same day to check accuracy.',
      'הספק בקילוואט הוא הייצור ברגע מסוים. אנרגיה בקוט״ש היא הסכום לתקופה. התחזית מתעדכנת עם מזג האוויר. לבדיקת הדיוק יש להשוות תחזית שמורה למדידות מאותו יום.'
    ][language];
    if(!this._dashboardStarted){
      this._dashboardStarted=true;
      this._ensureManagedDashboard().catch(error=>console.warn('Solar Yield Forecast: dashboard setup failed',error));
    }
  }
  async _ensureManagedDashboard(){
    if(!this._hass?.user?.is_admin)return;
    const raw=await this._hass.connection.sendMessagePromise({type:'lovelace/dashboards/list'});
    const dashboards=Array.isArray(raw)?raw:(raw?.dashboards||[]);
    const managed=solarManagedDashboardConfig(this._config());
    const existing=dashboards.find(item=>item.url_path===SOLAR_MANAGED_DASHBOARD);
    if(!existing){
      await this._hass.connection.sendMessagePromise({
        type:'lovelace/dashboards/create',
        url_path:SOLAR_MANAGED_DASHBOARD,
        title:'Solar Yield Forecast',
        icon:'mdi:solar-power-variant',
        show_in_sidebar:false,
        require_admin:false
      });
      await this._hass.connection.sendMessagePromise({
        type:'lovelace/config/save',url_path:SOLAR_MANAGED_DASHBOARD,config:managed
      });
      return;
    }
    try{
      const current=await this._hass.connection.sendMessagePromise({
        type:'lovelace/config',url_path:SOLAR_MANAGED_DASHBOARD
      });
      const card=current?.views?.[0]?.cards?.[0];
      if(!Array.isArray(current?.views)||card?.solar_yield_forecast_managed===true){
        await this._hass.connection.sendMessagePromise({
          type:'lovelace/config/save',url_path:SOLAR_MANAGED_DASHBOARD,config:managed
        });
      }
    }catch(_){
      await this._hass.connection.sendMessagePromise({
        type:'lovelace/config/save',url_path:SOLAR_MANAGED_DASHBOARD,config:managed
      });
    }
  }
}
if(!customElements.get(SOLAR_PANEL_TAG))customElements.define(SOLAR_PANEL_TAG,SolarYieldForecastPanel);
