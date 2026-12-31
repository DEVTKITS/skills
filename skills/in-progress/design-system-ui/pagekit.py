"""pagekit — baut Seiten OHNE KI: Vorlage + Inhalt + Stil -> eine Datei.

Inhalt ist einfacher Text: „# Titel“, „- Name: Text“, alles andere ist die Einleitung.
Fehlt Inhalt, stehen gekennzeichnete Beispiele darin.
"""
from __future__ import annotations

import json
import re
from html import escape

TEMPLATES = {
    "dashboard": ("Dashboard", "dashboard kennzahl statistik diagramm tabelle",
                  ["Umsatz: 120", "Besuche: 340", "Anmeldungen: 85", "Offen: 40"]),
    "landing": ("Landingpage", "landing landingpage webseite homepage produkt",
                ["Schnell: In wenigen Minuten startklar.", "Einfach: Ohne Vorwissen bedienbar.",
                 "Offen: Läuft auf deinem Rechner."]),
    "slides": ("Präsentation", "präsentation folie folien vortrag slides",
               ["Ausgangslage: Worum geht es?", "Idee: Was schlagen wir vor?", "Nächste Schritte: Was passiert jetzt?"]),
    "kanban": ("Kanban-Tafel", "kanban aufgaben tafel board todo",
               ["Idee sammeln", "Entwurf bauen", "Testen"]),
    "overlay": ("Stream-Overlay", "stream overlay livestream obs bauchbinde",
                ["Heute: Wir bauen live", "Fragen: Gern im Chat"]),
    "tiles": ("QR-Startseite", "kachel fernseher startseite qr tv tablet",
              ["Musik: Wiedergabe steuern", "Bilder: Galerie öffnen", "Wetter: Vorhersage ansehen", "Hilfe: Anleitung lesen"]),
    "form": ("Formular-Assistent", "formular umfrage anmeldung assistent",
             ["Name: Wie heißt du?", "Thema: Worum geht es?", "Nachricht: Was möchtest du sagen?"]),
    "manual": ("Handbuch", "handbuch anleitung doku hilfe tutorial guide",
               ["Einleitung: Was dieses Handbuch erklärt.", "Start: Die ersten Schritte.", "Fragen: Häufige Fragen und Antworten."]),
}


# ── Farben ───────────────────────────────────────────────────────────────
def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) >= 6 else (0, 0, 0)


def _lum(h: str) -> float:
    c = [v / 255 / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4 for v in _rgb(h)]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)))
    return (y + .05) / (x + .05)


def _mix(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(_rgb(a), _rgb(b)))


def _best(on: str) -> str:
    return max("#000000", "#ffffff", key=lambda c: contrast(c, on))


def palette(colors: dict) -> dict:
    """Stil-Farben -> feste Rollen, mindestens 4.5:1."""
    low = {k.lower(): v for k, v in (colors or {}).items()}
    pick = lambda *names: next((low[n] for n in names if n in low), None)  # noqa: E731
    bg = pick("bg", "canvas", "background", "surface") or "#0e0e10"
    text = pick("text", "ink", "on-dark", "body") or _best(bg)
    if contrast(text, bg) < 7:
        text = _best(bg)
    accent = pick("accent", "primary") or next(iter(low.values()), "#fa1e4e")
    if contrast(accent, bg) < 1.5:      # Akzent = Hintergrund: Textfarbe übernimmt
        accent = text
    card = _mix(bg, text, .06)
    muted = _mix(bg, text, .7)
    link = accent if contrast(accent, card) >= 4.5 else text
    return {"bg": bg, "text": text, "accent": accent, "on": _best(accent), "card": card, "line": _mix(bg, text, .2),
            "muted": muted if contrast(muted, card) >= 4.5 else text, "link": link}


# ── Inhalt ───────────────────────────────────────────────────────────────
def guess(text: str) -> str:
    words = set(re.findall(r"\w+", (text or "").lower()))
    score = {k: len(words & set(v[1].split())) for k, v in TEMPLATES.items()}
    best = max(score, key=score.get)
    return best if score[best] else "landing"


