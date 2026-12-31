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

(async()=>{
  for(const engine of [chromium,webkit]){
    const browser=await engine.launch({headless:true});
    try{
      for(const lang of ['ru','en','he']){
        await check(browser,lang,engine===chromium);
        console.log('PASS',engine.name(),engine===chromium?'desktop':'iPhone 14',lang);
      }
    }finally{await browser.close()}
  }
})().catch(error=>{console.error(error);process.exitCode=1});
