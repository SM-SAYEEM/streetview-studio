/* Card W3 helper (optional, needs: npm i puppeteer-core, and a Chrome/Chromium path).
 * Measures the viewer HUD at phone sizes. Usage:
 *   node mobile_layout_check.js <extra.css> <screenshot-prefix>
 * It loads tools/viewer_layout_fixture.html (a copy of viewer.html WITHOUT scripts, with every optional control visible
 * and a long Bengali title = worst case) and prints per viewport: horizontal scroll, controls off-screen,
 * controls smaller than 44px, clipped button text and panel overlaps.
 * Try it:  node tools/mobile_layout_check.js ../mobile_viewer.css after   (and with an empty css file for 'before'). */
const puppeteer = require('puppeteer-core');
const path = require('path'); const os = require('os'); const { pathToFileURL } = require('url');
const fs = require('fs');
const css = process.argv[2];
(async () => {
  const browser = await puppeteer.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox'] });
  const out = {};
  for (const [w, h, mobile] of [[1280, 720, false], [320, 568, true], [360, 740, true], [390, 844, true], [740, 360, true], [844, 390, true], [600, 900, true]]) {
    const page = await browser.newPage();
    fs.copyFileSync(css, path.join(__dirname, 'EXTRA.css'));
    await page.setViewport({ width: w, height: h, isMobile: mobile, hasTouch: mobile, deviceScaleFactor: 1 });
    await page.goto(pathToFileURL(path.join(__dirname, 'viewer_layout_fixture.html')).href);
    const r = await page.evaluate(() => {
      const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
      const rect = id => { const e = document.querySelector(id); if (!e) return null; const cs = getComputedStyle(e); if (cs.display === 'none') return null; const r = e.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height) }; };
      const off = [], small = [], clipped = [];
      for (const sel of ['#nav-controls button', '#speed-select', '#top-hud button', '#top-hud select', '#route-map-canvas']) {
        document.querySelectorAll(sel).forEach(e => {
          const cs = getComputedStyle(e); if (cs.display === 'none') return; const r = e.getBoundingClientRect();
          const label = e.id || e.className || e.tagName;
          if (r.left < -0.5 || r.right > vw + 0.5 || r.top < -0.5 || r.bottom > vh + 0.5) off.push(label + ` [${Math.round(r.left)}..${Math.round(r.right)}]`);
          if (sel.startsWith('#nav') || sel.startsWith('#speed')) { if (r.height < 43.5 || r.width < 43.5) small.push(label + ` ${Math.round(r.width)}x${Math.round(r.height)}`); }
          if (e.tagName === 'BUTTON' && e.scrollWidth > e.clientWidth + 1) clipped.push(label);
        });
      }
      const sel = document.getElementById('speed-select');
      const m = document.createElement('span'); m.style.cssText = `position:absolute;visibility:hidden;white-space:nowrap;font:${getComputedStyle(sel).font}`; m.textContent = sel.options[sel.selectedIndex].text; document.body.appendChild(m);
      const selTextW = m.getBoundingClientRect().width; m.remove();
      const overlap = (a, b) => a && b && !(a.r <= b.l || b.r <= a.l || a.b <= b.t || b.b <= a.t);
      const nav = rect('#nav-controls'), map = rect('#route-map'), hud = rect('#top-hud'), mini = rect('#step-minimap'), snd = rect('#sound-message');
      return { vw, vh, scrollW: document.documentElement.scrollWidth, nav, hud, map, mini, snd, selectTextFits: selTextW + 26 <= sel.getBoundingClientRect().width, off, small, clipped,
        overlaps: { navMap: overlap(nav, map), navMini: overlap(nav, mini), hudMini: overlap(hud, mini), hudMap: overlap(hud, map), mapMini: overlap(map, mini), navSnd: overlap(nav, snd), mapSnd: overlap(map, snd) } };
    });
    out[`${w}x${h}`] = r;
    await page.screenshot({ path: path.join(os.tmpdir(), `${process.argv[3] || 'shot'}_${w}x${h}.png`) });
    await page.close();
  }
  await browser.close();
  for (const [k, r] of Object.entries(out)) {
    const bad = Object.entries(r.overlaps).filter(([, v]) => v).map(([n]) => n);
    console.log(k.padEnd(9), 'scrollW', r.scrollW, '| nav', JSON.stringify(r.nav && { l: r.nav.l, r: r.nav.r, t: r.nav.t, h: r.nav.h }), '| offscreen:', r.off.length ? r.off.join(', ') : 'none', '| <44px:', r.small.length ? r.small.join(', ') : 'none', '| clipped:', r.clipped.join(',') || 'none', '| selectFits', r.selectTextFits, '| overlaps:', bad.join(',') || 'none');
  }
})();
