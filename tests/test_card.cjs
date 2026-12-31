const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source=fs.readFileSync('custom_components/solar_yield_forecast/frontend/solar-comparison-card.js','utf8');
const ctx={HTMLElement:class{},customElements:{get(){},define(){}},window:{}};
vm.createContext(ctx);vm.runInContext(source,ctx);
const row=(minutes,state)=>({last_updated:new Date(minutes*60000).toISOString(),state:String(state)});
test('language modes follow HA locale and use safe fallback',()=>{
 assert.equal(ctx.solarLanguage({locale:{language:'he-IL'},language:'ru'},'auto'),'he');
 assert.equal(ctx.solarLanguage({language:'en'},'ru'),'ru');
 assert.equal(ctx.solarLanguage({language:'de'},'auto'),'en');
 assert.equal(ctx.solarTranslate('Фиксированный прогноз','en'),'Fixed forecast');
 assert.equal(ctx.solarTranslate('Месяц','he'),'חודש');
 assert.equal(ctx.solarTranslate('Факт: 93.2 кВт·ч','en'),'Actual: 93.2 kWh');
 assert.equal(ctx.solarTranslate('Солнечные панели','ru'),'Солнечные панели');
});
test('accuracy empty state hides inert table and meaningless counters',()=>{
 const html=vm.runInContext(`SolarComparisonCard.prototype._accuracy.call({_hass:{states:{e:{attributes:{}}}},config:{day_forecast_entity:'e'},_timeZone:()=>'UTC'},s=>s)`,ctx);
 assert.match(html,/Пока нет завершённых дней/);
 assert.doesNotMatch(html,/<table|data-cohort|WAPE/);
});
test('forecast accuracy starts at seven days and still supports thirty',()=>{
 const render=vm.runInContext(`(days)=>{
  const day=solarShift(solarDay(new Date(),'UTC'),-1);
  const attrs={forecast_ledger_history:[{date:day,kind:'day_ahead',completed:true,kwh:80,actual_kwh:70}],forecast_ledger_summary:{day_ahead_7:{wape_percent:10,samples:7},day_ahead_30:{wape_percent:6.2,samples:30}}};
  const card={_hass:{states:{e:{attributes:attrs}}},config:{day_forecast_entity:'e'},_timeZone:()=>'UTC',_accuracyDays:days};
  return SolarComparisonCard.prototype._accuracy.call(card,s=>s);
 }`,ctx);
 assert.match(render(),/data-accuracy-days="7" aria-pressed="true"/);
 assert.match(render(),/Дней: 7/);
 assert.match(render(30),/data-accuracy-days="30" aria-pressed="true"/);
 assert.match(render(30),/Дней: 30/);
});
test('historical originals preserve priority, zero, gaps and explicit cohorts',()=>{
 const attrs={forecast_ledger_history:[{date:'2020-01-01',kind:'morning',kwh:8},{date:'2020-01-01',kind:'day_ahead',kwh:10},{date:'2020-01-02',kind:'day_ahead',kwh:0}],legacy_forecast_history:[{date:'2020-01-01',kind:'legacy',kwh:90}]};
 assert.equal(ctx.solarHistoricalDays(attrs)['2020-01-01'].kwh,10);
 assert.equal(ctx.solarHistoricalDays(attrs)['2020-01-02'].kwh,0);
 assert.equal(ctx.solarHistoricalDays(attrs)['2020-01-03'],undefined);
 assert.equal(ctx.solarHistoricalDays(attrs,'legacy')['2020-01-01'],undefined);
 assert.equal(ctx.solarHistoricalDays(attrs,'morning')['2020-01-02'],undefined);
});
test('period graphs compare only matched complete days and keep late/legacy labels',()=>{
 const result=vm.runInContext(`(()=>{
 const attrs={daily_actuals:{'2020-01-01':20,'2020-01-02':40,'2020-01-03':5},daily_forecast:[],forecast_ledger_history:[{date:'2020-01-01',kind:'day_ahead',kwh:10},{date:'2020-01-02',kind:'late_start',kwh:50}],legacy_forecast_history:[{date:'2020-01-03',kind:'legacy',kwh:6,lead_days:1,late:false}]};
 const c={_hass:{states:{test:{attributes:attrs}}},config:{day_forecast_entity:'test'},_selected:'2020-01-15',_period:'month',_visible:[true,true,true],_timeZone:()=>'UTC',getBoundingClientRect:()=>({width:850})};
 return SolarComparisonCard.prototype._energySvg.call(c);
 })()`,ctx);
 assert.equal((result.match(/data-historical="true"/g)||[]).length,2);
 assert.match(result,/завершённым дням: 1/);
 assert.match(result,/Прогноз: 10.0 кВт·ч · Факт: 20.0/);
 assert.doesNotMatch(result,/Прежних снимков/);
 assert.match(result,/нет данных/);
});
test('custom reversed interval is rejected rather than summed',()=>{
 const result=vm.runInContext(`SolarComparisonCard.prototype._energySvg.call({_hass:{states:{test:{attributes:{}}}},config:{day_forecast_entity:'test'},_selected:'2020-01-01',_period:'range',_rangeStart:'2020-02-01',_rangeEnd:'2020-01-01',_timeZone:()=>'UTC'})`,ctx);
 assert.match(result,/Начало интервала/);
});
test('time weighting rather than sample count; energy units',()=>{
 const result=ctx.solarQuarterHours([row(0,1000),row(1,3000),row(2,3000)],'W',900000);
 assert.equal(result.length,1);assert.equal(result[0].power_w,43000/15);
 assert.ok(Math.abs(result[0].energy_kwh-43/60)<1e-9);
});
test('unavailable gaps up to ten minutes are linearly interpolated',()=>{
 const flat=ctx.solarQuarterHours([row(0,1000),row(5,'unavailable'),row(10,1000)],'W',900000);
 assert.equal(flat.length,1);assert.equal(flat[0].power_w,1000);
 const rising=ctx.solarQuarterHours([row(0,1000),row(5,'unknown'),row(15,3000)],'W',900000);
 assert.equal(rising.length,1);assert.ok(Math.abs(rising[0].power_w-1666.6666666666667)<1e-9);
});
test('unavailable gaps longer than ten minutes still break coverage',()=>{
 assert.equal(ctx.solarQuarterHours([row(0,1000),row(2,'unavailable'),row(13,1000)],'W',900000).length,0);
});
test('kW and partial intervals',()=>{
 assert.equal(ctx.solarQuarterHours([row(0,4)],'kW',900000)[0].energy_kwh,1);
 assert.equal(ctx.solarQuarterHours([row(0,4)],'kW',899999).length,0);
});
test('bundled and manual cards are identical',()=>assert.equal(source,fs.readFileSync('solar-comparison-card.js','utf8')));