def parse(kind: str, wish: str, title: str = "", chapters=None) -> dict:
    head, intro, items = "", [], []
    for line in (wish or "").splitlines():
        line = line.strip()
        if line.startswith("#"):
            head = head or line.lstrip("# ")
        elif re.match(r"[-*•]\s+", line):
            items.append(line[1:].strip())
        elif line:
            intro.append(line)
    items = items or [str(c) for c in (chapters or []) if str(c).strip()]
    example = not items
    pairs = [tuple(p.strip() for p in (i.split(":", 1) + [""])[:2]) for i in (items or TEMPLATES[kind][2])[:40]]
    return {"title": (head or title or TEMPLATES[kind][0])[:160], "intro": " ".join(intro)[:600],
            "items": pairs, "example": example}


# ── Vorlagen: (css, html, js) ────────────────────────────────────────────
def _num(text: str):
    m = re.search(r"-?\d+(?:[.,]\d+)?", text.replace(".", "") if re.search(r"\d\.\d{3}", text) else text)
    return float(m.group().replace(",", ".")) if m else None


def _dashboard(c):
    rows = [(n, t, _num(t)) for n, t in c["items"]]
    vals = [v for *_, v in rows if v is not None]
    top = max([abs(v) for v in vals] or [1]) or 1
    tiles = "".join(f'<article class="card"><p class="m">{escape(n)}</p><p class="big">{escape(t) or "— ausstehend —"}</p></article>' for n, t, _ in rows)
    bars = "".join(f'<li><span>{escape(n)}</span><i style="width:{abs(v) / top * 100:.1f}%"></i><b>{escape(t)}</b></li>' for n, t, v in rows if v is not None)
    body = "".join(f'<tr><td>{escape(n)}</td><td data-v="{"" if v is None else v}">{escape(t) or "—"}</td></tr>' for n, t, v in rows)
    return (".big{font-size:2rem;font-weight:700;margin:0;overflow-wrap:anywhere}.bars{list-style:none;padding:0}.bars li{display:grid;grid-template-columns:minmax(70px,140px) 1fr auto;gap:12px;align-items:center;margin:10px 0}"
            ".bars i{height:18px;background:var(--accent);border-radius:4px;min-width:2px}table{width:100%;border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid var(--line);text-align:left}th button{background:none;color:var(--text);padding:0;border:0;text-decoration:underline}",
            f'<section class="grid">{tiles}</section><section class="card"><h2>Vergleich</h2><ul class="bars">{bars or "<li>— ausstehend —</li>"}</ul></section>'
            f'<section class="card"><h2>Tabelle</h2><table><thead><tr><th><button>Name</button></th><th><button>Wert</button></th></tr></thead><tbody>{body}</tbody></table></section>',
            "document.querySelectorAll('th button').forEach((b,i)=>{let d=1;b.onclick=()=>{const t=document.querySelector('tbody');"
            "[...t.rows].sort((x,y)=>{const a=x.cells[i],c=y.cells[i];return d*(i?(+a.dataset.v||0)-(+c.dataset.v||0):a.textContent.localeCompare(c.textContent))}).forEach(r=>t.append(r));d=-d}})")


def _landing(c):
    cards = "".join(f'<article class="card"><h2>{escape(n)}</h2><p>{escape(t)}</p></article>' for n, t in c["items"])
    faq = "".join(f'<details class="card"><summary>{escape(n)}</summary><p>{escape(t) or "— ausstehend —"}</p></details>' for n, t in c["items"])
    return ("header{text-align:center;padding:12vh 0 8vh}header h1{font-size:clamp(2.2rem,7vw,4.5rem)}.cta{display:inline-block;background:var(--accent);color:var(--on);padding:14px 28px;border-radius:10px;font-weight:700;text-decoration:none}summary{cursor:pointer;font-weight:600}",
            f'<p style="text-align:center"><a class="cta" href="#mehr">Mehr erfahren</a></p><section class="grid" id="mehr">{cards}</section><h2>Im Detail</h2>{faq}', "")


