// Admin panel entry point, navigation, sibling-year requests and sandbox.
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium,webkit}=require('playwright');
const {mount}=require('./iphone-fixture.cjs');

async function check(browser,lang,desktop){
  await mount(browser,lang,false,async({page,panel})=>{
    page.setDefaultTimeout(25000);
    await panel.evaluate((host,fail)=>{
      const api=host.hass.callApi;
      window.reads=[];
      host.hass={...host.hass,
        callService(){throw Error('Payback must never issue commands')},
        async callApi(method,url){
          if(method!=='GET')throw Error('Unexpected write');
          if(url.includes('/balance/')){
            window.reads.push(url.split('/').at(-1));
            if(fail&&url.endsWith('/2027')){fail=false;throw Error('Offline')}
          }
          return api(method,url);
        }
      };
    },desktop&&lang==='en');
    if(!desktop)await panel.locator('#openNav').tap();
    const item=panel.locator('[data-page="7"]');
    if(!await item.isVisible())await panel.locator('#more').click();
    if(desktop)await item.click();else await item.tap();
    const frame=panel.frameLocator('iframe');
    assert.equal(await panel.locator('iframe').getAttribute('sandbox'),'allow-scripts');
    const tab=frame.locator('button[data-child="6"]');
    await tab.click();
    if(desktop&&lang==='en'){
      await frame.getByText(/Year unavailable/).waitFor();
      assert.equal(await frame.locator('#paybackReport').count(),0);
      await frame.getByRole('button',{name:'Retry',exact:true}).click();
    }
    const report=frame.locator('#paybackReport');
    await report.waitFor();
    const text=await report.innerText();
    assert.match(text,/2026-09-01/);
    assert.match(text,/4\/12/);
    assert.match(text,/2027/);
    assert.match(text,/0\s*\/\s*1/);
    assert.doesNotMatch(text,/NaN|Infinity|undefined/);
    if(lang!=='ru')assert.doesNotMatch(text,/[А-Яа-яЁё]/);
    const breakdown=report.locator('table').last().locator('tbody tr');
    assert.equal(await breakdown.count(),12);
    for(let i=0;i<8;i++)assert.doesNotMatch(await breakdown.nth(i).innerText(),/₪/);
    assert.match(await breakdown.nth(8).innerText(),/₪/);
    const table=report.locator('table').first();
    const duration=async()=>table.locator('tbody tr').filter({hasText:/Payback from launch|Окупаемость с запуска|החזר מההפעלה/}).innerText();
    const before=await duration();
    assert.match(before,/20\d\d-\d\d/);
    const selectors=report.locator('.tools button');
    assert.equal(await selectors.count(),3);
    const sizes=await selectors.evaluateAll(buttons=>buttons.map(b=>b.getBoundingClientRect().height));
    assert.ok(sizes.every(n=>n>=44));
    if(process.env.PREVIEW_DIR)await page.screenshot({scale:'css',path:path.join(process.env.PREVIEW_DIR,
      'payback-'+(desktop?'desktop':'iphone')+'-'+lang+'.png')});
    await selectors.nth(1).click();
    assert.notEqual(await report.innerText(),text);
    await selectors.nth(2).click();
    assert.equal(await table.locator('thead th').count(),2);
    await selectors.first().click();
    assert.equal(await duration(),before);
    assert.ok(await frame.locator('html').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    assert.equal(await frame.locator('html').getAttribute('dir'),lang==='he'?'rtl':'ltr');
    if(desktop||lang==='ru'){
      await panel.locator('#year').selectOption('2027');
      await frame.locator('#paybackReport[data-year="2027"]').waitFor();
      assert.equal(await duration(),before);
      assert.match(await breakdown.first().innerText(),/₪/);
      assert.ok((await page.evaluate(()=>window.reads)).includes('2026'));
    }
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
