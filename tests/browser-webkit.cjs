const assert = require('node:assert/strict');
const { test, before, after } = require('node:test');
const { webkit } = require('playwright');
const { mount, date } = require('./iphone-fixture.cjs');

let browser;
before(async () => {
  browser = await webkit.launch({ headless: true });
  console.log('WebKit', browser.version(), '· iPhone 14 emulation · mocked HA');
});
after(async () => { await browser?.close(); });

const languages = {
  ru: { dir: 'ltr', hourly: 'Отклонения по часам', overview: 'Обзор', month: 'Месяц', more: 'Ещё', bill: 'Сверка со счётом' },
  en: { dir: 'ltr', hourly: 'Hourly deviations', overview: 'Overview', month: 'Month', more: 'More', bill: 'Bill comparison' },
  he: { dir: 'rtl', hourly: 'סטיות לפי שעה', overview: 'סקירה', month: 'חודש', more: 'עוד', bill: 'השוואה לחשבון' },
};

async function fits(locator) {
  const excess = await locator.evaluate(el => el.scrollWidth - el.clientWidth);
  assert.ok(excess <= 1, locator + ' horizontal overflow: ' + excess + 'px');
}

async function target(locator) {
  const box = await locator.boundingBox();
  assert.ok(box && box.width >= 44 && box.height >= 44, locator + ' ' + JSON.stringify(box));
}

async function checkLanguage(root, lang) {
  assert.equal(await root.getAttribute('lang'), lang);
  assert.equal(await root.evaluate(el => getComputedStyle(el).direction), languages[lang].dir);
  await fits(root);
}

async function forecast({ page, card, device }, lang) {
  const root = card.locator('ha-card');
  const svg = card.locator('.chart-wrap > svg');
  assert.deepEqual(await page.evaluate(() => [innerWidth, innerHeight, devicePixelRatio]),
    [device.viewport.width, device.viewport.height, device.deviceScaleFactor]);
  await checkLanguage(root, lang);
  assert.equal(await svg.evaluate(el => getComputedStyle(el).direction), 'ltr');
  const lines = await svg.locator('.series-line').evaluateAll(paths =>
    paths.map(path => [path.dataset.series, path.getTotalLength() > 100 && !/NaN|Infinity/.test(path.getAttribute('d'))]));
  assert.deepEqual(lines, [['yesterday', true], ['today', true], ['forecast', true]]);
  await svg.scrollIntoViewIfNeeded();
  const box = await svg.boundingBox();
  assert.ok(box.x >= 0 && box.x + box.width <= device.viewport.width);
  // Synthetic pointer events test the tooltip independently of tap/leave ordering.
  await svg.dispatchEvent('pointerdown', { pointerType: 'touch', clientX: box.x + box.width * 0.4, clientY: box.y + 100 });
  const tip = card.locator('.chart-tooltip');
  await tip.waitFor();
  const time = await tip.locator('b').innerText();
  const values = await tip.innerText();
  for (const value of ['3.00', '4.00', '5.00', '6.00', '1.000']) assert.ok(values.includes(value), values);
  if (lang !== 'ru') assert.doesNotMatch(values, /[А-Яа-яЁё]/);
  await svg.dispatchEvent('pointermove', { pointerType: 'touch', clientX: box.x + box.width * 0.5, clientY: box.y + 100 });
  assert.notEqual(await tip.locator('b').innerText(), time);
  await svg.dispatchEvent('pointerleave', { pointerType: 'touch' });
  await tip.waitFor({ state: 'hidden' });

  const toggle = card.locator('[data-toggle="2"]');
  await target(toggle);
  await toggle.tap();
  assert.equal(await svg.locator('[data-series="forecast"]').count(), 0);
  await toggle.tap();
  assert.equal(await svg.locator('[data-series="forecast"]').count(), 1);
  const hourly = card.locator('.hourly-comparison');
  assert.equal(await hourly.locator('summary').innerText(), languages[lang].hourly);
  const beforeDetails = await svg.elementHandle();
  const oldHeight = await card.evaluate(el => el.clientHeight);
  await hourly.locator('summary').tap();
  const rows = hourly.locator('tbody tr');
  await rows.first().waitFor();
  assert.equal(await rows.count(), 24);
  // Let ResizeObserver run after the table opens, then verify the same SVG survived.
  await card.evaluate(async () => {
    for (let i = 0; i < 3; i++) await new Promise(resolve => requestAnimationFrame(resolve));
  });
  assert.ok(await card.evaluate(el => el.clientHeight) > oldHeight);
  assert.ok(await beforeDetails.evaluate(el => el.isConnected), 'height change replaced the chart');
  await beforeDetails.dispose();
  assert.deepEqual(await rows.first().locator('td').allTextContents(), ['4.00', '-1.00']);
  assert.deepEqual(await rows.last().locator('td').allTextContents(), ['—', '—']);
  await fits(root);
  await fits(page.locator('html'));

  for (const [period, count] of [['month', 31], ['week', 7]]) {
    const button = card.locator('[data-period="' + period + '"]');
    await button.tap();
    assert.equal(await button.getAttribute('aria-pressed'), 'true');
    assert.equal(await card.locator('.chart-wrap [data-date]').count(), count);
    await fits(root);
  }
  const day = card.locator('.chart-wrap [data-date="' + date + '"]');
  await target(day);
  await day.tap();
  await svg.waitFor();
  assert.equal(await card.locator('[data-period="day"]').getAttribute('aria-pressed'), 'true');
  assert.equal(await card.locator('.date-nav input').inputValue(), date);
}

