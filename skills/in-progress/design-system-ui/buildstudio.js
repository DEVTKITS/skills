/* „Video nachbauen": Link -> Abschrift -> Wunsch + Stil -> Bauanleitung -> Seite. window.BuildStudio = {show} */
(function () {
  'use strict';
  var root, ui = {}, video = {}, styles = [], html = '', before = '', want = '', stop = null;

  function el(t, a, kids) {
    var e = document.createElement(t), k;
    for (k in (a || {})) { if (k === 'text') e.textContent = a[k]; else e.setAttribute(k, a[k]); }
    (kids || []).forEach(function (c) { e.appendChild(c); });
    return e;
  }
  function api(path, body) {
    var o = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
    return fetch(path, o).then(function (r) { return r.json(); })
      .catch(function () { return { ok: false, error: '— ausstehend —' }; });
  }
  function say(t, err) { ui.msg.textContent = t; ui.msg.className = 'bs-msg' + (err ? ' bs-err' : ''); }
  function fail(j) { say(j.error + (j.hint ? ' · ' + j.hint : ''), true); }
  function labelled(id, text, field) { field.id = id; return el('div', {}, [el('label', { for: id, text: text }), field]); }
  function button(id, text, fn) {
    var b = el('button', { type: 'button', id: id, text: text });
    b.onclick = function () { b.disabled = true; Promise.resolve(fn()).then(function () { b.disabled = false; }); };
    return b;
  }
  function chosen() { return styles.filter(function (s) { return s.id === ui.style.value; })[0]; }
  function accent() {
    var c = (chosen() || {}).colors || {}, hex = c.accent || c.primary || '#ff0033';
    if (hex.length === 4) hex = '#' + hex[1] + hex[1] + hex[2] + hex[2] + hex[3] + hex[3];
    return [1, 3, 5].map(function (i) { return parseInt(hex.substr(i, 2), 16) / 255; });
  }

  function preview() {
    var s = chosen(), sw = ui.swatch;
    sw.textContent = '';
    Object.keys((s && s.colors) || {}).forEach(function (k) {
      var i = el('span', { title: k + ' ' + s.colors[k] });
      i.style.background = s.colors[k];
      sw.appendChild(i);
    });
    ui.desc.textContent = s ? s.source + ' · ' + (s.description || '') : '';
    if (stop) stop();
    stop = window.GlFx.start(ui.canvas, ui.fx.value, accent());
    ui.canvas.hidden = !stop;
  }

  function loadVideo() {
    say('Video wird gelesen …');
    return api('/api/build/video', { url: ui.url.value }).then(function (j) {
      if (!j.ok) { video = {}; return fail(j); }
      video = j;
      ui.transcript.value = j.transcript;
      say('„' + j.title + '“ gelesen.' + (j.truncated ? ' Abschrift gekürzt.' : '') + ' ' + (j.note || ''));
    });
  }
  function makePrompt() {
    return api('/api/build/prompt', {
      title: video.title || '', chapters: video.chapters || [], transcript: ui.transcript.value,
      wish: ui.wish.value, style: ui.style.value
    }).then(function (j) {
      if (!j.ok) return fail(j);
      ui.prompt.value = j.prompt;
      say('Bauanleitung erstellt. Prüfen, ändern, dann bauen.');
    });
  }
  /* CSP steht vor allem Fremden: die gebaute Seite darf nichts nachladen und nichts senden */
  function wrap(page) {
    return '<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; ' +
      'style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data: blob:; form-action \'none\'">' +
      page.replace(/^\s*<!doctype[^>]*>/i, '') + window.GlFx.snippet(ui.fx.value, accent());
  }
  function show() {
    ui.frame.srcdoc = wrap(html);
    ui.frame.hidden = ui.save.hidden = ui.more.hidden = false;
    ui.undo.disabled = !before;
  }
  function build(change) {
    if (!ui.prompt.value.trim()) { say('Zuerst die Bauanleitung erstellen.', true); return; }
    say('Das Modell baut … das kann lokal einige Minuten dauern.');
    return api('/api/build/run', { prompt: ui.prompt.value, html: change ? html : '', change: change, model: ui.model.value }).then(function (j) {
      if (!j.ok) return fail(j);
      before = html;
      html = j.html;
      show();
      if (change) ui.change.value = '';
      say(j.truncated ? 'Das Modell hat mittendrin aufgehört, die Seite ist unvollständig. Größeren Kontext einstellen.'
        : 'Gebaut mit ' + j.model + '. Die Vorschau läuft abgeschottet.', j.truncated);
    });
  }
  function instant() {
    say('Seite wird gebaut …');
    return api('/api/build/instant', { template: ui.tpl.value, wish: ui.wish.value, style: ui.style.value,
      title: video.title || '', chapters: video.chapters || [] }).then(function (j) {
      if (!j.ok) return fail(j);
      before = html;
      html = j.html;
      show();
      say(j.name + ' gebaut, ohne KI.' + (j.example ? ' Mit Beispielinhalt: eigene Zeilen als „- Name: Text“ eintragen.' : ''));
    });
  }
  function findModels() {
    return api('/api/build/models').then(function (j) {
      var list = j.models || [];
      ui.model.textContent = '';
      list.forEach(function (m) { ui.model.appendChild(el('option', { value: m.id, text: m.name })); });
      if (!list.length) ui.model.appendChild(el('option', { value: '', text: 'kein Modell gefunden' }));
    });
  }
  function improve() {
    var c = ui.change.value.trim();
    if (!c) { say('Was soll anders werden?', true); return; }
    return build(c);
  }
  function download() {
    var a = el('a', { href: URL.createObjectURL(new Blob([wrap(html)], { type: 'text/html' })), download: 'nachbau.html' });
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function init() {
    ui.url = el('input', { type: 'url', placeholder: 'https://www.youtube.com/watch?v=…' });
    ui.transcript = el('textarea', { rows: 6 });
    ui.wish = el('textarea', { rows: 6, placeholder: '# Titel\nEin Satz zur Einleitung\n- Umsatz: 120\n- Besuche: 340\n\nMit KI auch frei formuliert.' });
    ui.style = el('select');
    ui.model = el('select');
    ui.tpl = el('select');
    [['', 'automatisch nach Wunsch'], ['dashboard', 'Dashboard'], ['landing', 'Landingpage'], ['slides', 'Präsentation'], ['kanban', 'Kanban-Tafel'],
      ['overlay', 'Stream-Overlay'], ['tiles', 'QR-Startseite'], ['form', 'Formular-Assistent'], ['manual', 'Handbuch']]
      .forEach(function (o) { ui.tpl.appendChild(el('option', { value: o[0], text: o[1] })); });
    ui.fx = el('select');
    [['', 'keiner']].concat(window.GlFx.names.map(function (n) { return [n, n]; }))
      .forEach(function (o) { ui.fx.appendChild(el('option', { value: o[0], text: o[1] })); });
    ui.style.onchange = ui.fx.onchange = function () { preview(); if (html) show(); };
    ui.swatch = el('div', { class: 'bs-sw' });
    ui.desc = el('p', { class: 'bs-desc' });
    ui.canvas = el('canvas', { class: 'bs-fx', 'aria-label': 'Vorschau Hintergrund-Effekt' });
    ui.prompt = el('textarea', { rows: 12 });
    ui.msg = el('p', { class: 'bs-msg', role: 'status' });
    ui.frame = el('iframe', { sandbox: 'allow-scripts allow-forms', title: 'Gebaute Seite', hidden: '' });
    ui.save = button('bs-save', 'HTML speichern', download);
    ui.save.hidden = true;
    ui.change = el('textarea', { rows: 2, placeholder: 'z. B. Knöpfe größer, Tabelle nach oben' });
    ui.undo = el('button', { type: 'button', id: 'bs-undo', text: 'Vorige Fassung' });
    ui.undo.onclick = function () { var h = html; html = before; before = h; show(); };
    ui.more = el('div', { hidden: '' }, [labelled('bs-change', 'Was soll anders werden?', ui.change),
      button('bs-improve', 'Ändern', improve), ui.undo]);
    root.appendChild(el('div', { class: 'bs' }, [
      el('section', { class: 'bs-p' }, [
        el('h2', { text: '1 · Video (freiwillig)' }), labelled('bs-url', 'YouTube-Link', ui.url), button('bs-load', 'Video lesen', loadVideo),
        labelled('bs-transcript', 'Abschrift (automatisch oder selbst eingefügt)', ui.transcript),
        el('h2', { text: '2 · Inhalt' }), labelled('bs-wish', 'Dein Inhalt oder Auftrag', ui.wish), labelled('bs-tpl', 'Vorlage (ohne KI)', ui.tpl),
        el('h2', { text: '3 · Soll aussehen wie' }), labelled('bs-style', 'Stil', ui.style), ui.swatch, ui.desc,
        labelled('bs-fx', 'Hintergrund-Effekt (GLSL)', ui.fx), ui.canvas,
        button('bs-now', 'Sofort bauen (ohne KI)', instant)
      ]),
      el('section', { class: 'bs-p' }, [
        el('h2', { text: 'Ergebnis' }), ui.msg, ui.frame, ui.save,
        el('details', { id: 'bs-ai' }, [
          el('summary', { text: 'Mit KI bauen (freiwillig)' }),
          labelled('bs-model', 'Modell', ui.model), button('bs-find', 'Modelle suchen', findModels),
          button('bs-make', 'Bauanleitung erstellen', makePrompt), labelled('bs-prompt', 'Zum Prüfen und Ändern', ui.prompt),
          button('bs-build', 'Mit KI bauen', function () { return build(''); }), ui.more
        ])
      ])
    ]));
    findModels();
    api('/api/build/styles').then(function (j) {
      if (!j.ok) return fail(j);
      styles = j.styles;
      styles.forEach(function (s) { ui.style.appendChild(el('option', { value: s.id, text: s.name })); });
      if (want) ui.style.value = want;
      preview();
      if (j.hint) say(j.hint);
    });
  }

  window.BuildKit = { el: el, api: api };
  window.BuildStudio = {
    use: function (o) {     // aus Vorlagen und Design-Systemen; Stile laden evtl. noch
      if (o.template) { ui.tpl.value = o.template; ui.wish.value = ''; }
      if (o.style) { want = ui.style.value = o.style; if (styles.length) preview(); }
      say('Übernommen. Jetzt „Sofort bauen“.');
    },
    show: function () {
      var target = document.getElementById('view-build');
      if (!root) { root = target; init(); }
    }
  };
})();