test('smooth curves preserve knots, bounds and input measurements',()=>{
 const points=[[0,0],[.25,1000],[.5,9000],[.75,9100],[1,200],[1.25,0],[1.5,0]];
 const original=JSON.stringify(points), identity=x=>x;
 const path=ctx.solarSmoothPath(points,identity,identity);
 const curves=[...path.matchAll(/C([\d., -]+)/g)].map(m=>m[1].trim().split(/[ ,]+/).map(Number));
 assert.equal(curves.length,points.length-1);
 for(let i=0;i<curves.length;i++){
   const [x1,y1,x2,y2,x3,y3]=curves[i], [x0,y0]=points[i];
   assert.equal(x3,points[i+1][0]); assert.equal(y3,points[i+1][1]);
   let previous=y0;
   for(let j=0;j<=100;j++){
     const t=j/100,u=1-t,y=u*u*u*y0+3*u*u*t*y1+3*u*t*t*y2+t*t*t*y3;
     assert.ok(y>=Math.min(y0,y3)-.01 && y<=Math.max(y0,y3)+.01);
     assert.ok(y3>=y0 ? y>=previous-.01 : y<=previous+.01);previous=y;
   }
   assert.ok(x1>=x0 && x2<=x3);
 }
 assert.equal(JSON.stringify(points),original);
});

test('smoothing never joins gaps; linear opt-out and isolated points work',()=>{
 const points=[[0,0],[.25,200],[1,300],[1.25,0],[2,0]],id=x=>x;
 const path=ctx.solarSmoothPath(points,id,id);
 assert.equal((path.match(/M/g)||[]).length,3);
 assert.equal((path.match(/C/g)||[]).length,2);
 const linear=ctx.solarSmoothPath(points,id,id,false);
 assert.ok(!linear.includes('C'));assert.equal((linear.match(/L/g)||[]).length,2);
 assert.equal(ctx.solarSmoothPath([],id,id),'');
});

test('today fill closes each observed section without filling gaps or future time',()=>{
 const points=[[8,1000],[8.25,2000],[9,3000],[9.25,1000]],id=x=>x;
 const area=ctx.solarSmoothPath(points,id,id,true,0);
 assert.equal((area.match(/M/g)||[]).length,2);
 assert.equal((area.match(/Z/g)||[]).length,2);
 assert.match(area,/L8.25,0.00 L8.00,0.00 Z M9.00/);
 assert.ok(area.endsWith('L9.25,0.00 L9.00,0.00 Z'));
 assert.equal(ctx.solarSmoothPath([],id,id,true,0),'');
});

test('calendar navigation clamps month/year and handles leap years',()=>{
 assert.equal(ctx.solarShift('2026-01-31',1,'month'),'2026-02-01');
 assert.equal(ctx.solarShift('2024-02-29',1,'year'),'2025-01-01');
 assert.equal(ctx.solarShift('2026-10-23',-7),'2026-10-16');
});
test('Israel calendar midnight respects the DST transition',()=>{
 assert.equal(new Date(ctx.solarMidnight('2026-10-24')).toISOString(),'2026-10-23T21:00:00.000Z');
 assert.equal(new Date(ctx.solarMidnight('2026-10-26')).toISOString(),'2026-10-25T22:00:00.000Z');
 assert.equal(ctx.solarMidnight('2026-10-26')-ctx.solarMidnight('2026-10-25'),25*3600000);
});
test('configured site timezone controls calendar boundaries',()=>{
 assert.equal(new Date(ctx.solarMidnight('2026-03-07','America/New_York')).toISOString(),'2026-03-07T05:00:00.000Z');
 assert.equal(new Date(ctx.solarMidnight('2026-03-09','America/New_York')).toISOString(),'2026-03-09T04:00:00.000Z');
 assert.equal(vm.runInContext("solarDay(new Date('2026-01-01T01:00:00Z'),'America/Los_Angeles')",ctx),'2025-12-31');
});

test('late history response cannot replace a newer selected date',async()=>{
 const Card=vm.runInContext('SolarComparisonCard',ctx),card=new Card();
 card.config={pv_entity:'sensor.pv'};card._period='day';card._selected='2026-10-20';card._render=()=>{};
 const pending=[];card._hass={states:{},callApi:(method,url)=>url.startsWith('solar_yield_forecast/profile/')
   ? Promise.resolve({points:[]}) : new Promise(resolve=>pending.push(resolve))};
 const first=card._fetch();card._selected='2026-10-21';const second=card._fetch();
 pending[1]([[{state:'2000'}]]);await second;
 pending[0]([[{state:'1000'}]]);await first;
 assert.equal(card._history[0].state,'2000');assert.equal(card._loading,false);
});

test('selected day fetch requests its calculated forecast profile',async()=>{
 const Card=vm.runInContext('SolarComparisonCard',ctx),card=new Card(),calls=[];
 card.config={pv_entity:'sensor.pv'};card._period='day';card._selected='2026-10-27';card._render=()=>{};
 card._hass={states:{},callApi:async(method,url)=>{calls.push(url);return url.startsWith('solar_yield_forecast/profile/')
   ? {points:[{time:'2026-10-27T12:00:00+02:00',power_w:5000}]} : [];}};
 await card._fetch();
 assert.ok(calls.includes('solar_yield_forecast/profile/2026-10-27'));
 assert.equal(card._forecast[0].power_w,5000);
});


test('fractional zoom ticks are short HH:mm labels',()=>{
 for(const hour of [8.389241211,12.99999,23.999999,0,24])assert.match(ctx.solarTimeLabel(hour),/^\d{2}:\d{2}$/);
 assert.equal(ctx.solarTimeLabel(8.5),'08:30');
 assert.equal(ctx.solarTimeLabel(23.999999),'24:00');
});

test('managed dashboard always contains a valid views array and exact entities',()=>{
 const config=ctx.solarManagedDashboardConfig({
   title:'Roof',pv_entity:'sensor.real_pv',energy_entity:'sensor.real_energy',
   forecast_entity:'sensor.profile',day_forecast_entity:'sensor.today',time_zone:'Asia/Jerusalem'
 });
 assert.ok(Array.isArray(config.views));assert.equal(config.views.length,1);
 assert.equal(config.views[0].type,'panel');assert.equal(config.views[0].cards.length,1);
 const card=config.views[0].cards[0];
 assert.equal(card.type,'custom:solar-comparison-card');
 assert.equal(card.pv_entity,'sensor.real_pv');assert.equal(card.energy_entity,'sensor.real_energy');
 assert.equal(card.forecast_entity,'sensor.profile');assert.equal(card.day_forecast_entity,'sensor.today');
 assert.equal(card.solar_yield_forecast_managed,true);
});

