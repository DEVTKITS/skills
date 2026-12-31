/* Vorlagen: bauen ohne KI (pagekit.py). window.Templates = {show} */
(function () {
  'use strict';
  var el = window.BuildKit.el, root;
  var LIST = [
    ['dashboard', 'Dashboard', 'Kennzahlen-Kacheln, Balkenvergleich und sortierbare Tabelle.'],
    ['landing', 'Landingpage', 'Großer Kopfbereich, Nutzen-Blöcke und Details zum Aufklappen.'],
    ['slides', 'Präsentation', 'Folien mit Pfeiltasten, Fortschritt und Übersicht.'],
    ['kanban', 'Kanban-Tafel', 'Drei Spalten. Karten anlegen, verschieben (Maus und Tastatur) und löschen.'],
    ['overlay', 'Stream-Overlay', '16:9 mit Bauchbinde, Uhr und Platz für die Kamera.'],
    ['tiles', 'QR-Startseite', 'Große Kacheln für Fernseher, Handy und Tablet, per Pfeiltasten bedienbar.'],
    ['form', 'Formular-Assistent', 'Schritt für Schritt mit Prüfung und Zusammenfassung.'],
    ['manual', 'Handbuch', 'Navigation, Suche und druckfreundliche Ansicht.']
  ];
  window.Templates = {
    show: function () {
      if (root) return;
      root = document.getElementById('view-templates');
      root.appendChild(el('section', { class: 'bs-p bk' }, [
        el('h2', { text: 'Vorlagen' }),
        el('div', { class: 'bk-grid' }, LIST.map(function (t) {
          var b = el('button', { type: 'button', text: 'Verwenden', 'aria-label': t[1] + ' verwenden' });
          b.onclick = function () { window.app.showView('build'); window.BuildStudio.use({ template: t[0] }); };
          return el('article', { class: 'bk-card' }, [el('h3', { text: t[1] }), el('p', { text: t[2] }), b]);
        }))
      ]));
    }
  };
})();