for (const lang of Object.keys(languages)) {
  test(lang + ' · chart, tooltip, hourly table and drill-down', () =>
    mount(browser, lang, false, app => forecast(app, lang)));
}

// Software-generated touches exercise the handlers. OS gesture arbitration needs a real phone.
async function gestures({ card }) {
  const wrap = card.locator('.chart-wrap');
  const svg = wrap.locator(':scope > svg');
  await wrap.evaluate(el => el.scrollIntoView({ block: 'center' }));
  const box = await wrap.boundingBox();
  const send = (type, ...offsets) => wrap.dispatchEvent(type, {
    touches: offsets.map((offset, i) => ({
      identifier: i + 1, clientX: box.x + box.width / 2 + offset, clientY: box.y + box.height / 2,
    })),
  });
  const view = () => card.evaluate(el => [...el._view]);
  const action = () => wrap.evaluate(el => getComputedStyle(el).touchAction);
  assert.equal(await action(), 'pan-y');
  const initial = await svg.locator('[data-series="today"]').getAttribute('d');
  const original = await svg.elementHandle();
  await send('touchstart', -40);
  await send('touchstart', -40, 40);
  await send('touchmove', -80, 80);
  assert.equal(await original.evaluate(el => el.isConnected), true);
  assert.notEqual(await svg.locator('[data-series="today"]').getAttribute('d'), initial);
  const zoomed = await view();
  assert.ok(Math.abs(zoomed[1] - zoomed[0] - 12) < 0.01);
  assert.equal(await action(), 'none');
  await send('touchend', -80);
  await send('touchmove', -80);
  assert.deepEqual(await view(), zoomed, 'lifting one finger must not jump');
  await send('touchmove', -40);
  const panned = await view();
  assert.ok(panned[0] < zoomed[0] && panned[0] >= 0 && panned[1] <= 24);
  assert.ok(Math.abs(panned[1] - panned[0] - 12) < 0.01);
  await send('touchend');
  await send('touchstart', 0);
  await send('touchcancel');
  await send('touchmove', 40);
  assert.deepEqual(await view(), panned, 'cancelled gesture must not pan');
  await card.locator('.reset').tap();
  assert.deepEqual(await view(), [0, 24]);
  assert.equal(await action(), 'pan-y');
  assert.equal(await svg.locator('[data-series="today"]').getAttribute('d'), initial);
}