def _slides(c):
    first = f'<section class="s"><h1>{escape(c["title"])}</h1><p>{escape(c["intro"])}</p></section>'
    rest = "".join(f'<section class="s"><h2>{escape(n)}</h2><p>{escape(t)}</p></section>' for n, t in c["items"])
    return ("main{max-width:none;padding:0}header{display:none}.s{display:none;min-height:88vh;flex-direction:column;justify-content:center;padding:6vw}.s.on{display:flex}.s h1,.s h2{font-size:clamp(2rem,7vw,5rem);margin:0 0 .4em}.s p{font-size:clamp(1.1rem,2.6vw,2rem);color:var(--muted);max-width:40ch}"
            "nav{position:fixed;bottom:0;left:0;right:0;display:flex;gap:10px;align-items:center;padding:12px 6vw}progress{flex:1;accent-color:var(--accent)}body.all .s{display:flex;min-height:0;border:1px solid var(--line);margin:12px}",
            f'{first}{rest}<nav><button id="b" aria-label="Zurück">←</button><progress id="p"></progress><span id="n"></span><button id="o">Übersicht</button><button id="f" aria-label="Weiter">→</button></nav>',
            "const s=[...document.querySelectorAll('.s')],$=i=>document.getElementById(i);let k=0;const go=i=>{k=Math.max(0,Math.min(s.length-1,i));s.forEach((e,j)=>e.classList.toggle('on',j===k));$('p').max=s.length;$('p').value=k+1;$('n').textContent=(k+1)+'/'+s.length};"
            "$('b').onclick=()=>go(k-1);$('f').onclick=()=>go(k+1);$('o').onclick=()=>document.body.classList.toggle('all');addEventListener('keydown',e=>{if(e.key==='ArrowRight')go(k+1);if(e.key==='ArrowLeft')go(k-1)});go(0)")


def _kanban(c):
    data = json.dumps([[n + (": " + t if t else ""), 0] for n, t in c["items"]], ensure_ascii=False).replace("<", "\\u003c")
    return (".col{min-height:200px}.k{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px;margin:8px 0;overflow-wrap:anywhere}.k button{padding:4px 10px;margin:8px 4px 0 0}form{display:flex;gap:8px;margin:0 0 16px}form input{flex:1;min-width:0}",
            '<form><input aria-label="Neue Aufgabe" placeholder="Neue Aufgabe" maxlength="200"><button class="p">Anlegen</button></form><section class="grid" id="g"></section>',
            f"let d={data};const N=['Offen','In Arbeit','Fertig'],K='tafel:'+document.title;try{{d=JSON.parse(localStorage.getItem(K))||d}}catch(e){{}}"
            "const E=(t,x,c)=>{const e=document.createElement(t);if(x)e.textContent=x;if(c)e.className=c;return e},B=(x,l,f)=>{const b=E('button',x);b.setAttribute('aria-label',l);b.onclick=f;return b};"
            "function R(){try{localStorage.setItem(K,JSON.stringify(d))}catch(e){}const g=document.getElementById('g');g.textContent='';N.forEach((n,i)=>{const c=E('div','','card col');c.append(E('h2',n));c.ondragover=e=>e.preventDefault();c.ondrop=e=>{e.preventDefault();const x=d[+e.dataTransfer.getData('text')];if(x){x[1]=i;R()}};"
            "d.forEach((x,j)=>{if(x[1]!==i)return;const k=E('div',x[0],'k');k.draggable=true;k.ondragstart=e=>e.dataTransfer.setData('text',j);const r=E('div');if(i)r.append(B('←','Nach links: '+x[0],()=>{x[1]--;R()}));if(i<2)r.append(B('→','Nach rechts: '+x[0],()=>{x[1]++;R()}));r.append(B('✕','Löschen: '+x[0],()=>{d.splice(j,1);R()}));k.append(r);c.append(k)});g.append(c)})}"
            "document.querySelector('form').onsubmit=e=>{e.preventDefault();const i=e.target.elements[0];if(i.value.trim())d.push([i.value.trim(),0]);i.value='';R()};R()")


