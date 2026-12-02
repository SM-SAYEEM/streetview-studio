/* Cards U1/W3 helper. node tools/dashboard_layout_check.js : tour card must not overflow at 320/360/390 px, buttons >= 44px on touch sizes. */
const puppeteer = require('puppeteer-core');
const path = require('path'); const { pathToFileURL } = require('url');
(async () => {
  const browser = await puppeteer.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox'] });
  for (const [w, h, m] of [[320, 568, true], [360, 740, true], [390, 844, true], [1100, 800, false]]) {
    const page = await browser.newPage(); await page.setViewport({ width: w, height: h, isMobile: m, hasTouch: m });
    await page.goto(pathToFileURL(path.join(__dirname, 'dashboard_card_fixture.html')).href);
    const r = await page.evaluate(() => { const vw = document.documentElement.clientWidth; const bad = [];
      document.querySelectorAll('.tour-item *, .library-toolbar *, .section-toggle').forEach(e => { const r = e.getBoundingClientRect(); if (r.width && (r.right > vw + 0.5 || r.left < -0.5)) bad.push(e.className || e.tagName); });
      const btns = [...document.querySelectorAll('.tour-actions .btn')].map(b => { const r = b.getBoundingClientRect(); return Math.round(r.width) + 'x' + Math.round(r.height); });
      const a = document.querySelector('.tour-actions').getBoundingClientRect(), p = document.querySelector('.btn.primary').getBoundingClientRect();
      return { scrollW: document.documentElement.scrollWidth, vw, overflowing: bad, btns, primaryIsRightmost: Math.abs(p.right - a.right) < 1 }; });
    console.log(`${w}x${h}`, JSON.stringify(r));
    if (w === 360) 
    await page.close();
  }
  await browser.close();
})();