for (const lang of ['en', 'he']) {
  test(lang + ' · synthetic pinch, pan, touchcancel and tap reset', () =>
    mount(browser, lang, false, gestures));
}

// The parent owns navigation. Only the report content and its month selector
// live in the sandbox. Wait for the selected report, including direct entry.
async function visit(panel, index) {
  const parent = ({ 3: 1, 6: 7, 9: 4 })[index] ?? index;
  const frame = panel.frameLocator('iframe');
  const drawer = panel.locator('#drawer');
  const open = panel.locator('#openNav');
  await target(open);
  await open.tap();
  await drawer.waitFor();
  const item = panel.locator('button[data-page="' + parent + '"]');
  if (!await item.isVisible()) await panel.locator('#more').tap();
  await target(item);
  const label = await item.getAttribute('aria-label');
  assert.ok(label);
  await item.tap();
  await drawer.waitFor({ state: 'hidden' });
  if (parent === -1) await panel.locator('solar-comparison-card').waitFor();
  else await frame.locator('main[data-page="' + parent + '"]').waitFor();
  const title = panel.locator('h1');
  assert.equal(await title.innerText(), label);
  if (index !== parent) {
    const child = frame.locator('button[data-child="' + index + '"]');
    await target(child);
    await child.tap();
    await frame.locator('main[data-page="' + index + '"]').waitFor();
    await title.filter({ hasNotText: new RegExp('^' + label + '$') }).waitFor();
    assert.ok((await title.innerText()).trim());
  }
  assert.equal(await item.getAttribute('aria-current'), 'page');
  assert.equal(await panel.locator('nav [aria-current="page"]').count(), 1);
  return title.innerText();
}

