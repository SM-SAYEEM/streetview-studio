/* Cards U1/U2/U5 helper. Needs: npm i puppeteer-core ; CHROME=/path/to/chrome (optional).
 * Run from anywhere:  node tools/ui_component_check.js     (36 checks; exits 1 on the first failure)
 * Loads tools/ui_component_fixture.html, which links ../../../studio/style.css and the reference JS/CSS in ../ .
 * To test the copies you put in studio/, change the <link>/<script> paths in the fixture. */
const puppeteer = require('puppeteer-core');
const path = require('path'); const os = require('os'); const { pathToFileURL } = require('url');
const FIXTURE = pathToFileURL(path.join(__dirname, 'ui_component_fixture.html')).href;
const assert = require('assert');
(async () => {
  const browser = await puppeteer.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox', '--allow-file-access-from-files'] });
  const results = [];
  const ok = (name) => { results.push(name); console.log('PASS', name); };
  for (const vp of [{ name: 'desktop', width: 1100, height: 800, isMobile: false }, { name: 'phone360', width: 360, height: 740, isMobile: true, hasTouch: true }]) {
    const page = await browser.newPage();
    await page.setViewport(vp);
    const errors = []; page.on('pageerror', e => errors.push(String(e)));
    await page.goto(FIXTURE);
    // --- menu opens in body (portal), positioned inside the viewport ---
    await page.click('#more1');
    let st = await page.evaluate(() => { const m = document.querySelector('.actions-menu'); const r = m.getBoundingClientRect();
      return { parent: m.parentElement.tagName, left: r.left, right: r.right, top: r.top, bottom: r.bottom, vw: innerWidth, vh: innerHeight, sheet: m.classList.contains('actions-sheet'),
        expanded: document.getElementById('more1').getAttribute('aria-expanded'), focus: document.activeElement.textContent, firstItemH: m.querySelector('.actions-item').getBoundingClientRect().height,
        html: m.innerHTML.includes('<b>x</b>') }; });
    assert.strictEqual(st.parent, 'BODY'); assert.ok(st.left >= 0 && st.right <= st.vw + 0.5, JSON.stringify(st)); assert.ok(st.top >= 0 && st.bottom <= st.vh + 0.5, JSON.stringify(st));
    assert.strictEqual(st.expanded, 'true'); assert.strictEqual(st.focus, 'Verify'); assert.ok(st.firstItemH >= 44, 'tap target ' + st.firstItemH); assert.strictEqual(st.html, false, 'labels must be text, not HTML');
    assert.strictEqual(st.sheet, vp.isMobile); ok(vp.name + ': menu portal, in viewport, sheet=' + st.sheet + ', items>=44px, labels are text');
    // keyboard: down skips disabled item, wraps, Escape returns focus
    await page.keyboard.press('ArrowDown'); await page.keyboard.press('ArrowDown');
    let f = await page.evaluate(() => document.activeElement.textContent); assert.strictEqual(f, 'Rename <b>x</b>');
    await page.keyboard.press('ArrowDown'); f = await page.evaluate(() => document.activeElement.textContent); assert.ok(f.startsWith('Offload'), 'disabled Trim must be skipped: ' + f);
    await page.keyboard.press('End'); f = await page.evaluate(() => document.activeElement.textContent); assert.ok(f.startsWith('Delete Permanently'));
    await page.keyboard.press('ArrowDown'); f = await page.evaluate(() => document.activeElement.textContent); assert.strictEqual(f, 'Verify');
    await page.keyboard.press('Escape');
    st = await page.evaluate(() => ({ n: document.querySelectorAll('.actions-menu').length, focus: document.activeElement.id, exp: document.getElementById('more1').getAttribute('aria-expanded') }));
    assert.deepStrictEqual(st, { n: 0, focus: 'more1', exp: 'false' }); ok(vp.name + ': keyboard nav (skips disabled, wraps), Escape closes + restores focus');
    // select item runs callback once, closes
    await page.click('#more1'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter');
    st = await page.evaluate(() => ({ log: log.slice(), n: document.querySelectorAll('.actions-menu').length })); assert.deepStrictEqual(st, { log: ['copies'], n: 0 }); ok(vp.name + ': Enter selects once and closes');
    // clicking a disabled item does nothing and keeps menu open
    await page.click('#more1'); await page.evaluate(() => [...document.querySelectorAll('.actions-item')].find(e => e.textContent === 'Trim').click());
    st = await page.evaluate(() => ({ log: log.length, n: document.querySelectorAll('.actions-menu').length })); assert.deepStrictEqual(st, { log: 1, n: 1 }); ok(vp.name + ': disabled item is inert');
    // outside press closes; second menu closes first (only one open)
    await page.mouse.click(5, 5); st = await page.evaluate(() => document.querySelectorAll('.actions-menu').length); assert.strictEqual(st, 0); ok(vp.name + ': outside press closes');
    await page.click('#more1'); await page.evaluate(() => document.getElementById('more2').scrollIntoView()); // scroll closes
    st = await page.evaluate(() => document.querySelectorAll('.actions-menu').length); assert.strictEqual(st, 0); ok(vp.name + ': scroll closes menu');
    // flip above for lower button (desktop only; sheet on phone)
    if (!vp.isMobile) {
      await page.evaluate(() => window.scrollTo(0, 0)); await page.setViewport({ ...vp, height: 330 });
      await page.evaluate(() => document.getElementById('more2').scrollIntoView({ block: 'end' }));
      await page.click('#more2');
      st = await page.evaluate(() => { const m = document.querySelector('.actions-menu').getBoundingClientRect(); const b = document.getElementById('more2').getBoundingClientRect(); return { menuBottom: m.bottom, btnTop: b.top, top: m.top, vh: innerHeight }; });
      assert.ok(st.top >= 0 && st.menuBottom <= st.vh && (st.menuBottom <= st.btnTop + 0.5 || st.top >= st.btnTop), JSON.stringify(st)); ok('desktop: menu never covers its button and stays inside a 330px-high viewport (scrolls inside if needed)');
      await page.keyboard.press('Escape'); await page.setViewport({ ...vp, height: 600 }); await page.evaluate(() => document.getElementById('more2').scrollIntoView({ block: 'end' })); await page.click('#more2');
      st = await page.evaluate(() => { const m = document.querySelector('.actions-menu').getBoundingClientRect(); const b = document.getElementById('more2').getBoundingClientRect(); return { menuBottom: m.bottom, btnTop: b.top }; });
      assert.ok(st.menuBottom <= st.btnTop + 0.5, 'should flip above at 600px: ' + JSON.stringify(st)); ok('desktop: menu flips above the button when it fits there');
      await page.keyboard.press('Escape'); await page.setViewport(vp);
    }
    // collapse + persistence
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.click('#sec-head');
    st = await page.evaluate(() => ({ hidden: document.getElementById('sec-body').hidden, disp: getComputedStyle(document.getElementById('sec-body')).display, exp: document.getElementById('sec-head').getAttribute('aria-expanded'), ls: localStorage.getItem('svs.collapsed.v1') }));
    assert.deepStrictEqual(st, { hidden: true, disp: 'none', exp: 'false', ls: '{"saved-tours":true}' }); ok(vp.name + ': section collapses, aria-expanded=false, state saved');
    await page.reload(); st = await page.evaluate(() => document.getElementById('sec-body').hidden); assert.strictEqual(st, true); ok(vp.name + ': collapsed state survives reload');
    await page.evaluate(() => localStorage.setItem('svs.collapsed.v1', '[1,2')); await page.reload();
    st = await page.evaluate(() => document.getElementById('sec-body').hidden); assert.strictEqual(st, false); ok(vp.name + ': corrupt localStorage -> default (expanded), no crash');
    await page.evaluate(() => { Storage.prototype.setItem = () => { throw new Error('quota'); }; });
    await page.click('#sec-head'); st = await page.evaluate(() => document.getElementById('sec-body').hidden); assert.strictEqual(st, true); ok(vp.name + ': setItem throwing does not break toggle');
    await page.evaluate(() => localStorage.clear());
    // forceOpen: shown despite saved collapsed state, toggling is not saved
    await page.reload();
    await page.evaluate(() => { localStorage.setItem('svs.collapsed.v1', '{"fx":true}'); const h = document.createElement('button'), b = document.createElement('div'); h.id = 'fxh'; b.id = 'fxb'; document.body.append(h, b); UiState.makeCollapsible('fx', h, b, false, true); });
    st = await page.evaluate(() => ({ hidden: document.getElementById('fxb').hidden, saved: localStorage.getItem('svs.collapsed.v1') })); assert.deepStrictEqual(st, { hidden: false, saved: '{"fx":true}' });
    await page.evaluate(() => document.getElementById('fxh').click()); st = await page.evaluate(() => ({ hidden: document.getElementById('fxb').hidden, saved: localStorage.getItem('svs.collapsed.v1') })); assert.deepStrictEqual(st, { hidden: true, saved: '{"fx":true}' }); ok(vp.name + ': forceOpen ignores saved state and never saves');
    await page.evaluate(() => { document.getElementById('fxh').remove(); document.getElementById('fxb').remove(); localStorage.clear(); });
    // typed confirm
    await page.reload();
    await page.evaluate(() => { window.res = null; askTypedConfirm({ title: 'Delete <i>x</i>', lines: ['Line <b>a</b>'], phrase: 'DELETE TOUR', confirmLabel: 'Delete', withNote: 'Backup?' }).then(r => window.res = r); });
    st = await page.evaluate(() => { const c = document.querySelector('.typed-confirm'); return { dis: c.querySelector('.btn.danger').disabled, h: c.querySelector('h2').innerHTML, p: c.querySelector('p').innerHTML, active: document.activeElement.type, inCard: c.getBoundingClientRect().right <= innerWidth + 0.5 && c.getBoundingClientRect().left >= 0 }; });
    assert.strictEqual(st.dis, true); assert.ok(!st.h.includes('<i>'), 'heading must be text'); assert.ok(!st.p.includes('<b>')); assert.ok(st.inCard); ok(vp.name + ': typed confirm opens, confirm disabled, text not HTML, fits viewport');
    const inputs = await page.$$('.typed-confirm input');
    await inputs[0].type('D:\\Backup\\x');
    for (const bad of ['delete tour', 'DELETE', 'DELETE TOUR!', 'DELETETOUR', 'DELETE  TOUR']) {
      await inputs[1].focus(); await page.evaluate(() => document.querySelectorAll('.typed-confirm input')[1].select()); await page.keyboard.press('Backspace'); await inputs[1].type(bad);
      st = await page.evaluate(() => document.querySelector('.typed-confirm .btn.danger').disabled); assert.strictEqual(st, true, 'must stay disabled for ' + bad);
    }
    await inputs[1].focus(); await page.evaluate(() => document.querySelectorAll('.typed-confirm input')[1].select()); await page.keyboard.press('Backspace'); await inputs[1].type('  DELETE TOUR ');
    st = await page.evaluate(() => document.querySelector('.typed-confirm .btn.danger').disabled); assert.strictEqual(st, false); ok(vp.name + ': only exact DELETE TOUR enables (edge spaces forgiven; case/spacing/partial rejected)');
    await page.keyboard.press('Enter');
    st = await page.evaluate(() => ({ res: window.res, open: !!document.querySelector('.typed-confirm') }));
    assert.deepStrictEqual(st, { res: { confirmed: true, note: 'D:\\Backup\\x' }, open: false }); ok(vp.name + ': Enter confirms, returns note, closes');
    // Escape / backdrop cancel; Enter on disabled does nothing
    await page.evaluate(() => { window.res = null; askTypedConfirm({ title: 't', lines: [], phrase: 'DELETE TOUR' }).then(r => window.res = r); });
    await page.keyboard.press('Enter'); st = await page.evaluate(() => ({ res: window.res, open: !!document.querySelector('.typed-confirm') })); assert.deepStrictEqual(st, { res: null, open: true });
    await page.keyboard.press('Escape'); await new Promise(r => setTimeout(r, 30)); st = await page.evaluate(() => window.res); assert.deepStrictEqual(st, { confirmed: false, note: '' }); ok(vp.name + ': Enter on empty input does nothing; Escape cancels');
    await page.evaluate(() => { window.res = null; askTypedConfirm({ title: 't', lines: [], phrase: 'DELETE TOUR' }).then(r => window.res = r); });
    await page.mouse.click(2, 2); await new Promise(r => setTimeout(r, 30)); st = await page.evaluate(() => window.res); assert.deepStrictEqual(st, { confirmed: false, note: '' }); ok(vp.name + ': backdrop press cancels');
    // typed confirm over a backdrop-filter card must still cover viewport (modal appended to body)
    await page.evaluate(() => { askTypedConfirm({ title: 't', lines: [], phrase: 'DELETE TOUR' }); });
    st = await page.evaluate(() => { const b = document.querySelector('.typed-confirm-backdrop').getBoundingClientRect(); return { w: b.width, h: b.height, vw: innerWidth, vh: innerHeight, inputFont: parseFloat(getComputedStyle(document.querySelector('.typed-confirm input')).fontSize) }; });
    assert.ok(Math.abs(st.w - st.vw) < 1 && Math.abs(st.h - st.vh) < 1); assert.ok(st.inputFont >= 16, 'iOS zoom guard'); ok(vp.name + ': modal covers full viewport; input font >= 16px (no iOS zoom)');
    assert.deepStrictEqual(errors, []);
    await page.screenshot({ path: path.join(os.tmpdir(), `${vp.name}_modal.png`) });
    await page.close();
  }
  await browser.close();
  console.log('ALL', results.length, 'checks passed');
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
