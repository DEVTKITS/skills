/* Design-Systeme: Stile ansehen, suchen, übernehmen. window.DesignSystems = {show} */
(function () {
  'use strict';
  var el = window.BuildKit.el, root, grid, info, styles = [];

  function card(s) {
    var sw = el('div', { class: 'bs-sw' });
    Object.keys(s.colors).forEach(function (k) {
      var i = el('span', { title: k + ' ' + s.colors[k] });
      i.style.background = s.colors[k];
      sw.appendChild(i);
    });
    var b = el('button', { type: 'button', text: 'Damit bauen', 'aria-label': 'Mit ' + s.name + ' bauen' });
    b.onclick = function () { window.app.showView('build'); window.BuildStudio.use({ style: s.id }); };
    return el('article', { class: 'bk-card' }, [el('h3', { text: s.name }), sw, el('p', { text: s.description }), b]);
  }
  function draw(q) {
    var hits = styles.filter(function (s) { return (s.name + ' ' + s.description).toLowerCase().indexOf(q) >= 0; });
    grid.textContent = '';
    hits.forEach(function (s) { grid.appendChild(card(s)); });
    info.textContent = hits.length + ' von ' + styles.length + ' Stilen';
  }
  window.DesignSystems = {
    show: function () {
      if (root) return;
      root = document.getElementById('view-systems');
      var q = el('input', { type: 'search', id: 'sy-q', placeholder: 'z. B. dark, warm, terminal' });
      q.oninput = function () { draw(q.value.trim().toLowerCase()); };
      grid = el('div', { class: 'bk-grid' });
      info = el('p', { class: 'bs-msg', role: 'status' });
      root.appendChild(el('section', { class: 'bs-p bk' }, [
        el('h2', { text: 'Design-Systeme' }), el('label', { for: 'sy-q', text: 'Stil suchen' }), q, info, grid
      ]));
      window.BuildKit.api('/api/build/styles').then(function (j) {
        if (!j.ok) { info.textContent = j.error; return; }
        styles = j.styles;
        draw('');
        if (j.hint) info.textContent += ' · ' + j.hint;
      });
    }
  };
})();