async function balance({ page, panel }, lang) {
  const labels = languages[lang];
  await visit(panel, 0);
  const frame = panel.frameLocator('iframe');
  const html = frame.locator('html');
  const title = panel.locator('h1');
  const open = panel.locator('#openNav');
  const drawer = panel.locator('#drawer');
  const more = panel.locator('#more');
  assert.equal(await title.innerText(), labels.overview);
  await checkLanguage(html, lang);
  await fits(page.locator('html'));

  const table = frame.locator('table[data-responsive]:has(tbody tr:nth-child(12))').first();
  assert.equal(await table.isVisible(),false);
  await frame.locator('#yearTotals > summary').tap();
  await table.waitFor();
  assert.equal(await table.locator('tbody tr').count(), 12);
  assert.equal(await table.locator('th').first().innerText(), labels.month);
  const correct = await table.evaluate(el => {
    const headings = [...el.tHead.rows[0].cells].map(th => th.textContent.trim());
    return headings.length === 9 && [...el.tBodies[0].rows].every(row =>
      row.cells.length === headings.length && [...row.cells].every((cell, i) =>
        cell.dataset.label === headings[i] && getComputedStyle(cell).display === 'flex' &&
        getComputedStyle(cell, '::before').content !== 'none'));
  });
  assert.ok(correct, 'every mobile value needs its own matching column label');
  await table.locator('tbody tr').nth(8).locator('button').tap();
  assert.equal(await frame.locator('header select').first().inputValue(), '8');
  await target(open);
  await open.tap();
  await drawer.waitFor();
  const edge = await drawer.evaluate(async el => {
    await Promise.all(el.getAnimations().map(a => a.finished));
    const rect = el.getBoundingClientRect();
    return getComputedStyle(el).direction === 'rtl' ? innerWidth - rect.right : rect.left;
  });
  assert.ok(Math.abs(edge) <= 1, 'drawer must align to the leading edge');
  if (await more.isVisible()) {
    assert.equal(await more.getAttribute('aria-label'), labels.more);
    await target(more);
    await more.tap();
    assert.equal(await more.getAttribute('aria-expanded'), 'true');
    await page.keyboard.press('Escape');
    assert.equal(await more.getAttribute('aria-expanded'), 'false');
    assert.ok(await drawer.isVisible());
  }
  await panel.locator('#toggleNav').tap();
  await drawer.waitFor({ state: 'hidden' });

  for (const index of [9, 1, 3, 4, 5, 6, 7, 8, 0]) {
    const expected = await visit(panel, index);
    if (index === 9) assert.equal(expected, labels.bill);
    if (index === 6) {
      const report = frame.locator('#paybackReport');
      await report.waitFor({ timeout: 25000 });
      const text = await report.innerText();
      assert.match(text, /2027/);
      assert.match(text, /4\/12/);
      assert.match(text, {ru: /До запуска станции/, en: /Before commissioning/, he: /לפני הפעלת המערכת/}[lang]);
      await fits(html);
    }
    if (index === 7) {
      // The legacy report has neither a daily_plan nor a reserve setting.
      // Switch back from the September drill-down to the report's active month.
      await frame.locator('header select').first().selectOption('9');
      const unavailable = frame.locator('#dailyPlan');
      await unavailable.waitFor();
      assert.equal(await unavailable.locator('tbody tr').count(), 0);
      assert.match(await unavailable.innerText(), { ru: /Нет прогноза/, en: /No forecast/, he: /אין תחזית/ }[lang]);
      assert.equal(await frame.locator('#semPlan').isVisible(),false);
      await frame.locator('#monthlyScenarios > summary').tap();
      assert.match(await frame.locator('#reserveFloor').innerText(), /20%.*8\s+(кВт·ч|kWh|קוט״ש)/s);
      assert.match(await frame.locator('#loadSource').innerText(),
        { ru: /Расчёт по нагрузке дома/, en: /Estimated household demand/, he: /אומדן צריכת הבית/ }[lang]);
      const plan = frame.locator('#semPlan');
      const choose = frame.locator('#selectPlan');
      await plan.waitFor();
      await target(choose);
      assert.equal(await plan.getAttribute('data-selected'), 'false');
      await choose.tap();
      await frame.locator('#semPlan[data-selected="true"]').waitFor();
      assert.match(await plan.getAttribute('data-mode'), /^[0456789]$/);
      assert.match(await plan.getAttribute('data-morning'), /^(true|false)$/);
      assert.match(await plan.getAttribute('data-reserve-w'), /^\d+$/);
      assert.doesNotMatch(await plan.innerText(), /NaN|undefined|Infinity/);
      await fits(html);
      await choose.tap();
      await frame.locator('#semPlan[data-selected="false"]').waitFor();
    }
    const content = await frame.locator('main').innerText();
    assert.doesNotMatch(content, /NaN|undefined|Infinity/);
    if (lang !== 'ru') assert.doesNotMatch(content, /[А-Яа-яЁё]/);
    await fits(html);
    await fits(panel);
  }

  const next = lang === 'he' ? 'en' : 'he';
  await panel.locator('#uiLanguage').selectOption(next);
  await frame.locator('html[lang="' + next + '"]').waitFor();
  assert.equal(await panel.locator('header').getAttribute('dir'), languages[next].dir);
  assert.equal(await title.innerText(), languages[next].overview);
  await checkLanguage(html, next);
}

async function returnToForecast({ panel, card }, lang) {
  await visit(panel, 0);
  await visit(panel, -1);
  await card.waitFor();
  // Give ResizeObserver and the next paint a chance to report any layout loop.
  const sizes = await card.evaluate(async el => {
    const frames = [];
    for (let i = 0; i < 4; i++) {
      await new Promise(resolve => requestAnimationFrame(resolve));
      const svg = el.shadowRoot.querySelector('.chart-wrap > svg');
      frames.push([el.clientWidth, el.clientHeight, svg.viewBox.baseVal.width]);
    }
    return frames;
  });
  assert.deepEqual(sizes[3], sizes[2], 'chart layout still changing after return');
  assert.ok(sizes[3][0] > 0 && sizes[3][1] > 0 && sizes[3][2] > 0);
  await checkLanguage(card.locator('ha-card'), lang);
  await card.locator('[data-toggle="2"]').tap();
  assert.equal(await card.locator('[data-series="forecast"]').count(), 0);
}