test('sidebar application exposes integration settings to administrators',()=>{
 assert.match(source,/class SolarYieldForecastPanel/);
 assert.match(source,/\/config\/integrations\/integration\/solar_yield_forecast/);
 assert.match(source,/class="settings action"/);
 assert.match(source,/settings\.hidden=!this\._hass\.user\?\.is_admin/);
 assert.doesNotMatch(source,/class="recalculate action"/);
 assert.doesNotMatch(source,/callService\('button','press'/);
});

test('hourly deviations keep the two cohorts separate and omit incomplete hours',()=>{
 const html=vm.runInContext(`(()=>{
   const Card=SolarComparisonCard,card=new Card();
   card._selected='2026-11-28';
   card._timeZone=()=>'UTC';card._language=()=>'en';
   const start=Date.parse('2026-11-28T10:00:00Z');
   const times=Array.from({length:8},(_,i)=>start+450000+i*900000);
   const points=power_w=>times.map(t=>({time:new Date(t).toISOString(),power_w}));
   card._snapshots={
     day_ahead:{points:points(8000)},
     morning:{points:points(3000)},
   };
   card._measuredPower=new Map(times.slice(0,7).map(t=>[t,4000]));
   return card._hourlyComparison();
 })()`,ctx);
 assert.match(html,/7\/96/);
 assert.match(html,/<td>4\.00<\/td><td><bdi>-4\.00<\/bdi><\/td><td><bdi>\+1\.00/);
 assert.match(html,/<td>—<\/td><td><bdi>—<\/bdi><\/td><td><bdi>—/);
});

// Run the very same frontend functions used inside the admin iframe.
function balanceModel(year=2026,commissioned=null){
 const script=fs.readFileSync('custom_components/solar_yield_forecast/frontend/balance.html','utf8').split('<script>')[1];
 const src=script.split('const card =')[0]+script.slice(script.indexOf('function monthData('),script.indexOf('const helpText='));
 const fixture={
   year,today:'2026-12-15',hour:16,offset:Array(12).fill(3),latitude:31.07,longitude:35.03,
   groups:[[21,10,290,14.07],[10,30,290,6.7],[10,15,30,6.7],[5,30,30,3.35],[2,30,130,1.34]],
   grid:{},pv:{},forecast:{},targets:Array(12).fill(3006),
   rates:Array(12).fill({price:.48,bonus:.06,fine:.1,day:.64,night:.53,start:23,end:7,week0:true,week1:true,week2:true,week3:true,week4:true}),
   options:{load:38,capacity:40,peak_dc:2,noon_load:2,eff:90,limit:10,usable:36,inverter:25,cap:15,wear:.06,annual:0,fade:0}
 };
 fixture.options.commissioned=commissioned;
 return vm.runInNewContext(src.replace('/*BALANCE_DATA*/null','fixture')+';({rate,dispatch,compareMonth,sim,paybackSeries,recoveryPeriod,recoverySummary,summarizeYear,benefit,household,solar,solarGeometry,energyCurve,data,c,monthlyCache,selectSurplus,monthPeaks,invoicePeriod,monthData,physicalSlot,clockLabels,measuredHours,planMorning,configureMorning,scheduledStep,rankModes,semAdvice,selectRecommended,modelChoice,modelChoices,morningSchedule,openingSoc,usableFor,socFraction,inventoryRate,invalidateFrom,meterHours,modelLoad,loadSource,setMonth:m=>M=m})',{fixture},{timeout:2000});
}
test('DC surplus charges storage above AC cap, with full and power-limited cases',()=>{
 const {dispatch,c}=balanceModel();
 for(const pv of [25,26]){
   const flow=dispatch(pv,2,0,.25,6,false,{});
   assert.equal(flow.exp*4,15);
   assert.equal(flow.charge*4,pv-17);
   assert.equal(flow.rescued,flow.charge);
   assert.equal(flow.loss,0);
   assert.equal(dispatch(pv,2,36,.25,6,false,{}).loss*4,pv-17);
   assert.equal(dispatch(pv,2,0,.25,1,false,{}).loss*4,pv-17);
 }
 assert.equal(c.charge_kw,28);
 assert.equal(dispatch(30,2,0,.25,0,false,{}).charge*4,28);
 assert.equal(dispatch(0,2,0,.25,5,true,{}).charge*4,25);
 assert.equal(dispatch(0,20,36,.25,0,false,{}).out*4,10);
 c.charge_kw=5;
 assert.equal(dispatch(26,2,0,.25,6,false,{}).loss*4,4);
 assert.equal(dispatch(14,2,0,.25,6,false,{}).charge,0);
});
test('summer comparison respects load, energy conservation, wear and a common baseline',()=>{
 const {household,solar,compareMonth}=balanceModel();
 assert.ok(Math.abs(Array.from({length:96},(_,i)=>household(i/4)/4).reduce((a,b)=>a+b)-38)<1e-6);
 assert.ok(Math.max(...solar(6,0).map(x=>x.pv))>17);
 const v=compareMonth(6);
 assert.equal(v.measured,false);
 for(const x of v.choices){
   assert.ok(Math.abs(x.pv+x.imp+x.out-x.load-x.charge-x.exp)<1e-6);
   assert.ok(Math.abs(x.rescued+x.fromGrid+x.diverted-x.charge)<1e-6);
   assert.ok(v.best.net>=x.net-1e-6);
 }
 assert.ok(v.best.net>v.current.net);
 assert.ok(v.choices.find(x=>x.s===6).rescued>v.current.rescued);
});
test('closed month keeps measured grid directions and drops to a labeled model for gaps',()=>{
 const {data,compareMonth,monthlyCache}=balanceModel();
 for(let d=1;d<=30;d++)data.grid['2026-11-'+String(d).padStart(2,'0')]={
   hours:24,flows:Array.from({length:24},(_,h)=>[h,1,2,0,0,1])};
 const v=compareMonth(10);
 assert.equal(v.measured,true);
 assert.equal(v.current.exp,720);
 assert.equal(v.current.imp,1440);
 assert.equal(v.current.net,v.no.net);
 data.grid['2026-11-02'].flows.pop();
 monthlyCache.clear();
 assert.equal(compareMonth(10).measured,false);
});
test('payback uses the actual commissioning month and does not fabricate a crossing',()=>{
 const {paybackSeries}=balanceModel();
 const values=Array(12).fill(0);values[8]=100;
 assert.equal(paybackSeries(100,values,8).months,1);
 assert.equal(paybackSeries(100,values,9).months,12);
 assert.equal(paybackSeries(2000,values,8).months,null);
});

test('partial first year uses the operating prefix once and the same next year from either tab',()=>{
 const {recoverySummary,recoveryPeriod,c}=balanceModel(2026,'2026-09-01');
 const period=recoveryPeriod('2026-09-01','2026-12-31');
 const rows=(year,amounts)=>({rows:amounts.map((n,i)=>n===null?null:{
   current:{net:n},best:{net:n+5},no:{net:n-20},closed:year===2026&&i<11,
 })});
 const first=rows(2026,[...Array(8).fill(null),100,200,300,400]);
 const full=rows(2027,Array.from({length:12},(_,i)=>100+i*10));
 const source=new Map([[2026,first],[2027,full]]);
 const summary=(y,scope=0)=>recoverySummary(source,period,y,scope,1200);
 c.fade=10;
 const a=summary(2026),b=summary(2027);
 assert.equal(a.calendar.length,4);
 assert.equal(a.left.since,600);
 assert.equal(a.left.elapsed,600);
 assert.equal(b.elapsed.length,0);
 assert.equal(a.left.calendar,1000);
 assert.equal(a.left.annual,1860);
 assert.equal(b.left.calendar,1860);
 assert.equal(a.right.annual,1920);
 assert.equal(a.left.series.months,6);
 assert.deepEqual(a.left.series,b.left.series);
 assert.deepEqual(Array.from(a.left.series.flows.slice(0,13)),[100,200,300,400,100,110,120,130,140,150,160,170,162]);
 assert.equal(a.left.series.points[5],-100);
 assert.equal(a.left.series.points[6],10);
 assert.equal(summary(2026,1).left.annual,240);
 assert.equal(summary(2026,1).right.annual,300);
 assert.equal(summary(2026,2).left.annual,1620);
 assert.deepEqual(summary(2026,2).left,summary(2026,2).right);
 assert.equal(recoverySummary(source,period,2026,0,0).left.series,null);
 assert.throws(()=>recoverySummary(new Map([[2026,first],[2027,rows(2027,[9])]]),period,2026,0,1));
});

test('launch day clips meter hours, quota and expenses, including the December boundary',()=>{
 const {data,c,compareMonth,monthlyCache}=balanceModel(2025,'2025-12-31');
 c.annual=365;
 data.targets[11]=310;
 data.grid['2025-12-30']={hours:24,flows:Array(24).fill([0,1000,0,0,0,1000])};
 data.grid['2025-12-31']={hours:24,flows:Array.from({length:24},(_,h)=>[h,1,0,0,0,1])};
 assert.equal(compareMonth(10),null);
 const last=compareMonth(11);
 assert.ok(last.measured&&last.partial&&last.closed);
 assert.equal(last.from,'2025-12-31');
 assert.equal(last.current.exp,24);
 assert.equal(last.current.regular,10);
 assert.ok(Math.abs(last.current.net-(24*.48+10*.06-1))<1e-9);
 assert.ok(![-1,1].includes(last.best.s));
 data.grid['2025-12-31'].flows[5][3]=null;
 monthlyCache.clear();
 const gap=compareMonth(11);
 assert.ok(!gap.measured&&gap.closed);
 assert.equal(gap.current.usage.fallback,4);
 assert.equal(gap.current.usage.meter,23*4);
});

test('partial modeled launch excludes prelaunch energy and cannot choose the storage-free benchmark',()=>{
 const {compareMonth,data,c}=balanceModel(2026,'2026-12-16');
 c.annual=365;
 c.wear=100;
 data.pv['2026-12-04']=99999;
 const result=compareMonth(11);
 assert.equal(result.current.usage.fallback,16*96);
 assert.equal(result.current.opening,0);
 assert.ok(!result.measured&&!result.closed&&result.partial);
 assert.ok(![-1,1].includes(result.best.s));
 assert.ok(Math.abs(result.current.gain-(result.current.baseline-result.current.buy+
   result.current.sale-result.current.fine-16))<1e-7);
 assert.equal(result.best.net,Math.max(...result.choices.filter(x=>x.s!==1).map(x=>x.net)));
});

test('annual simulation isolates SOC, tariffs and caches when crossing into a new calendar year',()=>{
 const {summarizeYear,data,compareMonth,modelChoices}=balanceModel(2026,'2026-12-01');
 const initial=compareMonth(11);
 modelChoices.set(0,{s:6,sell:false});
 const target={...data,year:2027,rates:data.rates.map((r,i)=>({...r,price:i===0?1:.2}))};
 const {rows}=summarizeYear(target,18);
 assert.equal(rows.length,12);
 assert.equal(rows[0].current.opening,10);
 assert.equal(rows[0].current.s,0);
 assert.equal(rows[0].current.basePay,rows[0].current.exp);
 assert.equal(rows[1].current.basePay,rows[1].current.exp*.2);
 assert.equal(rows[1].current.opening,rows[0].current.soc);
 assert.equal(compareMonth(11),initial);
 assert.equal(data.year,2026);
 assert.equal(modelChoices.get(0).s,6);
});

test('negative years, full January launch, year end, no history and anniversary decline',()=>{
 const {paybackSeries,recoveryPeriod,c}=balanceModel();
 assert.equal(recoveryPeriod('2027-01-01','2026-12-31').profile,2027);
 assert.equal(recoveryPeriod('2027-01-02','2026-12-31').profile,2028);
 assert.equal(recoveryPeriod('2026-12-31','2026-12-31').month,11);
 assert.equal(paybackSeries(500,Array(12).fill(-10),0).months,null);
 assert.equal(paybackSeries(500,Array(12).fill(0),0).months,null);
 assert.equal(paybackSeries(500,Array(12).fill(25),0).months,20);
 assert.throws(()=>paybackSeries(500,[1],0));
 c.fade=50;
 const prefix=Array.from({length:14},()=>({amount:10,closed:true}));
 const s=paybackSeries(145,Array(12).fill(10),0,prefix);
 assert.equal(s.points[14],-5);
 assert.equal(s.months,15);
 assert.equal(s.flows[24],2.5);
});

test('surplus mode switches only the simulation and restores the same baseline',()=>{
 const {sim,compareMonth,c,selectSurplus}=balanceModel();
 const initial=compareMonth(6).current;
 selectSurplus(true);
 assert.equal(compareMonth(6).current.s,6);
 assert.equal(sim(6).diverted,0);
 assert.ok(sim(6).rescued>0);
 assert.equal(c.noon_load,2);
 selectSurplus(false);
 assert.deepEqual(compareMonth(6).current,initial);
});
test('site peak uses climate, orientation and heat. Forecast is calibrated only once',()=>{
 function peak(temp,az,calibration=1){
   const {solar,data,c}=balanceModel();
   data.climate={months:Array(12).fill({normal:[6,temp,10],sunny:[8,temp,10]})};
   data.seasons=Array(12).fill({power:calibration,energy:.75});
   c.groups[0][2]=az;
   return Math.max(...solar(6,0).map(v=>v.expected));
 }
 assert.ok(peak(25,290)>peak(40,290));
 assert.notEqual(peak(35,290),peak(35,180));
 assert.ok(Math.abs(peak(35,290,.9)-peak(35,290)*.9)<1e-7);
 const {solar,data}=balanceModel();
 data.calibration=.8;
 data.profiles={'2026-12-16':Array(96).fill(0)};
 data.profiles['2026-12-16'][50]=19;
 assert.equal(solar(11,15)[50].pv,19);
});

test('monthly peak is independent from daily energy calibration and date selector',()=>{
 const {data,monthPeaks,solar}=balanceModel();
 data.calibration=.835;
 data.seasons=Array.from({length:12},()=>({power:1,energy:1}));
 data.seasons[11]={power:.94,energy:.835};
 data.observed={'2026-07-02':{kw:22,time:'13:15'}};
 const july=monthPeaks(6), winter=monthPeaks(11);
 assert.equal(july.expected.kw,july.physical.kw);
 assert.ok(july.physical.kw>winter.physical.kw);
 assert.equal(winter.expected.kw,winter.physical.kw*.94);
 assert.equal(july.actual.day,2);
 assert.equal(july.rows[0].actual,undefined);
 assert.notEqual(july.rows[0].physical.kw,july.rows[25].physical.kw);
 assert.equal(solar(11,0)[48].pv,solar(11,0)[48].ref*.835);
 assert.equal(solar(6,0)[48].pv,solar(6,0)[48].ref);
});

test('bill dates inclusive, partial months, no purchase deduction from payout',()=>{
 const {invoicePeriod,data}=balanceModel();
 data.targets.splice(8,3,2347.5,1780.5,1366.5);
 for(let i=0;i<57;i++){
   const day=new Date(Date.UTC(2026,8,30+i)).toISOString().slice(0,10);
   data.grid[day]={grid_export:80,grid_import:3,cheap:1};
 }
 const run=()=>invoicePeriod('2026-09-30','2026-11-25',{2026:data});
 const b=run();
 assert.equal(b.days,57);
 assert.equal(b.norm,2997.5);
 assert.equal(b.exp,4560);
 assert.equal(b.urbanPay.toFixed(2),'179.85');
 assert.equal(b.payout.toFixed(2),'2368.65');
 assert.equal(b.buy.toFixed(2),'103.17');
 assert.equal(b.net.toFixed(2),'2265.48');
 data.grid['2026-09-30'].grid_import=null;
 assert.equal(run().payout,b.payout);
 assert.equal(run().net,null);
 data.grid['2026-09-30'].grid_export=0;
 assert.equal(run().regular,2997.5-78.25);
 assert.equal(run().payout.toFixed(2),'2325.55');
 delete data.grid['2026-10-25'];
 assert.equal(run().payout,null);
 assert.equal(run().rows[2].exp,2000);
});
test('bill ranges respect leap days, year transitions and historical prices',()=>{
 const {invoicePeriod,data}=balanceModel();
 const years={2024:data,2025:{...data,rates:data.rates.map(r=>({...r,price:.5}))}};
 for(const d of ['2024-02-29','2024-12-31','2025-01-01'])data.grid[d]={grid_export:10,grid_import:0,cheap:0};
 assert.equal(invoicePeriod('2024-02-29','2024-02-29',years).norm,3006/29);
 assert.equal(invoicePeriod('2024-12-31','2025-01-01',years).payout,11);
 assert.equal(invoicePeriod('2024-12-31','2025-01-01',{}).need,2024);
 assert.equal(invoicePeriod('2025-02-29','2025-03-01',years),null);
 assert.equal(invoicePeriod('2025-03-02','2025-03-01',years),null);
 assert.equal(invoicePeriod(data.today,data.today,years),null);
});

test('forecast-guided sale leaves 10 percent or only the required space, with home priority',()=>{
 const {planMorning,scheduledStep,c}=balanceModel();
 c.reserve_pct=10;
 const r={day:.64,night:.53};
 function run(soc,peak,n=24,s=6){
   const rows=Array.from({length:n+16},(_,i)=>({pv:i<n?0:peak,load:2,discount:false}));
   const plan=planMorning(rows,.25,soc,s,r,true);
   let sold=0;
   for(let i=0;i<n;i++){
     const a=scheduledStep(plan,i,0,2,soc,.25,s,false,r);
     assert.ok(a.exp<=c.cap/4+1e-8&&a.out<=c.limit/4+1e-8);
     assert.ok(Math.abs(a.out+a.imp-a.exp-.5)<1e-8);
     assert.ok(a.soc>=0);
     sold+=a.exp;soc=a.soc;
   }
   return {soc,sold,plan};
 }
 const full=run(36,28);
 assert.ok(Math.abs(full.soc)<1e-8);
 assert.ok(Math.abs(full.sold-(36*Math.sqrt(.9)-12))<1e-8);
 assert.equal(c.capacity-full.plan.usable,4);
 const partial=run(36,22);
 assert.ok(Math.abs(partial.soc-(36-20*Math.sqrt(.9)))<1e-8);
 assert.equal(run(36,17).sold,0);
 assert.equal(run(10,22).sold,0);
 assert.equal(run(36,28,1).sold,2);
 assert.equal(run(0,28,24,1).sold,0);
 c.limit=28;
 assert.equal(run(36,28,1).sold,15/4);
 c.inverter=12;
 assert.equal(run(36,28,1).sold,10/4);
 c.usable=32;
 assert.equal(run(32,28).plan.usable,32);
});
test('morning sale is opt-in and settles with total exports and wear only once',()=>{
 const {sim,configureMorning,selectSurplus,c}=balanceModel();
 selectSurplus(true);
 const off=sim(5);
 assert.equal(off.morningExport,0);
 configureMorning({enabled:true});
 const on=sim(5);
 assert.ok(on.morningExport>0);
 assert.ok(Math.abs(on.pv+on.out+on.imp-on.load-on.charge-on.exp)<1e-6);
 assert.ok(Math.abs(on.cashNet-(on.baseline-on.buy+on.sale-on.fine-on.out*c.wear))<1e-6);
 assert.equal(on.net,on.cashNet+on.stock);
 assert.ok(on.ds[0].morningExport<=on.opening*Math.sqrt(c.eff/100)+1e-8);
 assert.equal(sim(5,1).morningExport,0);
 // The global flag also changes May's closing balance. Isolate June with
 // the same opening energy, then check normal replay after resetting it.
 assert.equal(sim(5,6,false,off.opening).net,off.net);
 configureMorning({enabled:false});
 assert.equal(sim(5,6,false).net,off.net);
 for(const day of on.detail){
   const first=day.findIndex(h=>h.pv+h.loss>=.025);
   assert.ok(day.slice(first).every(h=>h.morningExport===0));
 }
});
test('recommendation ranks both morning states, excludes reference scenarios and respects selection',()=>{
 const {rankModes,configureMorning,selectSurplus}=balanceModel();
 configureMorning({enabled:true});selectSurplus(true);
 const {rows,references,best,selected}=rankModes(6);
 assert.equal(rows.length,14);
 assert.equal(references.length,3);
 assert.ok(rows.every(x=>![1,2,3].includes(x.s)&&x.net<=best.net+.01));
 assert.equal(rows.filter(x=>x.selected).length,1);
 assert.equal(selected.s,6);
 assert.equal(selected.sell,true);
});
test('night charging cannot refill reserved space or run alongside morning export',()=>{
 const {planMorning,scheduledStep,c}=balanceModel();
 c.reserve_pct=10;
 const r={day:.64,night:.53};
 const rows=Array.from({length:48},(_,i)=>({pv:i<24?0:28,load:2,discount:i<24}));
 for(const initial of [0,36]){
   let soc=initial,sold=0;
   const plan=planMorning(rows,.25,initial,5,r,true);
   for(let i=0;i<24;i++){
     const a=scheduledStep(plan,i,0,2,soc,.25,5,true,r);
     assert.equal(a.charge,0);
     assert.ok(a.exp<=c.cap*.25);
     assert.ok(a.imp===0||a.exp===0);
     sold+=a.exp;soc=a.soc;
   }
   assert.ok(soc<1e-8);
   assert.equal(sold>0,initial>0);
 }
});
test('model honors night start weekday through the last discounted quarter',()=>{
 const {rate,data}=balanceModel(), r=data.rates[0];
 for(let w=0;w<7;w++)for(let i=0;i<96;i++){
   const expected=(i>=92 && w<=4)||(i<28 && w>=1 && w<=5);
   assert.equal(rate(i/4,w,r),expected);
 }
 assert.equal(rate(6,0,{...r,week6:true}),true);
 assert.equal(rate(8,0,{...r,start:8,end:16}),true);
 assert.equal(rate(8,0,{...r,start:8,end:8}),false);
});
test('supplier totals use historical prices even without export, fail closed on missing imports',()=>{
 const {invoicePeriod,data}=balanceModel();
 data.grid['2026-10-31']={grid_import:10,cheap:2};
 data.grid['2026-11-01']={grid_import:20,cheap:14};
 data.rates[10]={...data.rates[10],night:.50816,day:.6352};
 const run=()=>invoicePeriod('2026-10-31','2026-11-01',{2026:data});
 const b=run();
 assert.equal(b.exp,null);
 assert.equal(b.imp,30);
 assert.equal(b.cheap,16);
 assert.equal(b.standard,14);
 assert.equal(b.buy.toFixed(5),(2*.53+8*.64+14*.50816+6*.6352).toFixed(5));
 data.grid['2026-10-31'].cheap=null;
 for(const k of ['buy','cheap','standard','standardCost','discountCost','imp'])assert.equal(run()[k],null);
});

test('real 23/25-hour days, minute splits, missing and repeated clocks',()=>{
 const {sim,data,c,solar}=balanceModel();
 const spring='2026-03-27', autumn='2026-10-25';
 data.clocks={
   [spring]:Array.from({length:92},(_,i)=>15*(i+(i>=8?4:0))),
   [autumn]:Array.from({length:100},(_,i)=>15*(i-(i>=8?4:0)))
 };
 data.tariff_windows={[spring]:[[0,420]],[autumn]:[[90,120]]};
 data.pv[spring]=0; data.pv[autumn]=0;
 c.noon_load=0;c.load=37.8;
 const march=sim(2,1),oct=sim(9,1);
 assert.equal(march.detail[26].length,92);
 assert.equal(oct.detail[24].length,100);
 assert.equal(solar(9,24).filter(x=>x.minute===90).length,2);
 assert.ok(Math.abs(march.ds[26].imp-(37.8-2.7))<1e-7);
 assert.ok(Math.abs(oct.ds[24].imp-(37.8+2.7))<1e-7);
 assert.ok(Math.abs(oct.ds[24].cheap-2.7)<1e-7);
 data.tariff_windows[spring]=[[1377,1382]];
 const split=sim(2,1).ds[26];
 assert.ok(Math.abs(split.cheap-(3*2.7+2*.7)/60)<1e-8);
 assert.ok(Math.abs(split.buy-(split.cheap*.53+(split.imp-split.cheap)*.64))<1e-7);
});

test('non-quarter boundaries preserve energy with storage, morning planning and measured replay',()=>{
 const {sim,data,compareMonth,configureMorning}=balanceModel();
 data.tariff_windows={'2026-11-01':[[1397,1440]]};
 configureMorning({enabled:true});
 for(const s of [0,4,5,6,7,8,9]){
   const a=sim(10,s);
   assert.ok(Math.abs(a.pv+a.out+a.imp-a.load-a.charge-a.exp)<1e-6);
 }
 for(let d=1;d<=30;d++)data.grid['2026-11-'+String(d).padStart(2,'0')]={
   hours:24,flows:Array.from({length:24},(_,h)=>[h,0,2,0,0,1]),
   hourly_cheap:Array.from({length:24},(_,h)=>h===23?1.9:0)};
 const x=compareMonth(10).current;
 assert.ok(Math.abs(x.buy-(57*.53+(1440-57)*.64))<1e-6);
 assert.equal(x.imp,1440);
});

test('cross-year bill keeps monthly prices, estimated volume and missing data separate',()=>{
  const {data,invoicePeriod}=balanceModel();
  data.today='2027-01-02';
  data.grid['2026-12-31']={grid_import:1,cheap:.5,estimated_hour:1,estimated_kwh:1};
  const next={...data,grid:{'2027-01-01':{grid_import:8,cheap:7.25,estimated_kwh:0}},
             rates:data.rates.map(v=>({...v,night:.45}))};
  const period=()=>invoicePeriod('2026-12-31','2027-01-01',{2026:data,2027:next});
  const result=period();
  assert.equal(result.estimated_kwh,1);
  assert.equal(result.cheap,7.75);
  assert.equal(result.standard,1.25);
  assert.equal(result.imp,9);
  assert.ok(Math.abs(result.buy-(.5*.53+7.25*.45+1.25*.64))<1e-8);
  next.grid['2027-01-01'].cheap=null;
  assert.equal(period().buy,null);
  assert.equal(period().estimated_kwh,null);
});

test('before the first closed hour, yesterday remains in monthly totals',()=>{
  const {data,monthData}=balanceModel();
  data.today='2026-12-02';
  data.hour=0;
  data.completed_quarters=0;
  data.saved={};
  data.grid['2026-12-01']={grid_import:5,cheap:3,grid_export:10};
  assert.equal(monthData(11).imp,5);
  assert.equal(monthData(11).exp,10);
  data.completed_quarters=4;
  assert.equal(monthData(11).imp,null);
  assert.equal(monthData(11).exp,null);
});

test('each repeated quarter retains its UTC range and offset',()=>{
  const {data,physicalSlot,clockLabels}=balanceModel();
  const key='2027-10-31',start=Date.parse('2027-10-31T00:00:00+03:00')/1000;
  data.clocks={[key]:Array.from({length:100},(_,i)=>15*(i-(i>=8?4:0)))};
  data.timeline={[key]:{start_utc:start,end_utc:start+90000,offsets:Array.from({length:100},(_,i)=>i<8?180:120)}};
  assert.equal(physicalSlot(key,10).start-physicalSlot(key,6).start,3600);
  assert.equal(physicalSlot(key,99).end,start+90000);
  assert.equal(physicalSlot(key,100),null);
  assert.equal(clockLabels(key)[6],'01:30 UTC+03:00');
  assert.equal(clockLabels(key)[10],'01:30 UTC+02:00');
});

test('a missing hourly split cannot be replayed as measured purchases',()=>{
  const {data,measuredHours}=balanceModel();
  for(let d=1;d<=30;d++)data.grid['2026-11-'+String(d).padStart(2,'0')]={
    hours:24,flows:Array.from({length:24},(_,h)=>[h,0,2,0,0,1]),hourly_cheap:Array(24).fill(0)};
  assert.ok(measuredHours(10));
  data.grid['2026-11-11'].hourly_cheap[23]=null;
  assert.equal(measuredHours(10),null);
});

function climateModel(year=2027){
 const model=balanceModel(year);
 const {data}=model;
 data.today=(year-1)+'-12-20';
 const light=[3.6,4.3,5.5,6.7,7.5,8.1,8,7.4,6.3,4.9,3.9,3.3];
 data.climate={months:light.map(v=>({normal:[v,10+3*v,12+v],sunny:[v+1,32,15]}))};
 data.seasons=light.map((_,m)=>({energy:m>=9?.82:1,power:1}));
 return model;
}
const kwh=(slots,field)=>slots.reduce((v,x)=>v+x[field]/4,0);
function originalDay(model,m,d){
 const normal=model.data.climate.months[m].normal;
 return model.solarGeometry(m,d).sky(normal).map(group=>group.reduce((a,b)=>a+b)/4);
}

test('smooth climate and calibrated energy retain each monthly sum through leap days and DST',()=>{
 const model=climateModel(2028),{data,solar}=model;
 data.clocks={
   '2028-03-24':Array.from({length:92},(_,i)=>15*(i+(i>=8?4:0))),
   '2028-10-29':Array.from({length:100},(_,i)=>15*(i-(i>=8?4:0)))};
 const days=[];
 for(let m=0;m<12;m++){
   let base=0,ref=0,pv=0;
   const n=new Date(Date.UTC(2028,m+1,0)).getUTCDate();
   for(let d=0;d<n;d++){
     const slots=solar(m,d);
     base+=originalDay(model,m,d).reduce((a,b)=>a+b);
     ref+=kwh(slots,'ref');
     pv+=kwh(slots,'pv');
     days.push(kwh(slots,'pv'));
     for(const q of slots)assert.ok(Math.abs(q.pv-q.g.reduce((a,b)=>a+b))<1e-8);
   }
   assert.ok(Math.abs(ref-base)<1e-7);
   assert.ok(Math.abs(pv-base*data.seasons[m].energy)<1e-7);
 }
 assert.equal(days.length,366);
 assert.equal(solar(2,23).length,92);
 assert.equal(solar(9,28).length,100);
 for(let d=0;d<days.length;d++)assert.ok(Math.abs(days[d]-days[(d+1)%days.length])<4);
});

test('weather and readings stay untouched while the remaining days join next month smoothly',()=>{
 const model=climateModel(),{data,solar}=model;
 data.today='2027-09-20';
 data.pv['2027-09-19']=78;
 data.forecast['2027-10-25']=70;
 data.profiles={'2027-10-26':Array.from({length:96},(_,i)=>i===52?14:0)};
 assert.equal(solar(9,25)[52].pv,14);
 assert.equal(kwh(solar(9,25),'pv'),3.5);
 for(const [m,d,target] of [[8,18,78],[9,24,70]]){
   const base=originalDay(model,m,d),sum=base.reduce((a,b)=>a+b);
   solar(m,d).forEach((q,i)=>assert.ok(Math.abs(q.pv/4-base[i]*target/sum)<1e-9));
 }
 let expected=0,actual=0;
 for(let d=26;d<31;d++){
   expected+=originalDay(model,9,d).reduce((a,b)=>a+b)*.82;
   actual+=kwh(solar(9,d),'pv');
 }
 assert.ok(Math.abs(actual-expected)<1e-7);
 assert.ok(Math.abs(kwh(solar(9,30),'pv')-kwh(solar(10,0),'pv'))<4);
});

test('January weather horizon, a single remaining day, and polar darkness conserve energy',()=>{
 const model=climateModel(),{data,solar,energyCurve}=model;
 data.forecast['2027-01-27']=75;
 assert.ok(Math.abs(kwh(solar(0,30),'pv')-kwh(solar(1,0),'pv'))<3);
 const last=climateModel();
 last.data.today='2027-12-30';
 const expected=originalDay(last,11,30).reduce((a,b)=>a+b)*.82;
 assert.ok(Math.abs(kwh(last.solar(11,30),'pv')-expected)<1e-7);
 const dark=energyCurve([[0,0,0],[0,0,5],[90,90,90],[0,0,0]]);
 for(const row of dark.values)assert.ok(row.every(x=>Number.isFinite(x)&&x>=0));
 assert.equal(dark.values[1][0],0);
 assert.equal(dark.values[1][2],5);
 assert.ok(Math.abs(dark.values[2].reduce((a,b)=>a+b)-270)<1e-7);
});

test('SEM advice separates export priority, power limits and battery reserve',()=>{
 const {semAdvice,c,dispatch,data}=balanceModel();
 c.cap=15;
 const advice=s=>semAdvice(11,{s,sell:false,morningExport:0});
 for(const [s,w,target] of [[0,0,null],[4,0,null],[5,0,null],[6,15000,15000],[7,15000,15000],[8,7500,7500],[9,11250,null]]){
   const p=advice(s);
   assert.equal(p.reserveW,w);
   assert.equal(p.targetW,target);
   assert.equal(p.capW,15000);
   assert.equal(p.advisoryOnly,true);
   assert.equal(p.exportControl,w>0);
   assert.equal(p.gridCharge,s===5);
 }
 const r=data.rates[11];
 const flow=dispatch(14,2,0,1,8,false,r);
 assert.equal(flow.charge,4.5);
 assert.equal(flow.exp,7.5);
 assert.equal(dispatch(14,2,c.usable,1,8,false,r).exp,12);
 const constrained=dispatch(24,12,0,1,8,false,r);
 assert.equal(constrained.exp,6.5);
 c.cap=18;
 assert.equal(advice(6).targetW,null);
 assert.equal(advice(8).targetW,9000);
});

test('night hold depends on tariff economics and enabled start nights, not grid charge',()=>{
 const {semAdvice,data,c}=balanceModel();
 const r=data.rates[11];
 const plan=s=>semAdvice(11,{s,sell:true,morningExport:2.5});
 Object.assign(r,{start_minute:37,end_minute:15,night:.25,day:.9});
 assert.equal(plan(7).nightHold,true);
 assert.equal(plan(7).gridCharge,false);
 assert.equal(plan(5).nightHold,false);
 assert.equal(plan(5).gridCharge,true);
 assert.equal(plan(7).discount.start,1417);
 assert.equal(plan(7).discount.end,435);
 assert.equal(plan(4).morning,true);
 assert.equal(plan(4).morningKwh,2.5);
 assert.ok(plan(4).minSoc>=.09999);
 r.night=.89;
 assert.equal(plan(7).nightHold,false);
 for(let i=0;i<7;i++)r['week'+i]=false;
 assert.equal(plan(5).gridCharge,false);
});

test('applying and clearing the optimal pair affects just the selected month',()=>{
 const {modelChoice,modelChoices,selectRecommended,sim,rankModes,compareMonth}=balanceModel();
 const prior=sim(11),neighbor=sim(10);
 const {best}=rankModes(11);
 selectRecommended(11);
 assert.equal(modelChoice(11).s,best.s);
 assert.equal(modelChoice(11).sell,best.sell);
 assert.equal(sim(11).net,best.net);
 assert.equal(rankModes(11).selected.net,best.net);
 assert.equal(compareMonth(11).current.s,best.s);
 assert.equal(sim(10).net,neighbor.net);
 assert.equal(modelChoices.has(10),false);
 selectRecommended(11);
 assert.equal(modelChoices.size,0);
 assert.equal(sim(11).net,prior.net);
 assert.equal(compareMonth(11).current.s,0);
});

test('model morning rows reconcile with total morning export; no rows on disabled days',()=>{
 const {sim,morningSchedule}=balanceModel();
 const active=sim(5,6,true);
 const schedule=morningSchedule(5,active);
 assert.ok(schedule.length>0);
 assert.ok(schedule.every(d=>d.date.startsWith('2026-06')&&d.starts.every(x=>/^\d\d:\d\d/.test(x))));
 assert.ok(Math.abs(schedule.reduce((n,d)=>n+d.kwh,0)-active.morningExport)<1e-6);
 assert.equal(morningSchedule(5,sim(5,6,false)).length,0);
});

test('backup reserve applies to every policy, including morning sales and power-limited days',()=>{
 const {sim,usableFor,c,dispatch,semAdvice,socFraction}=balanceModel();
 assert.equal(usableFor(),32);
 for(const mode of [0,4,5,6,7,8,9]){
   const o=sim(0,mode,true);
   for(const h of o.detail.flat()){
     assert.ok(h.stored>=0&&h.stored<=32);
     assert.ok(socFraction(h.stored)>=.2&&socFraction(h.stored)<=1);
   }
   assert.ok(Math.abs(semAdvice(0,{s:mode,sell:true}).minSoc-.2)<1e-8);
 }
 c.usable=30;
 assert.equal(usableFor(),30);
 c.reserve_pct=100;
 assert.equal(usableFor(),0);
 assert.equal(dispatch(30,1,0,1,0,false,{}).charge,0);
 assert.equal(sim(0,6,true).out,0);
});

test('every monthly candidate uses the same opening energy and accounts for the change exactly once',()=>{
 const {sim,openingSoc,c,data,rankModes,inventoryRate}=balanceModel();
 const jan=sim(0);
 assert.ok(jan.soc>0);
 assert.equal(openingSoc(1),jan.soc);
 const {rows}=rankModes(1);
 for(const row of rows){
   assert.equal(row.opening,jan.soc);
   assert.ok(Math.abs(row.stock-(row.soc-jan.soc)*Math.sqrt(.9)*(.53-.06))<1e-7);
   assert.equal(row.net,row.cashNet+row.stock);
 }
 const feb=sim(1);
 assert.ok(Math.abs(jan.stock+feb.stock-feb.soc*inventoryRate(data.rates[1]))<1e-7);
 assert.equal(sim(1,1).opening,0);
 assert.equal(sim(1,1).stock,0);
 c.wear=1;
 assert.equal(inventoryRate(data.rates[1]),0);
});

test('January honors the exact December carry or an isolated prior December simulation',()=>{
 const a=balanceModel(2027);
 a.data.prior_soc_kwh=25;
 assert.equal(a.sim(0).opening,17);

 // December bridge cache is per immutable report, never reused across reports.
 const b=balanceModel(2027);
 b.data.prior_soc_kwh=4;
 assert.equal(b.openingSoc(0),0);
 const f=balanceModel(2027),dec=balanceModel(2026);
 f.data.previous_december={...dec.data};
 const expected=dec.sim(11,0,false,0).soc;
 assert.ok(expected>0);
 assert.equal(f.openingSoc(0),expected);
 assert.equal(f.sim(0).opening,expected);
 assert.equal(f.data.year,2027);
 assert.equal(f.data.today,'2026-12-15');
});

test('a model selection changes downstream SOC, and resetting restores all affected months',()=>{
 const {c,data,sim,rankModes,selectRecommended,setMonth}=balanceModel();
 c.load=24;c.noon_load=0;
 Object.assign(data.rates[0],{price:1.5,fine:1});
 setMonth(0);
 const original=sim(0),next=sim(1);
 assert.equal(next.opening,original.soc);
 const old=rankModes(1).selected.opening;
 const best=rankModes(0).best;
 assert.notEqual(best.soc,old);
 selectRecommended(0);
 assert.equal(sim(1).opening,best.soc);
 assert.equal(rankModes(1).selected.opening,best.soc);
 selectRecommended(0);
 assert.equal(sim(1).net,next.net);
 assert.equal(rankModes(1).selected.opening,old);
});

test('switching threshold changes advice without rewriting the economic ranking',()=>{
 const {c,rankModes,data}=balanceModel();
 data.rates[0].price=1.2;
 const first=rankModes(0);
 assert.ok(first.advantage>0);
 c.switch_threshold=first.advantage;
 const same=rankModes(0);
 assert.ok(same.keep);
 assert.equal(same.recommended.s,same.selected.s);
 c.switch_threshold=first.advantage-.01;
 const change=rankModes(0);
 assert.equal(change.keep,false);
 assert.equal(change.best.net,first.best.net);
 assert.equal(change.recommended.s,first.best.s);
});

test('actual hours override historical profiles and bad or missing data fall back without inventing zero',()=>{
 const {sim,household,data,meterHours,modelLoad,loadSource}=balanceModel();
 const profile={source:'meters',hours:Array(24).fill(2),days:28};
 profile.hours[3]=null;
 data.load_profiles=Array(12).fill(profile);
 data.grid['2026-01-01']={flows:[[0,0,0,0,0,0],[1,0,2,1,0,4],[2,0,2,1,0,null]]};
 const day=sim(0).detail[0];
 assert.equal(day[0].load,0);
 assert.equal(day[4].load,5/4);
 assert.equal(day[8].load,2/4);
 assert.equal(day[12].load,household(3)/4);
 data.grid['2026-01-02']={flows:[[1,0,2,0,0,0],[1,0,5,0,0,0]]};
 const hours=meterHours('2026-01-02');
 assert.equal(modelLoad(loadSource(0),hours,1,1)[0],5);
});