def _overlay(c):
    lines = json.dumps([n + (" · " + t if t else "") for n, t in c["items"]], ensure_ascii=False).replace("<", "\\u003c")
    return ("main{max-width:none;padding:0}header{display:none}.f{position:relative;width:100%;aspect-ratio:16/9;overflow:hidden}.cam{position:absolute;right:3%;top:5%;width:24%;aspect-ratio:16/9;border:3px solid var(--accent);border-radius:10px;display:grid;place-items:center;color:var(--muted)}"
            ".t{position:absolute;left:3%;top:5%;font-size:2.4vw;font-weight:700}.l{position:absolute;left:3%;bottom:6%;background:var(--card);border-left:.6vw solid var(--accent);padding:1.4vw 2.4vw;max-width:70%}.l b{font-size:2.6vw;display:block}.l span{font-size:1.6vw;color:var(--muted)}",
            f'<div class="f"><div class="t" id="u"></div><div class="cam">Kamera</div><div class="l"><b>{escape(c["title"])}</b><span id="z" role="status"></span></div></div>',
            f"const l={lines};let i=0;const z=document.getElementById('z'),u=document.getElementById('u');const w=()=>z.textContent=l[i++%l.length]||'';const t=()=>u.textContent=new Date().toLocaleTimeString('de-DE',{{hour:'2-digit',minute:'2-digit'}});w();t();setInterval(w,5000);setInterval(t,1000)")


def _tiles(c):
    cards = "".join(f'<button class="card tile"><b>{escape(n)}</b><span>{escape(t)}</span></button>' for n, t in c["items"])
    return (".grid{grid-template-columns:repeat(auto-fit,minmax(min(280px,100%),1fr))}.tile{min-height:180px;text-align:left;font-size:1.3rem;color:var(--text)}.tile b{display:block;font-size:2rem}.tile span{color:var(--muted)}.tile:focus-visible,.tile:hover{outline:4px solid var(--accent)}.qr{width:180px;aspect-ratio:1;display:grid;place-items:center;text-align:center;border:2px dashed var(--line);margin-top:24px}",
            f'<section class="grid">{cards}</section><p id="s" role="status"></p><div class="qr">QR-Code<br>— ausstehend —</div>',
            "const t=[...document.querySelectorAll('.tile')];t.forEach((b,i)=>b.onclick=()=>document.getElementById('s').textContent='Gewählt: '+b.firstChild.textContent);"
            "addEventListener('keydown',e=>{const d={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[e.key];if(d){e.preventDefault();t[(t.indexOf(document.activeElement)+d+t.length)%t.length].focus()}})")


def _form(c):
    steps = "".join(f'<fieldset class="card"><legend>{i} von {len(c["items"])}</legend><label for="i{i}">{escape(t or n)}</label><input id="i{i}" data-n="{escape(n)}" maxlength="500"><p class="e" id="e{i}" role="alert"></p></fieldset>' for i, (n, t) in enumerate(c["items"], 1))
    return ("fieldset{display:none}fieldset.on{display:block}label{display:block;font-size:1.3rem;margin-bottom:10px}input{width:100%}dt{color:var(--muted)}dd{margin:0 0 12px;font-weight:600;overflow-wrap:anywhere}",
            f'<form novalidate>{steps}<section class="card" id="z" hidden><h2>Zusammenfassung</h2><dl></dl><p>Es wurde nichts versendet.</p></section><p><button type="button" id="b">Zurück</button> <button class="p" id="w">Weiter</button></p></form>',
            "const f=[...document.querySelectorAll('fieldset')],z=document.getElementById('z'),b=document.getElementById('b'),w=document.getElementById('w');let k=0;function R(){f.forEach((e,i)=>e.classList.toggle('on',i===k));z.hidden=k<f.length;w.hidden=k>=f.length;b.disabled=!k;if(k<f.length)f[k].querySelector('input').focus();else{const l=z.querySelector('dl');l.textContent='';f.forEach(e=>{const i=e.querySelector('input'),t=document.createElement('dt'),d=document.createElement('dd');t.textContent=i.dataset.n;d.textContent=i.value;l.append(t,d)})}}"
            "b.onclick=()=>{k--;R()};document.querySelector('form').onsubmit=e=>{e.preventDefault();const i=f[k].querySelector('input'),m=f[k].querySelector('.e');m.textContent=i.value.trim()?'':'Bitte ausfüllen.';if(i.value.trim()){k++;R()}};R()")