for (const lang of Object.keys(languages)) {
  test(lang + ' · balance drawer, contextual reports and responsive tables', () =>
    mount(browser, lang, false, app => balance(app, lang)));
  test(lang + ' · return to forecast without layout errors', () =>
    mount(browser, lang, false, app => returnToForecast(app, lang)));
}

test('landscape · switching RU → HE → EN in the forecast panel', () =>
  mount(browser, 'ru', true, async ({ page, card, panel, device }) => {
    assert.equal(await page.evaluate(() => innerWidth), device.viewport.width);
    for (const lang of ['ru', 'he', 'en']) {
      await panel.locator('#uiLanguage').selectOption(lang);
      await checkLanguage(card.locator('ha-card'), lang);
      assert.equal(await panel.locator('header').getAttribute('dir'), languages[lang].dir);
      assert.equal(await card.locator('.hourly-comparison summary').innerText(), languages[lang].hourly);
      await fits(page.locator('html'));
    }
    await card.locator('.expand').tap();
    assert.equal(await card.getAttribute('expanded'), '');
    await card.locator('.expand').tap();
    assert.equal(await card.getAttribute('expanded'), null);
  }));

for (const lang of ['ru', 'en', 'he']) {
  test(lang + ' · tariff estimate and SEM diagnostics on mobile', () =>
    mount(browser, lang, false, async ({ panel }) => {
      await panel.evaluate(host => {
        const call=host.hass.callApi;
        host.hass.callApi=async (...args)=>{
          const data=await call(...args);
          if(args[1].includes('/balance/')){
            data.sem_check='different';
            data.grid['2026-10-01']={grid_import:1,cheap:.5,estimated_hour:1};
            data.rates[9].start_minute=17;
            data.rates[9].end_minute=43;
            data.tariff_windows={'2026-10-01':[[1397,1440]]};
          }
          return data;
        };
      });
      await visit(panel, 0);
      const frame=panel.frameLocator('iframe');
      const main=frame.locator('main');
      const copy=await main.innerText();
      assert.match(copy,/SEM/);
      assert.match(copy,({ru:/оценочной/,en:/estimated tariff split/,he:/חלוקה משוערת/})[lang]);
      await fits(frame.locator('html'));
    }));
}

test('tariff estimates, SEM schedule and saved comparison on iPhone', () =>
  mount(browser, 'ru', false, async ({ panel }) => {
    await panel.evaluate(host => {
      const call = host.hass.callApi;
      host.hass = { ...host.hass, callApi: async (...args) => {
        const report = await call(...args);
        if (!report.rates) return report;
        const rates = { ...report.rates[9], start: 23, start_minute: 37, end: 7, end_minute: 15 };
        report.rates[9] = rates;
        report.sem_check = 'different';
        report.sem_schedule = { start: '23:00:00', end: '07:00:00', week1: true };
        report.grid['2026-10-22'] = { grid_import: 4, cheap: 3, estimated_hour: 1, estimated_kwh: 1.2345 };
        return report;
      }};
    });
    const frame = panel.frameLocator('iframe');
    await visit(panel, 8);
    const body = await frame.locator('main').innerText();
    assert.match(body, /23:37–07:15/);
    assert.match(body, /отличается/);
    assert.match(body, /23:00–07:00/);
    await fits(frame.locator('html'));
    await visit(panel, 9);
    const input = name => frame.locator('#inv-' + name);
    await input('from').fill('2026-10-22');
    await input('to').fill('2026-10-22');
    await input('meter').fill('4000');
    await frame.getByRole('button',{name:'Сохранить сверку'}).tap();
    const saved = frame.locator('#history button').first();
    await saved.waitFor();
    await input('meter').fill('123');
    await saved.tap();
    assert.equal(await input('meter').inputValue(), '4000');
    await frame.locator('.bill-tabs button').last().tap();
    await frame.getByRole('button',{name:'Рассчитать',exact:true}).tap();
    const result = await frame.locator('#results').innerText();
    assert.match(result, /2,23/);
    assert.match(result, /1,2345 кВт·ч/);
    assert.match(result, /30,9%/);
    assert.match(result, /оценочной/);
  }));


