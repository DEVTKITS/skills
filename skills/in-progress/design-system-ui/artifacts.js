/* Vorlagen: fertige Aufträge für „Video nachbauen". window.Templates = {show} */
(function () {
  'use strict';
  var el = window.BuildKit.el, root;
  var LIST = [
    ['Dashboard', 'Ein Dashboard mit Kennzahlen-Kacheln, einem Liniendiagramm und einer sortierbaren Tabelle. Beispieldaten deutlich als Beispiel kennzeichnen.'],
    ['Landingpage', 'Eine Landingpage mit Kopfbereich, drei Nutzen-Blöcken, häufigen Fragen zum Aufklappen und einem klaren Haupt-Knopf.'],
    ['Präsentation', 'Eine Präsentation mit sechs Folien, Pfeiltasten-Steuerung, Fortschrittsanzeige und einer Übersicht aller Folien.'],
    ['Kanban-Tafel', 'Eine Aufgaben-Tafel mit drei Spalten. Karten anlegen, verschieben (Maus und Tastatur) und löschen.'],
    ['Stream-Overlay', 'Ein Livestream-Overlay in 16:9 mit Bauchbinde, Uhr, Platz für die Kamera und einer Einblendung für neue Follower.'],
    ['QR-Startseite', 'Eine Startseite für Fernseher, Handy und Tablet mit großen Kacheln, gut lesbar aus drei Metern, und einem Platzhalter für den QR-Code.'],
    ['Formular-Assistent', 'Ein mehrstufiges Formular mit Prüfung je Schritt, verständlichen Fehlermeldungen und einer Zusammenfassung am Ende.'],
    ['Handbuch', 'Eine Handbuchseite mit Seitennavigation, Suche, Hinweis-Kästen und einer druckfreundlichen Ansicht.']
  ];
  window.Templates = {
    show: function () {
      if (root) return;
      root = document.getElementById('view-templates');
      root.appendChild(el('section', { class: 'bs-p bk' }, [
        el('h2', { text: 'Vorlagen' }),
        el('div', { class: 'bk-grid' }, LIST.map(function (t) {
          var b = el('button', { type: 'button', text: 'Verwenden', 'aria-label': t[0] + ' verwenden' });
          b.onclick = function () { window.app.showView('build'); window.BuildStudio.use({ wish: t[1] }); };
          return el('article', { class: 'bk-card' }, [el('h3', { text: t[0] }), el('p', { text: t[1] }), b]);
        }))
      ]));
    }
  };
})();
