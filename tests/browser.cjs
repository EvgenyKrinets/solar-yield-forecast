const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
 const frontend=fs.readFileSync('custom_components/solar_yield_forecast/frontend/solar-comparison-card.js','utf8');
 const panelTag=frontend.match(/const SOLAR_PANEL_TAG='([^']+)'/)[1];
 const browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXECUTABLE,...(process.env.BROWSER_CHANNEL ? {channel:process.env.BROWSER_CHANNEL} : {})});
 const page=await browser.newPage();
 // Fixtures require completed quarters in the current day. Pin the clock so
 // a release crossing local midnight does not erase today's sample series.
 await page.clock.install({time:new Date('2026-10-24T12:00:00Z')});
 const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 await page.setContent('<body style="margin:0"><solar-comparison-card></solar-comparison-card></body>');
 await page.addScriptTag({path:'custom_components/solar_yield_forecast/frontend/solar-comparison-card.js'});
 await page.evaluate(()=>{
   const card=document.querySelector('solar-comparison-card');card.setConfig({});
   const now=Date.now(), rows=[];
   for(let t=now-54*3600000;t<now;t+=60000)rows.push({last_changed:new Date(t).toISOString(),state:'4000'});
   const points=Array.from({length:216},(_,i)=>({time:new Date(now-54*3600000+i*900000).toISOString(),power_w:4500+3000*Math.sin(i/12)}));
   const hass={states:{'sensor.total_dc_power':{attributes:{unit_of_measurement:'W'}},'sensor.solar_yield_forecast_today':{attributes:{daily_forecast:Array.from({length:30},(_,i)=>({date:new Date(Date.UTC(2026,9,22+i)).toISOString().slice(0,10),kwh:100+i,source:i>=16?'ensemble':'weather'}))}},'sensor.solar_yield_forecast_power_profile_today':{attributes:{points:[{time:'invalid',power_w:null},...points]}}},callApi:async(method,url)=>url.startsWith('solar_yield_forecast/profile/')?{points}:[rows]};
   hass.language='ru';window.fixture=hass;card.hass=hass;
 });
 for(const width of [360,850,1400]){
   await page.setViewportSize({width,height:900});await page.waitForTimeout(150);
   const svg=page.locator('solar-comparison-card').locator('.chart-wrap > svg');
   const box=await svg.boundingBox();assert.ok(box.width<=width);
   const metrics=await page.locator('solar-comparison-card').evaluate(card=>{
     const root=card.shadowRoot,svg=root.querySelector('.chart-wrap > svg'),dates=[...root.querySelectorAll('.day>span')];
     return {font:getComputedStyle(root.querySelector('.legend')).fontSize,family:getComputedStyle(root.querySelector('ha-card')).fontFamily,
       labelScale:svg.getBoundingClientRect().width/svg.viewBox.baseVal.width,
       curve:root.querySelector('.series-line').getAttribute('d'),
       datesFit:dates.every(el=>el.scrollWidth<=el.clientWidth+1),
       rows:new Set(dates.map(el=>Math.round(el.getBoundingClientRect().top))).size};
   });
   assert.equal(metrics.font,'14px');assert.match(metrics.family,/Roboto|system-ui/);
   assert.ok(metrics.labelScale>=.98);assert.match(metrics.curve,/C/);assert.ok(metrics.datesFit);
   assert.equal(metrics.rows,width<580?2:1);
   assert.equal(await page.locator('.day').count(),8);
   assert.equal(await page.locator('.today-area').count(),1);
   assert.equal(await page.locator('[data-series="yesterday"]').getAttribute('stroke'),'#8194ad');
   assert.equal(await page.locator('[data-series="today"]').getAttribute('stroke'),'#3264db');
   assert.equal(await page.locator('[data-series="forecast"]').getAttribute('stroke'),'#11977d');
   await svg.dispatchEvent('pointermove',{clientX:box.x+box.width/2,clientY:box.y+60});
   await page.waitForFunction(()=>document.querySelector('solar-comparison-card').shadowRoot.querySelector('.chart-tooltip').style.display==='block');
   const text=await page.locator('.chart-tooltip').innerText();assert.match(text,/4.00/);
   await page.evaluate(()=>document.querySelector('solar-comparison-card').hass={...window.fixture});
   assert.equal(await page.locator('.chart-tooltip').evaluate(e=>e.style.display),'block');
 }
 await page.locator('.language-picker').selectOption('en');
 assert.equal(await page.locator('ha-card').getAttribute('lang'),'en');
 assert.match(await page.locator('.legend').innerText(),/Fixed forecast/);
 const englishText=await page.locator('ha-card').evaluate(el=>{const copy=el.cloneNode(true);copy.querySelector('.language-bar')?.remove();return copy.textContent;});
 assert.doesNotMatch(englishText,/[А-Яа-яЁё]/);
 assert.equal(await page.locator('.accuracy-empty table').count(),0);
 await page.locator('.language-picker').selectOption('he');
 assert.equal(await page.locator('ha-card').getAttribute('dir'),'rtl');
 assert.match(await page.locator('.legend').innerText(),/תחזית/);
 const hebrewText=await page.locator('ha-card').evaluate(el=>{const copy=el.cloneNode(true);copy.querySelector('.language-bar')?.remove();return copy.textContent;});
 assert.doesNotMatch(hebrewText,/[А-Яа-яЁё]/);
 for(const lang of ['en','he']){
   await page.locator('.language-picker').selectOption(lang);
   await page.setViewportSize({width:390,height:900});
   for(const period of ['day','week','month','year','range','all']){
     await page.locator('[data-period="'+period+'"]').click();
     const visible=await page.locator('ha-card').evaluate(el=>{const copy=el.cloneNode(true);copy.querySelector('.language-bar')?.remove();return copy.textContent;});
     assert.doesNotMatch(visible,/[А-Яа-яЁё]/,lang+' '+period);
     assert.ok(await page.locator('ha-card').evaluate(el=>el.scrollWidth<=el.clientWidth+1),lang+' '+period+' overflow');
   }
 }
 await page.setViewportSize({width:1400,height:900});
 await page.locator('[data-period="range"]').click();
 assert.ok(await page.locator('.range-start').count());
 await page.locator('.language-picker').selectOption('auto');
 await page.evaluate(()=>{const c=document.querySelector('solar-comparison-card');c.hass={...window.fixture,locale:{language:'en'}};});
 assert.equal(await page.locator('ha-card').getAttribute('lang'),'en');
 await page.evaluate(()=>{const c=document.querySelector('solar-comparison-card');c.hass={...window.fixture,locale:{language:'he'}};});
 assert.equal(await page.locator('ha-card').getAttribute('dir'),'rtl');
 await page.evaluate(()=>{document.querySelector('solar-comparison-card').hass=window.fixture;});
 await page.locator('[data-period="day"]').click();
 await page.evaluate(()=>{
   const c=document.querySelector('solar-comparison-card');
   const a=window.fixture.states['sensor.solar_yield_forecast_today'].attributes;
   const date=c._selected;
   a.forecast_ledger_history=[{date:'2026-10-23',kind:'day_ahead',kwh:100,actual_kwh:90,deviation_kwh:-10,deviation_percent:-11.11,version:'1.6.0',completed:true}];
   a.forecast_ledger_summary={day_ahead_30:{samples:1,wape_percent:11.11,bias_percent:11.11}};
   c._original={kind:'day_ahead',kwh:100,recorded_at:'2026-10-23T20:00:00+03:00',version:'1.6.0',points:c._hass.states[c.config.forecast_entity].attributes.points.filter(p=>Number.isFinite(Date.parse(p.time))&&solarDay(new Date(p.time),c._timeZone())===date)};
   c._snapshots={morning:{...c._original,kind:'morning',kwh:90,recorded_at:'2026-10-24T06:00:00+03:00'}};
   c._render();
 });
 assert.equal(await page.locator('.original-line[data-kind="day_ahead"]').count(),1);
 assert.equal(await page.locator('.original-line[data-kind="morning"]').count(),1);
 assert.equal(await page.locator('.yield-kpi time').count(),2);
 assert.equal(await page.locator('.hourly-comparison').count(),1);
 assert.equal(await page.locator('[data-accuracy-days="7"]').getAttribute('aria-pressed'),'true');
 await page.locator('[data-accuracy-days="30"]').click();
 assert.equal(await page.locator('[data-accuracy-days="30"]').getAttribute('aria-pressed'),'true');
 assert.equal(await page.locator('.original-toggle .toggle').count(),1);
 assert.match(await page.locator('section').innerText(),/2026-10-23/);
 assert.match(await page.locator('.summary').innerText(),/100.0/);
 assert.doesNotMatch(await page.locator('.snapshot-info').innerText(),/v1\.6\.0|v1\.7|1\.6\.0/);
 assert.ok(await page.locator('.installed-version').count());
 await page.setViewportSize({width:360,height:900});
 await page.locator('.hourly-comparison summary').click();
 for(const language of ['en','he','ru']){
   await page.locator('.language-picker').selectOption(language);
   assert.equal(await page.locator('ha-card').getAttribute('dir'),language==='he'?'rtl':'ltr');
   const hourly=page.locator('.hourly-comparison');
   assert.equal(await hourly.getAttribute('open'),'');
   assert.match(await hourly.innerText(),language==='en'?/Hourly deviations/:language==='he'?/סטיות לפי שעה/:/Отклонения по часам/);
   assert.ok(await page.locator('ha-card').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
 }
 await page.locator('.language-picker').selectOption('auto');
 await page.setViewportSize({width:1400,height:900});
 await page.locator('.original-toggle').click();
 assert.equal(await page.locator('.original-line').count(),0);
 assert.equal(await page.locator('.original-toggle').getAttribute('aria-pressed'),'false');
 await page.evaluate(()=>document.querySelector('solar-comparison-card').hass={...window.fixture});
 assert.equal(await page.locator('.original-line').count(),0);
 await page.locator('[data-cohort="morning"]').click();
 assert.equal(await page.locator('section tbody').count(),0);
 await page.locator('[data-cohort="day_ahead"]').click();
 await page.evaluate(()=>{
   const fixture=window.fixture;
   const today=fixture.states['sensor.solar_yield_forecast_today'];
   document.querySelector('solar-comparison-card').hass={...fixture,states:{...fixture.states,
     'sensor.solar_yield_forecast_today':{...today,attributes:{...today.attributes,
       weather_status:'stale',forecast_updated_at:'2026-10-25T12:00:00Z',last_refresh_error:{message:'HTTP 429 Too Many Requests'}}}}};
 });
 assert.match(await page.locator('.weather-warning').innerText(),/HTTP 429/);
 await page.evaluate(()=>document.querySelector('solar-comparison-card').hass=window.fixture);
 assert.equal(await page.locator('.weather-warning').count(),0);
 await page.evaluate(()=>document.querySelector('solar-comparison-card').setConfig({size:'compact'}));
 await page.waitForTimeout(100);
 assert.equal(await page.locator('.chart-wrap > svg').evaluate(e=>e.viewBox.baseVal.height),260);
 await page.locator('[data-forecast-range="30"]').click();
 assert.equal(await page.locator('.day').count(),30);
 assert.equal(await page.locator('.day.ensemble').count(),14);
 await page.locator('[data-forecast-range="8"]').click();
 await page.evaluate(()=>document.querySelector('solar-comparison-card').hass=window.fixture);
 await page.waitForFunction(()=>document.querySelector('solar-comparison-card').shadowRoot.querySelectorAll('.series-line').length===3);
 await page.evaluate(async()=>{
   const card=document.querySelector('solar-comparison-card');
   card.hass={...window.fixture,callApi:async()=>{throw {message:'History refresh failed'};}};
   await card._fetch();
 });
 assert.match(await page.locator('.small').allTextContents().then(x=>x.join(' ')),/History refresh failed/);
 assert.equal(await page.locator('.series-line').count(),3);
 await page.evaluate(()=>{const c=document.querySelector('solar-comparison-card');c.hass=window.fixture;});
 await page.evaluate(()=>{document.querySelector('solar-comparison-card')._hideOriginal=false;});
 await page.locator('[data-period="week"]').click();
 assert.match(await page.locator('.summary').innerText(), / — /);
 assert.equal(await page.locator('.history-mode option[value="legacy"]').count(),0);
 assert.equal(await page.locator('.original-toggle .toggle').count(),1);
 assert.ok(await page.locator('[data-historical="true"]').count()>0);
 await page.locator('.original-toggle').click();
 assert.equal(await page.locator('[data-historical="true"]').count(),0);
 await page.locator('.original-toggle').click();
 await page.locator('[data-period="range"]').click();
 await page.locator('.range-start').fill('2026-10-01');
 await page.locator('.range-start').dispatchEvent('change');
 await page.locator('.range-end').fill('2026-10-24');
 await page.locator('.range-end').dispatchEvent('change');
 assert.match(await page.locator('.summary').innerText(),/2026-10-01 — 2026-10-24/);
 assert.ok(await page.locator('[data-historical="true"]').count()>0);
 await page.setViewportSize({width:360,height:900});await page.waitForTimeout(100);
 assert.ok(await page.locator('solar-comparison-card').evaluate(c=>{const card=c.shadowRoot.querySelector('ha-card');return card.scrollWidth<=card.clientWidth+1;}));
 await page.setViewportSize({width:1400,height:900});await page.waitForTimeout(100);
 await page.locator('.history-mode').selectOption('morning');
 assert.equal(await page.locator('[data-historical="true"]').count(),0);
 await page.locator('.history-mode').selectOption('best');
 await page.locator('[data-period="year"]').click();
 assert.ok(await page.locator('[data-historical="true"]').count()>0);
 await page.locator('[data-period="week"]').click();
 await page.locator('[data-step="-1"]').click();
 const selected=await page.locator('input[type=date]').inputValue();
 await page.locator('[data-step="1"]').click();
 assert.notEqual(await page.locator('input[type=date]').inputValue(),selected);
 await page.locator('[data-period="day"]').click();
 await page.locator('.now').click();
 await page.waitForTimeout(100);
 await page.locator('[data-toggle="0"]').click();
 assert.equal(await page.locator('[data-series="yesterday"]').count(),0);
 await page.locator('[data-toggle="0"]').click();
 const wrap=page.locator('.chart-wrap');const rect=await wrap.boundingBox();
 await wrap.dispatchEvent('touchstart',{touches:[{identifier:1,clientX:rect.x+100,clientY:rect.y+100},{identifier:2,clientX:rect.x+200,clientY:rect.y+100}]});
 await page.locator('.chart-wrap > svg').evaluate(el=>window.gestureSvg=el);
 await wrap.dispatchEvent('touchmove',{touches:[{identifier:1,clientX:rect.x+50,clientY:rect.y+100},{identifier:2,clientX:rect.x+250,clientY:rect.y+100}]});
 assert.ok(await page.locator('.chart-wrap > svg').evaluate(el=>el===window.gestureSvg&&el.isConnected));
 await wrap.dispatchEvent('touchend',{touches:[{identifier:1,clientX:rect.x+50,clientY:rect.y+100}]});
 const rebased=await page.locator('solar-comparison-card').evaluate(c=>[...c._view]);
 await wrap.dispatchEvent('touchmove',{touches:[{identifier:1,clientX:rect.x+50,clientY:rect.y+100}]});
 assert.deepEqual(await page.locator('solar-comparison-card').evaluate(c=>c._view),rebased);
 await wrap.dispatchEvent('touchend',{touches:[]});
 const span=await page.locator('solar-comparison-card').evaluate(c=>c._view[1]-c._view[0]);
 assert.equal(span,12);
 await page.locator('.reset').click();
 assert.equal(await page.locator('solar-comparison-card').evaluate(c=>c._view[1]-c._view[0]),24);
 await page.locator('.expand').click();assert.equal(await page.locator('solar-comparison-card').getAttribute('expanded'),'');
 await page.locator('.expand').click();
 await page.locator('.expand').click();
 await page.setViewportSize({width:390,height:500});
 await page.waitForTimeout(100);
 const before=await page.locator('solar-comparison-card').evaluate(c=>{c.scrollTop=180;window.savedCard=c.shadowRoot.querySelector('ha-card');window.savedButton=c.shadowRoot.querySelector('[data-toggle="2"]');return c.scrollTop;});
 assert.ok(before>0);
 await page.locator('solar-comparison-card').evaluate(c=>c.shadowRoot.querySelector('[data-toggle="2"]').click());
 assert.equal(await page.locator('solar-comparison-card').evaluate(c=>c.scrollTop),before);
 assert.ok(await page.locator('solar-comparison-card').evaluate(c=>c.shadowRoot.querySelector('ha-card')===window.savedCard&&c.shadowRoot.querySelector('[data-toggle="2"]')===window.savedButton));
 await page.locator('solar-comparison-card').evaluate(c=>{c._view=[8.389241211,17.6205801];c._render();});
 const labels=await page.locator('.chart-wrap > svg text').allTextContents();
 assert.ok(labels.filter(t=>t.includes(':')).every(t=>/^\d{2}:\d{2}$/.test(t)));
 await page.evaluate(panelTag=>{
   window.panelMessages=[];
   const panel=document.createElement(panelTag);
   panel.panel={config:{title:'Configured roof',pv_entity:'sensor.real_pv',energy_entity:'sensor.real_energy',forecast_entity:'sensor.real_profile',day_forecast_entity:'sensor.real_today',recalculate_entity:'button.recalculate_model',time_zone:'Asia/Jerusalem'}};
   panel.hass={...window.fixture,user:{is_admin:true},states:{...window.fixture.states,
     'sensor.real_pv':window.fixture.states['sensor.total_dc_power'],
     'sensor.real_profile':window.fixture.states['sensor.solar_yield_forecast_power_profile_today'],
     'sensor.real_today':window.fixture.states['sensor.solar_yield_forecast_today']},
     callService:async(domain,service,data)=>{window.recalculateCall={domain,service,data};},
     connection:{sendMessagePromise:async message=>{window.panelMessages.push(message);return message.type==='lovelace/dashboards/list'?[]:{}}}};
   document.body.append(panel);window.panelFixture=panel;
 },panelTag);
 await page.waitForFunction(()=>window.panelMessages.some(message=>message.type==='lovelace/config/save'));
 const managed=await page.evaluate(()=>{
   const card=window.panelFixture.shadowRoot.querySelector('solar-comparison-card');
   const saved=window.panelMessages.find(message=>message.type==='lovelace/config/save');
   const settings=window.panelFixture.shadowRoot.querySelector('.settings');
   return {pv:card.config.pv_entity,energy:card.config.energy_entity,views:saved.config.views,created:window.panelMessages.some(message=>message.type==='lovelace/dashboards/create'),settingsHidden:settings.hidden,settingsTitle:settings.title};
 });
 assert.equal(managed.pv,'sensor.real_pv');assert.equal(managed.energy,'sensor.real_energy');
 assert.equal(managed.settingsHidden,false);assert.equal(managed.settingsTitle,'Настройки');
 await page.evaluate(()=>{const panel=window.panelFixture;panel.hass={...panel.hass,language:'en'};});
 assert.equal(await page.locator(panelTag).locator('.settings').getAttribute('title'),'Settings');
 assert.equal(await page.locator(panelTag).locator('.recalculate').count(),0);
 assert.ok(managed.created);assert.ok(Array.isArray(managed.views));assert.equal(managed.views[0].cards.length,1);
 const balanceHtml=fs.readFileSync('custom_components/solar_yield_forecast/frontend/balance.html','utf8');
 await page.evaluate(balanceHtml=>{
   document.querySelectorAll("solar-comparison-card[expanded]").forEach(card=>card.removeAttribute("expanded"));
   const panel=window.panelFixture;
   const store=new Map();
   Object.defineProperty(window,'localStorage',{configurable:true,value:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)}});
   const oldFetch=window.fetch;
   window.fetch=(url,...args)=>String(url).includes('/balance.html')?Promise.resolve(new Response(balanceHtml)):oldFetch(url,...args);
   panel.panel={config:{...panel.panel.config,entry_id:'test'}};
   window.reportCalls=[];
   panel.hass={...panel.hass,language:'ru',callApi:async(method,path)=>{
     window.reportCalls.push({method,path});
     if(!path.includes('/balance/'))return {};
     const data={observed:{'2026-12-02':{kw:11.75,time:'12:30'}},year:2026,today:'2026-12-15',hour:15,latitude:31,longitude:35,offset:Array(12).fill(2),
       groups:[[48,30,180,32.16]],options:{commissioned:'2026-09-01',cost:100000,bat:30000,capacity:40,usable:36,eff:90,wear:.06,limit:10,load:38,annual:0,cap:15,inverter:25,fade:1,reserve_pct:20,switch_threshold:5},
       rates:Array(12).fill({price:.48,bonus:.06,fine:.1,day:.64,night:.53,start:23,end:7,week1:true}),
       grid:{'2026-11-01':{grid_import:30,cheap:10}},saved:{},forecast:{},pv:{'2026-12-01':50},targets:Array(12).fill(1141.5)};
     Object.assign(data,{reserve_source:'sem',reserve_entity:'number.sungrow_backup',reserve_pct:20});
     data.load_profile={source:'meters',days:21,hours:Array(24).fill(1.5)};
     data.live_soc=52;
     // No previous_december or prior_soc_kwh in this response. Only the
     // departing iframe can supply the selected December closing balance.
     if(path==='solar_yield_forecast/balance/test/2027'){
       return {...data,year:2027,observed:{},grid:{},pv:{}};
     }
     data.daily_plan={date:data.today,at:data.today+'T11:15:00+02:00',source:'sensor',load_source:'meters',floor:20,
       days:[{date:data.today,s:8,sell:false,morning_kwh:0,start_pct:52,end_pct:61,pv:68.5,
         import_kwh:4,export_kwh:38,delta:.7,hold:false,target_w:7500}]};
     return data;
   }};
 },balanceHtml);
 const app=page.locator(panelTag);
 const frame=app.frameLocator('iframe');
 const openNav=app.locator('#openNav');
 const extra=app.locator('#more');
 const drawer=app.locator('#drawer');
 const languagePicker=app.locator('#uiLanguage');
 const theme=app.locator('#theme');
 const navigate=async i=>{
   const parent=({3:1,6:7,9:4})[i]??i;
   const mobile=await openNav.isVisible();
   if(mobile){
     await openNav.click();
     await drawer.waitFor();
   }
   const item=app.locator('button[data-page="'+parent+'"]');
   if(!await item.isVisible())await extra.click();
   assert.ok(await item.evaluate(el=>el.offsetWidth>=44&&el.offsetHeight>=44));
   const label=await item.getAttribute('aria-label');
   assert.ok(label);
   await item.click();
   if(mobile)await drawer.waitFor({state:'hidden'});
   if(parent>=0)await frame.locator('main[data-page="'+parent+'"]').waitFor();
   else await app.locator('solar-comparison-card').waitFor();
   const title=app.locator('h1');
   assert.equal(await title.innerText(),label);
   if(i!==parent){
     const link=frame.locator('button[data-child="'+i+'"]');
     assert.ok(await link.evaluate(el=>el.offsetWidth>=44&&el.offsetHeight>=44));
     await link.click();
     await frame.locator('main[data-page="'+i+'"]').waitFor();
     await title.filter({hasNotText:new RegExp('^'+label+'$')}).waitFor();
     assert.ok((await title.innerText()).trim());
   }
   assert.equal(await app.locator('nav [aria-current="page"]').count(),1);
   assert.equal(await item.getAttribute('aria-current'),'page');
 };
 const language=async lang=>{
   await languagePicker.selectOption(lang);
   const dir=lang==='he'?'rtl':'ltr';
   await frame.locator('html[lang="'+lang+'"][dir="'+dir+'"]').waitFor();
   assert.equal(await app.locator('header').getAttribute('dir'),dir);
 };
 // Check the actual mobile cards, including the final field below the fold.
 const checkMobileTable=async(table,columns)=>{
   const headers=await table.evaluate(el=>[...el.tHead.rows[0].cells].map(th=>th.textContent.trim()));
   assert.equal(headers.length,columns);
   assert.ok(headers.every(Boolean),headers.join(' | '));
   assert.ok(await table.evaluate((el,names)=>[...el.tBodies[0].rows].every(row=>
     row.cells.length===names.length && [...row.cells].every((cell,i)=>
       cell.dataset.label===names[i] && cell.textContent.trim() && cell.scrollWidth<=cell.clientWidth+1)),headers),
     'Each field must fit and match its localized heading');
   const last=table.locator('tbody td').last();
   await last.scrollIntoViewIfNeeded();
   assert.ok(await last.evaluate(el=>{
     const rect=el.getBoundingClientRect();
     return rect.top>=-1 && rect.bottom<=innerHeight+1 && rect.left>=-1 && rect.right<=innerWidth+1;
   }),'Last field must be reachable by scrolling');
 };
 const openMonthly=async()=>{
   const monthly=frame.locator('#monthlyScenarios');
   if(!await monthly.evaluate(el=>el.open))await monthly.locator(':scope > summary').click();
 };
 const checkPlan=async lang=>{
   await openMonthly();
   const reserve=await frame.locator('#semPlan #reserveFloor').innerText();
   assert.match(reserve,/20\s*%/);
   assert.match(reserve,/\b8\s*(?:кВт·ч|kWh|קוט״ש)/);
   assert.match(reserve,/Sungrow/);
   assert.match(reserve,/number\.sungrow_backup/);
   const carry=await frame.locator('#socCarry').innerText();
   const levels=[...carry.matchAll(/(\d+(?:[.,]\d+)?)\s*%/g)].map(x=>Number(x[1].replace(',','.')));
   assert.equal(levels.length,2,carry);
   assert.ok(levels.every(value=>value>=20&&value<=100),carry);
   const source=await frame.locator('#loadSource').innerText();
   assert.match(source,/\b21\b/);
   assert.match(source,{ru:/сч[её]тчик/i,en:/meter/i,he:/מונ/}[lang]);
   const decision=await frame.locator('#strategyDecision').innerText();
   const values=[...decision.matchAll(/₪([\d.,\u00a0\u202f]+)/g)].map(x=>
     Number(lang==='ru'?x[1].replace(/\s/g,'').replace(',','.'):x[1].replaceAll(',','')));
   assert.equal(values.length,2,decision);
   const [gain,threshold]=values;
   assert.equal(threshold,5,decision);
   assert.ok(gain>=0,decision);
   const action={ru:['Порог не превышен','Порог превышен'],en:['Within threshold','Above threshold'],he:['בתוך הסף','מעל הסף']}[lang];
   assert.ok(decision.startsWith(action[Number(gain>threshold)]),decision);
   const daily=frame.locator('#dailyPlan');
   assert.match(await daily.innerText(),/11:15/);
   assert.equal(await daily.locator('tbody tr').count(),1);
   const details=daily.locator('.plan-numbers');
   assert.equal(await details.evaluate(el=>el.open),false);
   assert.equal(await daily.locator('.day-strip [aria-pressed=true]').count(),1);
   assert.equal(await daily.locator('.day-answer h2').isVisible(),true);
   assert.equal(await daily.locator('.charge-plot').count(),0,'legacy response must not invent a curve');
   await details.locator('summary').click();
   const row=await daily.locator('tbody tr').innerText();
   assert.match(row,/15\.12/);
   assert.match(row,/52\s*%.*61\s*%/s);
   assert.match(row,lang==='ru'?/68,5/:/68\.5/);
   assert.match(row,/7[.,]5\s*(?:кВт|kW|קילוואט)/);
   await checkMobileTable(daily.locator('table'),7);
   assert.match(await details.innerText(),/2026-12-15.*\b4\s+(?:кВт·ч|kWh|קוט״ש)\s*\/\s*38\s+(?:кВт·ч|kWh|קוט״ש)/s);
 };
 // Check the single panel menu across the desktop and mobile breakpoints.
 await page.setViewportSize({width:390,height:340});
 await app.evaluate(el=>el.scrollIntoView({block:'start'}));
 await openNav.waitFor({timeout:5000});
 await openNav.click();
 await extra.click();
 assert.equal(await extra.getAttribute('aria-expanded'),'true');
 assert.equal(await app.locator('button[data-page]').count(),8);
 assert.equal(await app.locator('button[data-page="2"]').count(),0);
 await page.keyboard.press('Escape');
 assert.equal(await extra.getAttribute('aria-expanded'),'false');
 assert.ok(await drawer.isVisible());
 await page.keyboard.press('Escape');
 await drawer.waitFor({state:'hidden'});
 await page.setViewportSize({width:1360,height:900});
 await openNav.waitFor({state:'hidden'});
 const toggle=app.locator('#toggleNav');
 await toggle.click();
 assert.equal(await toggle.getAttribute('aria-expanded'),'false');
 await navigate(1);
 assert.equal(await app.locator('iframe').getAttribute('sandbox'),'allow-scripts');
 assert.equal(await app.locator('#year').inputValue(),'2026');
 assert.equal(await frame.locator('nav:visible').count(),0);
 for(const dark of [true,false]){
   await theme.click();
   assert.equal(await theme.getAttribute('aria-pressed'),String(dark));
   await frame.locator(dark?'body.dark':'body:not(.dark)').waitFor();
 }
 await toggle.click();
 assert.equal(await toggle.getAttribute('aria-expanded'),'true');
 await page.setViewportSize({width:390,height:500});
 await openNav.waitFor();
 for(const i of [0,1,3,4,5,6,7,8,9]){
   await navigate(i);
   assert.equal(await frame.getByRole('button',{name:/Утренняя продажа из батареи · (Вкл|Выкл)|Заряжать батарею только избытком|Сначала заряжать батарею/}).count(),0);
   assert.doesNotMatch(await frame.locator('main').innerText(),/NaN|undefined|Infinity/);
   if(i===1){
     const day=frame.locator('.day-picker select');
     await day.selectOption('1');
     assert.match(await frame.locator('.day-picker').locator('..').innerText(),/11,75 kW DC · 12:30/);
     await day.selectOption('2');
     assert.match(await frame.locator('.day-picker').locator('..').innerText(),/Нет замеров/);
     const summary=frame.locator('section').filter({hasText:'Пики за месяц'});
     const december=await summary.locator('b').first().innerText();
     await frame.locator('header select').first().selectOption('6');
     assert.notEqual(await summary.locator('b').first().innerText(),december);
     await frame.locator('header select').first().selectOption('11');
   }
   if(i===7){
     assert.equal(await frame.locator('#semPlan').isVisible(),false,'monthly and daily instructions must not compete');
     await checkPlan('ru');
     assert.match(await frame.locator('.winner').innerText(),/Лучший результат в модели/);
     const month=frame.locator('header select').first();
     await month.selectOption('10');
     assert.equal(await frame.locator('#dailyPlan').count(),0,'November must not display the December plan');
     await month.selectOption('11');
     await frame.locator('#dailyPlan tbody tr').waitFor({state:'attached'});
     await openMonthly();
     await frame.locator('.winner .ranking summary').first().click();
     assert.equal(await frame.locator('.winner .ranking table tbody tr').count(),14);
     assert.equal(await frame.locator('.winner .ranking table tbody tr').first().locator('strong svg path').count(),1);
     assert.equal(await frame.locator('.result-summary>div').count(),4);
     assert.equal(await frame.locator('.winner .sem').evaluate(el=>el.open),false);
     assert.doesNotMatch(await frame.locator('.winner').textContent(),/4\.3\.0/);
     const groups=frame.locator('.combined .pair');
     assert.equal(await groups.evaluateAll(all=>all.reduce((n,el)=>n+1+el.querySelectorAll('br').length,0)),14);
     const ranking=frame.locator('.winner .ranking table');
     await checkMobileTable(ranking,10);
     assert.deepEqual((await ranking.locator('th').allTextContents()).slice(-2),['Запас, ₪','SOC на конец']);
     assert.ok(await ranking.locator('tbody tr').evaluateAll(rows=>rows.every(row=>
       row.cells[8].innerText.includes('₪') && row.cells[9].innerText.includes('%'))));
     const sem=frame.locator('#semPlan');
     const choose=frame.locator('#selectPlan');
     await sem.waitFor();
     assert.equal(await sem.getAttribute('data-selected'),'false');
     const before=await page.evaluate(()=>[window.reportCalls,window.panelMessages,window.recalculateCall]);
     await choose.click();
     await frame.locator('#semPlan[data-selected="true"]').waitFor();
     const selected=await sem.evaluate(el=>({...el.dataset}));
     assert.match(selected.mode,/^[0456789]$/);
     assert.match(selected.morning,/^(true|false)$/);
     const expectedReserve={0:0,4:0,5:0,6:15000,7:15000,8:7500,9:11250};
     assert.equal(selected.reserveW,String(expectedReserve[selected.mode]));
     assert.match(await choose.innerText(),/Сбросить выбор/);
     await choose.click();
     await frame.locator('#semPlan[data-selected="false"]').waitFor();
     assert.deepEqual(await page.evaluate(()=>[window.reportCalls,window.panelMessages,window.recalculateCall]),before,
       'Simulating a plan must not send commands to Home Assistant');
     assert.doesNotMatch(await frame.locator('main').innerText(),/NaN|undefined|Infinity/);
   }
   if(i===9){
     await frame.locator('#inv-from').fill('2026-09-30');
     await frame.locator('#inv-to').fill('2026-11-25');
     await frame.locator('#inv-paid').fill('2100,50');
     await frame.locator('#inv-meter').fill('4000');
     await frame.getByRole('button',{name:'Рассчитать',exact:true}).click();
     assert.match(await frame.locator('#results').innerText(),/57 дн/);
     assert.match(await frame.locator('#results').innerText(),/пропуски/);
     await frame.getByRole('button',{name:'Сохранить сверку'}).click();
     const saved=frame.locator('#history button').first();
     await saved.waitFor({timeout:5000});
     const supplier=frame.getByRole('button',{name:/Поставщик электричества/});
     const exporter=frame.getByRole('button',{name:/Хеврат Хашмаль/});
     await supplier.click();
     assert.equal(await saved.count(),0);
     await frame.getByRole('button',{name:'Сохранить сверку'}).click();
     await saved.waitFor({timeout:5000});
     await exporter.click();
     await frame.locator('#inv-meter').fill('123');
     await saved.click();
     assert.equal(await frame.locator('#inv-meter').inputValue(),'4000');
     await frame.getByRole('button',{name:'Удалить',exact:true}).click();
     await frame.getByRole('button',{name:'Подтвердить удаление'}).click();
     await saved.waitFor({state:'detached',timeout:5000});
     await supplier.click();
     await saved.click();
     for(const [k,v] of Object.entries({from:'2026-11-01',to:'2026-11-01',imported:'32',discounted:'33',charge:'19,25',fixed:'5,10'}))
       await frame.locator('#inv-'+k).fill(v);
     const calc=frame.getByRole('button',{name:'Рассчитать',exact:true});
     await calc.click();
     assert.match(await frame.locator('#results').innerText(),/не может превышать/);
     await frame.locator('#inv-discounted').fill('11');
     await calc.click();
     const result=await frame.locator('#results').innerText();
     for(const n of ['18,1','-1,15','23,2','24,35'])assert.ok(result.includes(n),result);
     assert.doesNotMatch(result,/Urban|Экспорт|штраф/);
     await frame.getByRole('button',{name:'Сохранить сверку'}).click();
     const recent=frame.locator('#history button').filter({hasText:'2026-11-01'});
     await recent.waitFor({timeout:5000});
     await frame.locator('#inv-fixed').fill('0');
     await recent.click();
     assert.equal(await frame.locator('#inv-fixed').inputValue(),'5,10');
     await exporter.click();
   }
   if(i===5)assert.match(await frame.locator("main").innerText(),/износа батареи за разряд 10/);
   if(i===6){
     await frame.locator('#paybackReport[data-year="2026"]').waitFor();
     await frame.getByRole('button',{name:'Батарея',exact:true}).last().click();
     assert.match(await frame.locator('main').innerText(),/Лучшая из проверенных/);
     // Sep–Nov are the only closed operating months. December remains modeled.
     assert.match(await frame.locator('main').innerText(),/0 \/ 3/);
     assert.match(await frame.locator('main').innerText(),/2026 \(4\/12\)/);
     assert.match(await frame.locator('main').innerText(),/2027 \(12\/12\)/);
     assert.doesNotMatch(await frame.locator('main').innerText(),/NaN|undefined|Infinity/);
   }
   if(i===0){
     const details=frame.locator('details.export-details');
     if(!await details.evaluate(el=>el.open))await details.locator('summary').first().click();
     await frame.locator('#bill').waitFor();
     assert.match(await frame.locator('#bill').innerText(),/351,41/);
     await frame.locator('.checkbill').first().fill('1500');
     assert.match(await frame.locator('#bill').innerText(),/523,49/);
     await frame.locator('.checkbill').first().fill('1000');
     assert.match(await frame.locator('#bill').innerText(),/14,15/);
   }
 }
 await language('he');
 await language('en');
 for(const [lang,width] of [['ru',320],['en',390],['he',430]]){
   await page.setViewportSize({width,height:820});
   await language(lang);
   for(const selector of ['#openNav','#uiLanguage','#theme','#year','#refresh']){
     const control=app.locator(selector);
     const box=await control.boundingBox();
     assert.ok(box && box.width>=44 && box.height>=44,selector+' '+JSON.stringify(box));
   }
   for(const i of [0,1,3,4,5,6,7,8,9]){
     await navigate(i);
     if(i===7)await checkPlan(lang);
     if(i===9)await frame.locator('.bill-tabs button').last().click();
     for(const el of [app, frame.locator('html')]){
       const overflow=await el.evaluate(node=>node.scrollWidth-node.clientWidth);
       assert.ok(overflow<3,'Overflow '+overflow+' on page '+i+' width '+width);
     }
     if(lang!=='ru')assert.doesNotMatch(await frame.locator('main').innerText(),/NaN|undefined|Infinity|[А-Яа-яЁё]/);
   }
 }
 // Verify the public year switch, including the sandbox MessageChannel.
 await navigate(7);
 const month=frame.locator('header select').first();
 assert.equal(await month.inputValue(),'11');
 await openMonthly();
 await frame.locator('#selectPlan').click();
 await frame.locator('#semPlan[data-selected="true"]').waitFor();
 const soc=()=>frame.locator('#socCarry bdi').innerText().then(text=>text.split(' → '));
 const [,closing]=await soc();
 assert.ok(parseFloat(closing)>20,'December closing SOC must differ from the fallback reserve: '+closing);
 const calls=await page.evaluate(()=>window.reportCalls.length);
 await app.locator('#year').selectOption('2027');
 await frame.locator('#semPlan h2').filter({hasText:'2027'}).waitFor();
 assert.deepEqual(await page.evaluate(n=>window.reportCalls.slice(n),calls),
   [{method:'GET',path:'solar_yield_forecast/balance/test/2027'}]);
 await month.selectOption('0');
 assert.equal((await soc())[0],closing,'January must start at the selected December closing SOC');
 assert.equal(await frame.locator('#semPlan').getAttribute('data-selected'),'false');
 assert.equal(await frame.locator('#dailyPlan').count(),0);
 await navigate(-1);
 assert.equal(await app.locator('ha-card').getAttribute('lang'),'he');
 await languagePicker.selectOption('auto');
 assert.equal(await app.locator('ha-card').getAttribute('lang'),'ru');
 await navigate(0);
 // A role downgrade removes both the privileged report and its actions.
 await app.evaluate(el=>{el.hass={...el.hass,user:{...el.hass.user,is_admin:false}}});
 await app.locator('iframe').waitFor({state:'detached'});
 await app.locator('solar-comparison-card').waitFor();
 await page.setViewportSize({width:1360,height:1000});
 await openNav.waitFor({state:'hidden'});
 assert.equal(await app.locator('.settings:visible, .energy:visible, nav [data-page]:not([data-page="-1"]):visible').count(),0);
 assert.deepEqual(errors,[]);await browser.close();console.log('Browser: curves, readable fonts, responsive bars, hover, compact, invalid timestamps, refresh failure passed');
})().catch(e=>{console.error(e);process.exit(1)});