test('daily plan · two-day SOC continuity, responsive labels and scrolling in RTL', () =>
  mount(browser, 'he', false, async ({ page, panel }) => {
    await page.setViewportSize({ width: 320, height: 568 });
    await visit(panel, 7);
    const frame = panel.frameLocator('iframe');
    const daily = frame.locator('#dailyPlan');
    const rows = daily.locator('tbody tr');
    const buttons = daily.locator('[data-plan-day]');
    await buttons.first().waitFor();
    assert.equal(await daily.locator('table').isVisible(), false);
    assert.equal(await frame.locator('#semPlan').isVisible(), false);
    assert.equal(await buttons.count(), 2);
    await target(buttons.last());
    assert.match(await daily.locator('.charge-values').innerText(), /52%.*44%.*61%/s);
    await buttons.last().tap();
    assert.equal(await buttons.last().getAttribute('aria-pressed'), 'true');
    assert.match(await daily.locator('.charge-values').innerText(), /61%.*26%.*39%/s);
    await daily.locator('.daily-reason summary').tap();
    assert.match(await daily.locator('.daily-reason').innerText(), /₪0\.1.*₪0\.16/s);
    await buttons.first().tap();
    assert.equal(await daily.locator('.daily-reason').evaluate(el=>el.open),true);
    await daily.locator('.daily-reason summary').tap();
    const summary = daily.locator('.plan-numbers summary');
    await target(summary);
    await summary.tap();
    await rows.first().waitFor();
    assert.equal(await rows.count(), 2);
    await checkLanguage(frame.locator('html'), 'he');
    await fits(panel);
    await fits(daily);
    const [first, second] = await rows.allInnerTexts();
    assert.match(first, /52\s*%.*61\s*%/s);
    assert.match(first, /68\.5/);
    assert.match(second, /61\s*%.*39\s*%/s);
    assert.match(second, /26\.5/);
    assert.doesNotMatch(await daily.innerText(), /NaN|undefined|Infinity|[А-Яа-яЁё]/);
    assert.ok(await daily.locator('table').evaluate(el => {
      const labels = [...el.tHead.rows[0].cells].map(cell => cell.textContent.trim());
      return [...el.tBodies[0].rows].every(row => row.cells.length === labels.length &&
        [...row.cells].every((cell, i) => cell.dataset.label === labels[i] &&
          getComputedStyle(cell, '::before').content !== 'none' && cell.scrollWidth <= cell.clientWidth + 1));
    }), 'every daily value fits with a matching RTL label');
    const last = rows.last().locator('td').last();
    await last.scrollIntoViewIfNeeded();
    assert.ok(await last.evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.left >= -1 && r.right <= innerWidth + 1 && r.top >= -1 && r.bottom <= innerHeight + 1;
    }), 'the final value is reachable on a narrow iPhone');
    const details = await daily.locator('.plan-numbers').innerText();
    assert.match(details, /2026-10-24.*44%.*שינוי מצב.*₪0\.7 \/ ₪0\.16/s);
    assert.match(details, /2026-10-25.*26%.*שמירת מצב.*₪0\.1 \/ ₪0\.16/s);
    await fits(frame.locator('html'));
  }, { dailyPlan: true }));

test('unavailable Sungrow reserve suppresses even a cached daily plan', () =>
  mount(browser, 'en', false, async ({ panel }) => {
    await panel.evaluate(host => {
      const call = host.hass.callApi;
      host.hass = { ...host.hass, callApi: async (...args) => {
        const report = await call(...args);
        if (!report.rates) return report;
        report.reserve_source = 'unavailable';
        report.reserve_entity = 'number.sungrow_backup';
        report.options.reserve_pct = 100;
        return report;
      }};
    });
    await visit(panel, 7);
    const frame = panel.frameLocator('iframe');
    const missing = frame.locator('#reserveMissing');
    await missing.waitFor();
    assert.match(await missing.innerText(), /reserve/i);
    assert.equal(await frame.locator('#semPlan, #selectPlan, #dailyPlan').count(), 0);
    assert.doesNotMatch(await frame.locator('main').innerText(), /NaN|undefined|Infinity|[А-Яа-яЁё]/);
    await fits(frame.locator('html'));
  }, { dailyPlan: true }));