def _manual(c):
    nav = "".join(f'<li><a href="#a{i}">{escape(n)}</a></li>' for i, (n, _) in enumerate(c["items"]))
    secs = "".join(f'<section class="card" id="a{i}"><h2>{escape(n)}</h2><p>{escape(t) or "— ausstehend —"}</p></section>' for i, (n, t) in enumerate(c["items"]))
    return (".two{display:grid;gap:24px}@media(min-width:760px){.two{grid-template-columns:220px 1fr}aside{position:sticky;top:20px;align-self:start}}aside ul{list-style:none;padding:0}aside li{margin:8px 0}aside input{width:100%}section.card{margin:0 0 16px}@media print{aside{display:none}body{background:#fff;color:#000}}",
            f'<div class="two"><aside><input type="search" aria-label="Suchen" placeholder="Suchen"><ul>{nav}</ul></aside><div>{secs}<p id="l" role="status"></p></div></div>',
            "document.querySelector('aside input').oninput=e=>{const q=e.target.value.toLowerCase();let n=0;document.querySelectorAll('section.card').forEach((s,i)=>{const h=s.textContent.toLowerCase().includes(q);s.hidden=!h;document.querySelectorAll('aside li')[i].hidden=!h;n+=h});document.getElementById('l').textContent=n?'':'Nichts gefunden.'};"
            "document.querySelectorAll('aside a').forEach(a=>a.onclick=e=>{e.preventDefault();document.getElementById(a.getAttribute('href').slice(1)).scrollIntoView({behavior:'smooth'})})")


_BUILD = {"dashboard": _dashboard, "landing": _landing, "slides": _slides, "kanban": _kanban,
          "overlay": _overlay, "tiles": _tiles, "form": _form, "manual": _manual}


def build(kind: str, wish: str = "", colors: dict | None = None, title: str = "", chapters=None) -> dict:
    if kind not in _BUILD:
        kind = guess(wish + " " + title)
    c = parse(kind, wish, title, chapters)
    p = palette(colors or {})
    css, body, js = _BUILD[kind](c)
    root = ";".join(f"--{k}:{v}" for k, v in p.items())
    note = '<p class="x">Beispielinhalt. Eigene Inhalte als „- Name: Text“ eintragen.</p>' if c["example"] else ""
    intro = f"<p>{escape(c['intro'])}</p>" if c["intro"] else ""
    html = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(c['title'])}</title><style>
:root{{{root}}}*{{box-sizing:border-box}}[hidden]{{display:none!important}}body{{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 system-ui,sans-serif}}
main{{max-width:1080px;margin:auto;padding:24px}}h1{{line-height:1.1;overflow-wrap:anywhere}}h2{{margin-top:0;overflow-wrap:anywhere}}a{{color:var(--link)}}.m,header p{{color:var(--muted)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(200px,100%),1fr));gap:16px}}.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;margin:0 0 16px}}
button,input{{font:inherit;padding:10px 16px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--text)}}button{{cursor:pointer}}button:disabled{{opacity:.5}}.p{{background:var(--accent);color:var(--on)}}
:focus-visible{{outline:3px solid var(--link);outline-offset:2px}}.x{{color:var(--muted);font-size:.85rem;padding:0 24px}}
{css}</style></head><body><main><header><h1>{escape(c['title'])}</h1>{intro}</header>{body}</main>{note}<script>{js}</script></body></html>"""
    return {"html": html, "template": kind, "name": TEMPLATES[kind][0], "example": c["example"]}
