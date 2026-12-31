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
// Nachbessern und zurück
let sent; await p.unroute('**/api/build/run');
await p.route('**/api/build/run', r => { sent = r.request().postDataJSON(); r.fulfill({ json: { ok: true, html: '<h1 id=t>neu</h1>', model: 'attrappe' } }); });
await p.fill('#bs-change', 'größer'); await p.click('#bs-improve'); await p.waitForTimeout(500);
ok(sent.change === 'größer' && sent.html.includes('läuft'), 'änderung schickt bisherigen stand');
ok(await p.frameLocator('#view-build iframe').locator('#t').textContent() === 'neu', 'neue fassung');
await p.click('#bs-undo'); await p.waitForTimeout(700);
ok(await p.frameLocator('#view-build iframe').locator('#t').textContent() === 'läuft', 'vorige fassung');
// Vorlagen und Design-Systeme führen in die Bau-Seite
await p.evaluate(() => window.app.showView('templates'));
await p.click('#view-templates .bk-card button >> nth=0');
ok((await p.inputValue('#bs-wish')).includes('Dashboard'), 'vorlage übernommen');
await p.evaluate(() => window.app.showView('systems')); await p.waitForTimeout(400);
if (process.env.SHOT2) await p.screenshot({ path: process.env.SHOT2 });
await p.fill('#sy-q', 'contrast'); await p.click('[aria-label="Mit DkZ contrast bauen"]');
ok(await p.inputValue('#bs-style') === 'dkz:contrast', 'stil übernommen');
// frisch geladen: Stil wählen, bevor die Bau-Seite je offen war
await p.reload(); await p.waitForTimeout(300);
await p.evaluate(() => window.app.showView('systems')); await p.waitForTimeout(400);
await p.click('[aria-label="Mit DkZ light bauen"]'); await p.waitForTimeout(400);
ok(await p.inputValue('#bs-style') === 'dkz:light', 'stil auch beim ersten öffnen');
ok(!errs.length, 'keine pageerror ' + errs.join('|'));
if (process.env.SHOT) await p.screenshot({ path: process.env.SHOT, fullPage: true });
await b.close(); console.log(`PASS=${pass} FAIL=${fail}`); process.exit(fail ? 1 : 0);