test('landscape · overflow menu and theme on direct report entry', () =>
  mount(browser, 'he', true, async ({ page, panel, card }) => {
    const more = panel.locator('#more');
    const theme = panel.locator('#theme');
    await panel.locator('#openNav').tap();
    await target(more);
    assert.equal(await more.getAttribute('aria-label'), languages.he.more);
    await more.tap();
    assert.equal(await more.getAttribute('aria-expanded'), 'true');
    await page.keyboard.press('Escape');
    assert.equal(await more.getAttribute('aria-expanded'), 'false');
    assert.ok(await panel.locator('#drawer').isVisible());
    await panel.locator('#toggleNav').tap();
    await panel.locator('#drawer').waitFor({ state: 'hidden' });
    await target(theme);
    await theme.tap();
    assert.equal(await theme.getAttribute('aria-pressed'), 'true');
    await visit(panel, 4);
    const frame = panel.frameLocator('iframe');
    await frame.locator('body.dark').waitFor();
    await theme.tap();
    await frame.locator('body:not(.dark)').waitFor();
    assert.equal(await theme.getAttribute('aria-pressed'), 'false');
    await visit(panel, -1);
    await checkLanguage(card.locator('ha-card'), 'he');
    await fits(page.locator('html'));
  }));

test('battery preview · sale gain is separate from mode gain and home demand', () =>
  mount(browser, 'ru', false, async ({ panel }) => {
    await panel.evaluate(host => {
      const call = host.hass.callApi;
      host.hass = { ...host.hass, callApi: async (...args) => {
        const report = await call(...args);
        if (!report.daily_plan) return report;
        const plan = report.daily_plan;
        plan.at = plan.date + 'T04:20:00+03:00';
        Object.assign(plan.days[0], {
          sell:true, morning_slots:['06:15','06:30'], morning_kwh:3.9, home_kwh:14.2,
          morning_gain:1.42, morning_effect:{export:1.87,imports:-.24,wear:-.21,storage:0},
          delta:6.65, min_time:'07:30', soc_trace:[[10,52],[15,44],[30,75],[50,61]]
        });
        return report;
      }};
    });
    await visit(panel, 0);
    const f=panel.frameLocator('iframe');
    const jump=f.locator('.today-link');
    await target(jump);
    assert.match(await jump.innerText(),/3,9.*61%/s);
    await jump.tap();
    const answer=f.locator('#dailyAnswer');
    await answer.waitFor();
    assert.match(await answer.locator('.value-line').innerText(),/1,42/);
    assert.doesNotMatch(await answer.locator('.value-line').innerText(),/6,65/);
    assert.match(await answer.innerText(),/06:15.*SEM.*07:30/s);
    assert.equal(await answer.locator('.charge-plot').count(),1);
    await answer.locator('summary').tap();
    assert.match(await answer.innerText(),/14,2.*3,9.*1,87.*0,24.*0,21.*1,42.*6,65/s);
    await f.locator('[data-plan-day="1"]').tap();
    assert.equal(await answer.locator('.charge-plot').count(),0);
    assert.doesNotMatch(await answer.innerText(),/1,42|06:15/);
    await fits(f.locator('html'));
  }, {dailyPlan:true}));

