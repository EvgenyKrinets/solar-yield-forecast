// Exercise the actual custom panel and sandbox with local Home Assistant doubles.
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium,webkit}=require('playwright');
const {mount}=require('./iphone-fixture.cjs');

async function check(browser,lang,desktop){
  await mount(browser,lang,false,async({page,panel})=>{
    const screenshot=async name=>{
      if(process.env.PREVIEW_DIR)await page.screenshot({scale:'css',path:path.join(process.env.PREVIEW_DIR,
        name+'-'+(desktop?'desktop':'iphone')+'-'+lang+'.png')});
    };
    await panel.evaluate(host=>{
      const api=host.hass.callApi, id='switch.test_control', calls=window.calls=[];
      window.currentRequests=0;
      const data={version:1,model_entity_id:id,soc:'sensor.level',reserve:'number.backup',export:'sensor.export_power',
        cap_kw:16,iec_reference_kw:15,permitted_kw:14,
        cost:{purchase:.5171,missed:.53333,wear:.06,battery:.59333,revision:'f'.repeat(32),
          expires:Date.now()/1000+800,window:'night'},
        adaptive:{at:new Date().toISOString(),checked:new Date(Date.now()-120000).toISOString(),
          reserve_pct:12,high:true,load_source:'meters',cap_kw:16,horizon:3,guide:90,free_dc:13.2,export_kwh:104,
          goal:{date:'2027-01-05',discount_minute:1381,evening_kwh:9,buffer_kwh:2.4,morning_home_kwh:1.8,
            risk_dc:2,sunset_pct:51,predicted_sunset_pct:78,carry_pct:67,next_pct:58.6,
            surplus_dc:5,reliable_dc:4,morning_pct:80,release_dc:0}}};
      const sample=(n,unit='W')=>({state:String(n),attributes:{unit_of_measurement:unit}});
      const states={...host.hass.states,'sensor.level':sample(67,'%'),'number.backup':sample(12,'%'),
        'number.battery_min_soc':sample(0,'%'),'sensor.export_power':sample(1530),'sensor.import_power':sample(0),
        'sensor.total_dc_power':sample(6.42,'kW'),'sensor.daily_pv_generation':sample(48.72,'kWh'),
        'sensor.export_power_limit':sample(16800),'number.export_power_limit':sample(16800),
        'switch.export_power_limit':{state:'on'}};
      const base={base_w:2000,charge_readback:true,running:true,grid:true,version:1,revision:'a'.repeat(32),
        solar:{version:1,accepted:true,weather:'fresh',updated:Date.now()/1000-120}};
      window.publish=(status='active',reason=status,changes={},display={})=>{
        const active=status==='active';
        const attributes={sem_model_control:true,model_status:status,reason,gain:active?2.5:null,
          expires_at:active?Date.now()/1000+900:null,target_w:active?7500:null,
          display:{...base,...display},...changes};
        const entity={state:status==='off'?'off':'on',attributes};
        host.hass={...host.hass,states:{...states,[id]:entity},callService:(...args)=>calls.push(args),
          callApi:async(method,url,body)=>{
            if(method==='POST'&&url.endsWith('/control')){
              window.adminCalls.push({url,body});
              window.publish(body.enabled?'paused':'off','waiting',{},{
                dispatch:{schema:1,paired:true,owner:body.enabled?'solar':'manual'}});
              return {enabled:body.enabled};
            }
            if(method!=='GET')throw Error('Unexpected write');
            if(url.endsWith('/today'))return data;
            if(url.endsWith('/current'))window.currentRequests++;
            const report=await api(method,url);
            return url.endsWith('/current')?{...report,model_entity_id:id,model_enabled:true,daily_plan:null}:report;
          }};
      };
      window.publish('paused','weather',{},{
        solar:{version:1,accepted:false,weather:'age',updated:Date.now()/1000-10800}
      });
    });
    const navigate=async id=>{
      const item=panel.locator('[data-page="'+id+'"]');
      if(!desktop)await panel.locator('#openNav').tap();
      if(!await item.isVisible())await panel.locator('#more').click();
      const rect=await item.boundingBox();
      assert.ok(rect.width>=44&&rect.height>=44);
      if(desktop)await item.click();else await item.tap();
    };
    await navigate(-2);
    const box=panel.locator('.today'),banner=box.locator('.live-banner');
    await box.locator('[data-mode=paused]').waitFor();
    const contents=await box.innerText();
    assert.match(contents,/30/);
    assert.match(contents,/1[.,]53/);
    assert.match(contents,/12\s*%/);
    assert.match(contents,/16[.,]8/);
    assert.match(contents,/15\s/);
    assert.match(contents,/16\s/);
    assert.doesNotMatch(contents,/NaN|undefined|Infinity|₪|P75/);
    assert.equal(await box.locator('button').count(),0);
    assert.equal(await box.evaluate(el=>getComputedStyle(el).direction),lang==='he'?'rtl':'ltr');
    assert.ok(await box.evaluate(el=>[el,el.parentElement,...el.querySelectorAll('section')].every(n=>n.clientWidth+1>=n.scrollWidth)));
    assert.equal(await panel.locator('iframe').count(),0);
    await screenshot('today-paused');
    await page.evaluate(()=>publish('paused','night',{},{
      dispatch:{schema:1,paired:true,owner:'solar',window:'night',revision:'f'.repeat(32),
        policy:'verified',expires:Date.now()/1000+600,night:true,grid:false}}));
    assert.match(await banner.innerText(),/0[.,]59333/);
    assert.match(await banner.innerText(),/0[.,]5171/);
    assert.match(await box.innerText(),/14\s/);
    await screenshot('today-master');
    await page.evaluate(()=>publish('paused','night',{},{
      dispatch:{schema:1,paired:true,owner:'solar',window:'night',revision:'e'.repeat(32),
        policy:'verified',expires:Date.now()/1000+600,night:true,grid:false}}));
    assert.doesNotMatch(await banner.innerText(),/0[.,]59333/);
    const decision=(reason,patch={})=>page.evaluate(([reason,patch])=>publish('paused',reason,{},{grid:false,
      dispatch:{schema:1,paired:true,owner:'solar',window:null,revision:'f'.repeat(32),
        policy:'verified',expires:Date.now()/1000+600,night:true,grid:false,night_window:'night',
        night_verified:true,night_until:Date.now()/1000+90,...patch}}),[reason,patch]);
    await decision('night',{expires:null});
    assert.equal(await banner.getAttribute('data-mode'),'night');
    assert.match(await banner.innerText(),{ru:/Дневной экспорт ждёт солнца/,en:/Daytime export awaits sunlight/,he:/יצוא בשעות היום ממתין לשמש/}[lang]);
    assert.doesNotMatch(await banner.innerText(),/Пауза|Paused|השהיה/);
    assert.match(await banner.innerText(),/0[.,]59333/);
    await decision('night',{night_window:null,night:false});
    assert.match(await banner.innerText(),{ru:/Вне часов скидки/,en:/Outside discount hours/,he:/מחוץ לשעות ההנחה/}[lang]);
    assert.doesNotMatch(await banner.innerText(),/0[.,]59333/);
    await decision('night',{night:false});
    assert.match(await banner.innerText(),{ru:/без сохранения заряда/,en:/without hold/,he:/ללא שמירת טעינה/}[lang]);
    await panel.evaluate(host=>{host.hass={...host.hass,connected:false}});
    assert.equal(await banner.getAttribute('data-mode'),'unknown');
    assert.doesNotMatch(await banner.innerText(),/0[.,]59333/);
    await panel.evaluate(host=>{host.hass={...host.hass,connected:true}});
    const now=await page.evaluate(()=>Date.now());
    await decision('night',{night_until:now/1000+0.4});
    assert.equal(await banner.getAttribute('data-mode'),'night');
    await page.clock.setFixedTime(new Date(now+500));
    await box.locator('[data-mode=paused]').waitFor({timeout:3000});
    assert.doesNotMatch(await banner.innerText(),/0[.,]59333/);
    await decision('telemetry',{telemetry_issue:'bms_charge',telemetry_problem:'stale',telemetry_age:541,telemetry_limit:90});
    assert.match(await banner.innerText(),/541.*90/);
    assert.match(await banner.innerText(),{ru:/Ждём опрос BMS/,en:/Waiting for a BMS reading/,he:/ממתינים לקריאת BMS/}[lang]);
    assert.doesNotMatch(await banner.innerText(),/0[.,]59333/);
    assert.ok(await box.evaluate(el=>[el,...el.querySelectorAll('section')].every(n=>n.clientWidth+1>=n.scrollWidth)));
    await decision('telemetry',{telemetry_issue:'reserve',telemetry_problem:'startup',telemetry_age:null,telemetry_limit:null});
    assert.match(await banner.innerText(),{ru:/первый опрос/,en:/first poll/,he:/לקריאה ראשונה/}[lang]);
    assert.doesNotMatch(await banner.innerText(),/BMS|541|NaN|undefined|null/);
    await page.evaluate(()=>publish());
    assert.equal(await banner.getAttribute('data-mode'),'active');
    assert.match(await box.innerText(),/7[.,]5/);
    assert.match(await box.innerText(),/₪/);
    assert.match(await box.innerText(),/23:01/);
    assert.match(await box.innerText(),/P75/);
    assert.match(await box.innerText(),/58[.,]6/);
    assert.ok(await box.evaluate(el=>[el,...el.querySelectorAll('section')].every(n=>n.clientWidth+1>=n.scrollWidth)));
    await screenshot('today-active');
    await page.evaluate(()=>publish('active','active',{},{
      solar:{version:1,weather_contract:2,accepted:true,weather:'fresh',updated:Date.now()/1000-2100}}));
    assert.equal(await banner.getAttribute('data-mode'),'active');
    await page.evaluate(()=>publish('active','active',{expires_at:Date.now()/1000+20},{
      solar:{version:1,weather_contract:2,accepted:true,weather:'checking',updated:Date.now()/1000-3603}}));
    assert.equal(await banner.getAttribute('data-mode'),'active');
    assert.match(await box.innerText(),{ru:/Проверяем погоду/,en:/Checking weather/,he:/בדיקת מזג אוויר/}[lang]);
    await page.evaluate(()=>publish('paused','night',{target_w:null},{restore_blocked:true,running:false}));
    assert.match(await box.innerText(),{ru:/точное восстановление/,en:/exact restore/,he:/שחזור מדויק/}[lang]);
    await page.evaluate(()=>publish('paused','cached',{target_w:null},{
      solar:{version:1,weather_contract:2,accepted:false,weather:'cached',updated:Date.now()/1000-4800}}));
    assert.match(await box.innerText(),{ru:/Сохранённый прогноз/,en:/Cached forecast/,he:/תחזית שמורה/}[lang]);
    assert.doesNotMatch(await box.innerText(),/7[.,]5|₪|P75/);
    await screenshot('today-cached');
    for(const [fields,display] of [[{target_w:'7500'},{}],[{expires_at:1},{}],[{gain:-1},{}],
        [{restored:true},{}],[{},{version:2}],[{},{solar:null}],[{},{revision:null}],
        [{},{solar:{version:1,accepted:true,weather:'fresh',updated:1}}]]){
      await page.evaluate(([attrs,d])=>publish('active','active',attrs,d),[fields,display]);
      assert.doesNotMatch(await box.innerText(),/7[.,]5|₪/);
    }
    await page.evaluate(()=>publish('off','manual'));
    assert.equal(await banner.getAttribute('data-mode'),'manual');
    await panel.evaluate(host=>{
      const states={...host.hass.states};
      delete states['number.backup'];
      delete states['sensor.import_power'];
      delete states['number.export_power_limit'];
      host.hass={...host.hass,states};
    });
    const metrics=await box.locator('.live-strip bdi').allTextContents();
    assert.equal(metrics[4],'—');
    assert.equal(metrics[1],'—');
    assert.doesNotMatch(await box.innerText(),/16[.,]8/);
    await navigate(5);
    const frame=panel.frameLocator('iframe');
    await frame.locator('#batteryGaps').waitFor();
    assert.equal(await frame.locator('.chart rect[rx]').count(),0);
    assert.equal(await panel.locator('iframe').getAttribute('sandbox'),'allow-scripts');
    await page.evaluate(()=>publish('paused','weather',{target_w:null},
      {solar:{version:1,accepted:false,weather:'age',updated:Date.now()/1000-3700}}));
    await navigate(7);
    await frame.locator('#monthlyScenarios>summary').click();
    await frame.locator('#semPlan').waitFor();
    assert.equal(await frame.locator('.ranking table tbody tr').count(),14);
    assert.ok(await frame.locator('html').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await frame.locator('#semPlan').evaluate(el=>el.scrollIntoView());
    await screenshot('monthly');
    const stale={telemetry_issue:'bms_discharge',telemetry_problem:'stale',telemetry_limit:90};
    await decision('telemetry',{...stale,telemetry_age:541});
    const caption=panel.locator('#modelStatus');
    assert.match(await caption.textContent(),/BMS.*541.*90/);
    const requests=await page.evaluate(()=>window.currentRequests);
    await decision('telemetry',{...stale,telemetry_age:542});
    assert.match(await caption.textContent(),/BMS.*542.*90/);
    assert.equal(await page.evaluate(()=>window.currentRequests),requests);
    assert.ok(await panel.locator('#modelControl').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await page.evaluate(()=>{
      window.adminCalls=[];
      window.publish('paused','waiting',{},{dispatch:{schema:1,paired:true,owner:'solar'}});
    });
    page.on('dialog',d=>d.accept());
    for(const enabled of [false,true]){
      const el=panel.locator('#modelSwitch');
      if(desktop)await el.click({timeout:3500});else await el.tap({timeout:3500});
      const {url,body}=await page.evaluate(()=>window.adminCalls.at(-1));
      assert.match(url,/solar_yield_forecast\/balance\/[^/]+\/control$/);
      assert.deepEqual(body,{enabled,entity:'switch.test_control'});
    }
    assert.equal(await page.evaluate(()=>window.adminCalls.length),2);
    await panel.evaluate(host=>{host.hass={...host.hass,user:{id:'other',is_admin:false}}});
    assert.equal(await box.textContent(),'');
    assert.equal(await panel.locator('iframe').count(),0);
    assert.deepEqual(await page.evaluate(()=>window.calls),[]);
  },{desktop});
}

// The admin-only plan is rendered by the host. It never enters the monthly sandbox.
async function currentPlan(browser,lang,desktop){
  await mount(browser,lang,false,async({page,panel})=>{
    await panel.evaluate(host=>{
      const api=host.hass.callApi,id='switch.test_plan',base=host.hass;
      const at=Date.now()/1000,date='2026-10-24',zone='+03:00';
      const iso=t=>new Date(t*1000).toISOString();
      const windowOf=(kind,start,end,kwh)=>({kind,start:date+'T'+start+':00'+zone,
        end:(kind==='discount'?'2026-10-25':date)+'T'+end+':00'+(kind==='discount'?'+02:00':zone),kwh});
      const snapshot={revision:'a'.repeat(32),at:iso(at-300),date,strategy:'p75_hold',reason:'gain',
        horizon:3,gain:1.49,threshold:.17,source:'meters',soc_pct:65,reserve_pct:10,floor_pct:12,
        target_w:8500,base_w:14000,hold:true,charge_kwh:4.82,discharge_kwh:7.23,export_kwh:13.9,
        import_kwh:1.94,pv_kwh:22.31,end_pct:53,sunset_pct:65,predicted_sunset_pct:76,
        grid_kwh:0,morning_kwh:0,windows:[
          windowOf('pv','14:55','17:15',22.31),windowOf('charge','15:00','16:45',4.82),
          windowOf('discharge','17:30','23:01',7.23),windowOf('export','14:55','16:30',13.9),
          windowOf('discount','23:01','06:59')
        ],windows_more:{}};
      const sem={kind:'day',status:'accepted',revision:'c'.repeat(32),target_w:7500,at:iso(at-120),
        until:iso(at+860),offer_revision:'c'.repeat(32),offer_target_w:7500};
      const data={version:1,model_entity_id:id,cap_kw:16,iec_reference_kw:15,permitted_kw:14,
        soc:'sensor.level',reserve:'number.backup',export:'sensor.export_power',
        current_plan:{version:1,timezone:'Asia/Jerusalem',
        fresh:true,now:iso(at),valid_until:iso(at+900),current:snapshot,
        previous:{...snapshot,revision:'b'.repeat(32),at:iso(at-1200),strategy:'base',export_kwh:16},sem}};
      window.calls=[];
      window.todayRequests=0;
      window.publishPlan=(reason='active',changes={},delta={},extra={})=>{
        data.current_plan={...data.current_plan,...changes};
        const active=reason==='active',manual=reason==='off';
        const dispatch={schema:1,paired:true,owner:manual?'manual':'solar',policy:'verified',grid:active,
          manual_grid:true,manual_night:false,manual_morning:false,revision:'e'.repeat(32),
          expires:at+860,outputs_until:at+860,outputs:{grid:active,night:false,morning:false},...delta};
        const entity={state:manual?'off':'on',attributes:{sem_model_control:true,reason,
          model_status:manual?'off':active?'active':'paused',expires_at:active?at+860:null,
          target_w:active?7500:null,gain:active?0.54:null,display:{version:1,base_w:2000,grid:active,running:active,
            revision:active?'c'.repeat(32):null,dispatch,charge_readback:true,
            solar:{version:1,weather_contract:2,weather:'fresh',accepted:active,updated:at-150}}}};
        const sample=(x,unit='W')=>({state:String(x),attributes:{unit_of_measurement:unit}});
        host.hass={...base,states:{...base.states,[id]:entity,
          'sensor.level':sample(65,'%'),'number.backup':sample(10,'%'),
          'sensor.total_dc_power':sample(9.8,'kW'),'sensor.import_power':sample(0),
          'sensor.export_power':sample(7350),'sensor.daily_pv_generation':sample(54.1,'kWh'),
          'sensor.export_power_limit':sample(16500),'number.export_power_limit':sample(16500),
          'switch.export_power_limit':{state:'on'}},...extra,
          callService:(...args)=>calls.push(args),
          callApi:async(method,url)=>{
            if(method!=='GET'){calls.push({method,url});throw Error('Unexpected write')}
            if(url.endsWith('/today')){
              window.todayRequests++;return structuredClone(data);
            }
            const payload=await api(method,url);
            return url.endsWith('/current')?{...payload,model_entity_id:id,model_enabled:!manual}:payload;
          }};
      };
      window.fixturePlan={snapshot,sem,at,iso};
      window.publishPlan();
    });
    const tap=async el=>desktop?el.click():el.tap();
    const navigate=async id=>{
      if(!desktop)await panel.locator('#openNav').tap();
      const item=panel.locator('[data-page="'+id+'"]');
      if(!await item.isVisible())await tap(panel.locator('#more'));
      await tap(item);
    };
    const plan=panel.locator('#currentPlan'),execution=plan.locator('.plan-execution');
    const fits=async()=>assert.ok(await plan.evaluate(el=>[el,el.parentElement,el.closest('main'),
      ...el.querySelectorAll('.plan-pair,.plan-flows,details[open],summary')].every(n=>
        n.clientWidth+1>=n.scrollWidth&&(!n.matches('summary')||n.clientHeight>=44))));
    const shot=async name=>{
      if(process.env.PREVIEW_DIR)await page.screenshot({scale:'css',path:path.join(process.env.PREVIEW_DIR,
        'current-plan-'+name+'-'+(desktop?'desktop':'iphone')+'-'+lang+'.png')});
    };
    await navigate(-2);
    await plan.locator('.plan-execution[data-state=accepted]').waitFor();
    assert.equal(await plan.evaluate(el=>getComputedStyle(el).direction),lang==='he'?'rtl':'ltr');
    assert.match(await plan.innerText(),{ru:/Текущий план/,en:/Current plan/,he:/תוכנית נוכחית/}[lang]);
    for(const pattern of [/#aaaaaaaa/,/#cccccccc/,/P75/,/14:55/,/15:00–16:45/,/23:01–06:59/,/7[.,]5/,/4[.,]82/,/65\s*%/])
      assert.match(await plan.innerText(),pattern);
    assert.equal(await panel.locator('.live-banner:visible').count(),0);
    await fits();
    await shot('active');
    const previous=plan.locator('.plan-previous');
    await tap(previous.locator('summary'));
    assert.match(await previous.innerText(),/16.*[←→].*13[.,]9/);
    await tap(plan.locator('.plan-schedule summary'));
    await fits();
    assert.match(await plan.innerText(),/8[.,]5/);
    assert.doesNotMatch(await plan.innerText(),/NaN|Infinity|undefined|null/);
    await page.evaluate(()=>{
      const {sem,snapshot}=fixturePlan;
      publishPlan('active',{sem:{...sem,status:'pending',offer_revision:'d'.repeat(32)},
        current:{...snapshot,at:fixturePlan.iso(fixturePlan.at-60),revision:'f'.repeat(32),export_kwh:10.01},previous:snapshot},
        {revision:'f'.repeat(32)});
    });
    await plan.locator('.plan-execution[data-state=pending]').waitFor();
    assert.match(await execution.innerText(),/#cccccccc/);
    assert.match(await execution.innerText(),/#dddddddd/);
    assert.match(await plan.innerText(),/10[.,]01/);
    assert.equal(await previous.evaluate(el=>el.open),true);
    await page.evaluate(()=>publishPlan('off',{sem:{status:'manual'}}));
    await plan.locator('.plan-execution[data-state=manual]').waitFor();
    assert.match(await plan.innerText(),/OFF/);
    assert.match(await plan.innerText(),/10[.,]01/);
    assert.doesNotMatch(await execution.innerText(),/#cccccccc|#dddddddd/);
    await navigate(7);
    await panel.locator('#modelControl').waitFor();
    await plan.waitFor();
    assert.equal(await panel.locator('iframe').getAttribute('sandbox'),'allow-scripts');
    const report=panel.frameLocator('iframe');
    await report.locator('#monthlyScenarios').waitFor();
    await report.locator('#dailyPlan').waitFor({state:'detached'});
    assert.equal(await report.locator('#currentPlan').count(),0);
    await tap(previous.locator('summary'));
    await tap(plan.locator('.plan-schedule summary'));
    await panel.locator('main').evaluate(el=>el.scrollTop=0);
    await shot('manual');
    await page.evaluate(()=>{
      const {at,iso}=fixturePlan;
      publishPlan('night',{sem:{kind:'night',status:'accepted',night:true,night_window:'test',at:iso(at-300),until:iso(at+50),
        revision:'f'.repeat(32)}},{revision:'f'.repeat(32),night_verified:true,night_window:'test',
        night_until:at+50,night:true,outputs_until:at+50,outputs:{grid:false,night:true,morning:false}});
    });
    await plan.locator('.plan-execution[data-state=accepted]').waitFor();
    assert.match(await execution.innerText(),/15:00/);
    assert.doesNotMatch(await execution.innerText(),/7[.,]5|#cccccccc/);
    await page.clock.setFixedTime(new Date('2026-10-24T12:01:00Z'));
    await panel.evaluate(host=>{host.hass={...host.hass}});
    assert.notEqual(await execution.getAttribute('data-state'),'accepted');
    await page.evaluate(()=>{
      const {at,iso}=fixturePlan;
      publishPlan('morning',{sem:{kind:'morning',status:'accepted',revision:'e'.repeat(32),
        at:iso(at-300),start:iso(at),until:iso(at+240),power_w:4000,stop_pct:33,energy_dc:.32}},
        {morning:true,confirmed:true,policy:'morning',outputs:{grid:false,night:false,morning:true}});
    });
    await plan.locator('.plan-execution[data-state=accepted]').waitFor();
    assert.match(await execution.innerText(),/0[.,]32.*DC.*33\s*%/);
    await page.evaluate(()=>publishPlan('morning',{},{morning:true,confirmed:true,policy:'morning',
      outputs:{grid:false,night:false,morning:null}}));
    assert.notEqual(await execution.getAttribute('data-state'),'accepted');
    await page.evaluate(()=>publishPlan('telemetry',{sem:{status:'paused',reason:'telemetry'}},
      {policy:'telemetry',telemetry_issue:'bms_charge',telemetry_problem:'stale',telemetry_age:1210,telemetry_limit:1200}));
    await plan.locator('.plan-execution[data-state=paused]').waitFor();
    assert.match(await execution.innerText(),/BMS.*1210.*1200/);
    await fits();
    await shot('paused');
    await page.evaluate(()=>publishPlan('active',{sem:fixturePlan.sem},{},{connected:false}));
    assert.notEqual(await execution.getAttribute('data-state'),'accepted');
    await page.evaluate(()=>publishPlan('off',{fresh:false,valid_until:null,sem:{status:'manual'}}));
    await plan.locator('.plan-stale').waitFor();
    assert.match(await plan.innerText(),/10[.,]01/);
    await page.evaluate(()=>publishPlan('off',{current:null,previous:null,sem:{status:'manual'}}));
    await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
    await plan.locator('.plan-previous').waitFor({state:'detached'});
    assert.doesNotMatch(await plan.innerText(),/10[.,]01|NaN|Infinity|undefined|null/);
    await panel.evaluate(host=>{host.hass={...host.hass,user:{id:'guest',is_admin:false}}});
    assert.equal(await plan.textContent(),'');
    assert.deepEqual(await page.evaluate(()=>window.calls),[]);
  },{desktop});
}

(async()=>{
  for(const engine of [chromium,webkit]){
    const browser=await engine.launch({headless:true});
    try{
      for(const lang of ['ru','en','he']){
        await check(browser,lang,engine===chromium);
        await currentPlan(browser,lang,engine===chromium);
        console.log('PASS',engine.name(),engine===chromium?'desktop':'iPhone 14',lang);
      }
    }finally{await browser.close()}
  }
})().catch(error=>{console.error(error);process.exitCode=1});
