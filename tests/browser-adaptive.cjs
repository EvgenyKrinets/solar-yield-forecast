// Admin panel entry point, navigation, sibling-year requests and sandbox.
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium,webkit}=require('playwright');
const {mount}=require('./iphone-fixture.cjs');

async function check(browser,lang,desktop){
  await mount(browser,lang,false,async({page,panel})=>{
    page.setDefaultTimeout(25000);
    await page.exposeFunction("previewMonth",payload=>{
      const {execFileSync}=require("node:child_process");
      const raw=execFileSync(process.env.PYTHON||"python",["-B",path.join(__dirname,"preview_fixture.py")],
        {input:JSON.stringify(payload),encoding:"utf8",windowsHide:true});
      return JSON.parse(raw);
    });
    await panel.evaluate(host=>{
      const api=host.hass.callApi;
      window.commands=[];
      host.hass={...host.hass,
        callService(...args){window.commands.push(args)},
        async callApi(method,url,body){
          if(method==='GET'){
            const result=await api(method,url);
            // Mirror the real API's 25-hour local day and its repeated 01:00.
            if(url.includes('/balance/'))result.clocks={'2026-10-25':Array.from(
              {length:100},(_,i)=>(i<8?i:i-4)*15)};
            return result;
          }
          if(method!=='POST'||url!=='solar_yield_forecast/balance/fixture/2026')throw Error('Unexpected endpoint');
          window.simulation=body;
          return window.previewMonth(body);
        }
      };
    });
    if(!desktop)await panel.locator('#openNav').tap();
    const item=panel.locator('[data-page="7"]');
    if(!await item.isVisible())await panel.locator('#more').click();
    if(desktop)await item.click();else await item.tap();
    const frame=panel.frameLocator('iframe');
    assert.equal(await panel.locator('iframe').getAttribute('sandbox'),'allow-scripts');
    const section=frame.locator('#adaptivePreview');
    await section.waitFor({state:'attached'});
    const monthly=frame.locator('#monthlyScenarios:not([open])>summary');
    if(await monthly.count())await (desktop?monthly.click():monthly.tap());
    const click=async locator=>{
      await locator.evaluate(el=>el.scrollIntoView({block:"center"}));
      await (desktop?locator.click():locator.tap());
    };
    await click(section.locator('summary').first());
    await frame.locator('#previewLimit').fill("13");
    await click(frame.locator('#previewRun'));
    const output=frame.locator('#previewOutput');
    await output.locator('table').first().waitFor({timeout:12000}).catch(async error=>{
      console.log(await output.innerText(),await page.evaluate(()=>window.simulation?.month));throw error
    });
    const content=await output.innerText();
    assert.match(content,{ru:/Адаптивно/,en:/Rolling/,he:/דינמי/}[lang]);
    assert.doesNotMatch(content,/NaN|Infinity|undefined/);
    assert.ok(await output.locator('table').first().locator('tbody tr').count()>=10);
    assert.deepEqual(await page.evaluate(()=>window.commands),[]);
    assert.equal(await page.evaluate(()=>window.simulation.cap),13);
    assert.ok(await output.evaluate(el=>document.documentElement.scrollWidth <= innerWidth+2));
    await output.evaluate(el=>el.scrollIntoView({block:'start'}));
    if(process.env.PREVIEW_DIR)await page.screenshot({scale:'css',path:path.join(process.env.PREVIEW_DIR,
      'adaptive-'+(desktop?'desktop':'iphone')+'-'+lang+'.png')});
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