test('SEM opt-in · admin, explicit user action, real entity ID, live plan and pause', () =>
  mount(browser, 'ru', false, async ({page,panel}) => {
    await page.setViewportSize({width:320,height:568});
    await panel.evaluate(host=>{
      window.modelCalls=[];
      const key='switch.custom_sem';
      const call=host.hass.callApi;
      window.setSem=(state,status,reason)=>{
        const entity={state,attributes:{sem_model_control:true,model_status:status,reason,target_w:7500,gain:0.7,expires_at:Date.now()/1000+900,
          display:{version:1,revision:'a'.repeat(32),base_w:15100,running:true,grid:true,
            solar:{version:1,accepted:status==='active',weather:'fresh',updated:Date.now()/1000-10}}}};
        host.hass={...host.hass,states:{...host.hass.states,'switch.sem_grid_target':{state:'on'},[key]:entity}};
      };
      host.hass={...host.hass,callService:async (...args)=>{
        window.modelCalls.push(args);
        if(args[1]==='turn_on')window.setSem('on','active','active');
        else window.setSem('off','off','off');
      },callApi:async(...args)=>{
        const r=await call(...args);
        if(!r.daily_plan)return r;
        const state=host.hass.states[key],enabled=state.state==='on',plan=structuredClone(r.daily_plan);
        plan.control=enabled;
        plan.revision=window.revision||"a".repeat(32);
        for(const x of plan.days)x.baseline_w=15100;
        return {...r,model_entity_id:key,model_enabled:enabled,daily_plan:enabled&&state.attributes.model_status!=='active'?null:plan};
      }};
      window.setSem('off','off','off');
    });
    await visit(panel,7);
    const sw=panel.locator('#modelSwitch'),frame=panel.frameLocator('iframe'),daily=frame.locator('#dailyPlan');
    await sw.waitFor();
    await target(sw);
    await fits(panel.locator('#modelControl'));
    await panel.evaluate(host=>{
      const states={...host.hass.states};
      states['switch.custom_sem']={state:'off',attributes:{model_status:'off'}};
      host.hass={...host.hass,states};
    });
    assert.equal(await sw.isDisabled(),true);
    await page.evaluate(()=>window.setSem('off','off','off'));
    assert.equal(await sw.innerText(),'OFF');
    page.once('dialog',d=>d.dismiss());
    await sw.tap();
    assert.deepEqual(await page.evaluate(()=>window.modelCalls),[]);
    page.once('dialog',d=>d.accept());
    await sw.tap();
    await daily.getByText(/Прогноз для SEM/).waitFor();
    await daily.locator('.daily-reason summary').tap();
    assert.match(await daily.innerText(),/7,5.*15,1/s);
    assert.equal(await sw.innerText(),'ON');
    assert.match(await panel.locator('#modelStatus').innerText(),/7,5/);
    await fits(frame.locator('html'));
    await page.evaluate(()=>window.setSem('on','paused','weather'));
    assert.match(await panel.locator('#modelStatus').innerText(),/Пауза.*прогноз/);
    // Only the pause reason changes. No polling or timer advancement.
    await page.evaluate(()=>window.setSem('on','paused','battery'));
    assert.match(await panel.locator('#modelStatus').innerText(),/Пауза.*резерв/);
    await page.evaluate(()=>{window.revision="b".repeat(32);window.setSem('on','active','active')});
    await daily.getByText(/Активного плана нет/).waitFor();
    assert.equal(await daily.locator('tbody tr').count(),0);
    await page.evaluate(()=>window.setSem('on','paused','night'));
    await daily.getByText(/Активного плана нет/).waitFor();
    assert.match(await panel.locator('#modelStatus').innerText(),/Пауза.*солнца/);
    await sw.tap();
    await daily.getByText(/Только прогноз/).waitFor();
    assert.equal(await sw.innerText(),'OFF');
    assert.deepEqual(await page.evaluate(()=>window.modelCalls),[
      ['switch','turn_on',{entity_id:'switch.custom_sem'}],['switch','turn_off',{entity_id:'switch.custom_sem'}]]);
    await panel.evaluate(host=>{host.hass={...host.hass,user:{id:'test',is_admin:false}}});
    assert.equal(await sw.isVisible(),false);
    assert.equal(await panel.locator('iframe').count(),0);
  },{dailyPlan:true}));
