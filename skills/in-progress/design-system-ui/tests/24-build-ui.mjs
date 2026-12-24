import { createRequire } from 'module';
const { chromium } = createRequire(import.meta.url)('playwright');
const base = process.env.BASE_URL || 'http://127.0.0.1:8123';
let pass = 0, fail = 0;
const ok = (c, m) => { c ? pass++ : (fail++, console.log('FAIL', m)); };
const b = await chromium.launch(), p = await b.newPage();
const errs = []; p.on('pageerror', e => errs.push(e.message));
await p.goto(base); await p.waitForTimeout(300);
await p.evaluate(() => window.app.showView('build'));
await p.waitForTimeout(400);
ok(await p.locator('#view-build .bs').count() === 1, 'seite gebaut');
ok(await p.locator('#bs-style option').count() >= 5, 'stile');
ok(await p.locator('.bs-sw span').count() > 0, 'farbfelder');
await p.fill('#bs-url', 'https://example.com/x'); await p.click('#bs-load'); await p.waitForTimeout(300);
ok((await p.locator('.bs-msg').textContent()).includes('YouTube'), 'linkfehler sichtbar');
await p.fill('#bs-wish', 'Ein Zähler'); await p.click('#bs-make'); await p.waitForTimeout(400);
ok((await p.inputValue('#bs-prompt')).includes('Ein Zähler'), 'bauanleitung');
for (const fx of ['matrix', 'tunnel', 'grid', 'particles']) {
  await p.selectOption('#bs-fx', fx); await p.waitForTimeout(200);
  ok(await p.locator('canvas.bs-fx').isVisible(), 'shader ' + fx);
}
// Modellantwort abgefangen: die Vorschau muss laufen, darf aber weder den Server noch das Elternfenster erreichen
const evil = "<!DOCTYPE html><h1 id=t>x</h1><script>t.textContent='läuft';try{parent.document.title='HACK'}catch(e){}" +
  "fetch('" + base + "/api/settings').then(()=>t.textContent='NETZ').catch(()=>{})</script>";
await p.route('**/api/build/run', r => r.fulfill({ json: { ok: true, html: evil, model: 'attrappe' } }));
await p.click('#bs-build'); await p.waitForTimeout(1200);
ok(await p.frameLocator('#view-build iframe').locator('#t').textContent() === 'läuft', 'vorschau läuft, netz gesperrt');
ok(await p.title() !== 'HACK', 'elternfenster geschützt');
ok(await p.frameLocator('#view-build iframe').locator('#dkzfx').count() === 1, 'effekt eingesetzt');
ok(await p.locator('#bs-save').isVisible(), 'speichern sichtbar');
ok(!errs.length, 'keine pageerror ' + errs.join('|'));
if (process.env.SHOT) await p.screenshot({ path: process.env.SHOT, fullPage: true });
await b.close(); console.log(`PASS=${pass} FAIL=${fail}`); process.exit(fail ? 1 : 0);
