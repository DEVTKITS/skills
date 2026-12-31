import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pagekit
from plugins import buildapi

evil = '# <script>x</script>\n- <img src=x onerror=1>: </script><b>"\'\n- A: 1'
for kind in pagekit.TEMPLATES:
    for wish in ("", evil):
        r = pagekit.build(kind, wish)
        assert r["template"] == kind and r["example"] == (not wish)
        assert "<img" not in r["html"] and r["html"].count("</script>") == 1, kind
        assert r == pagekit.build(kind, wish)
for s in buildapi._styles():
    p = pagekit.palette(s["colors"])
    for a, b in (("text", "bg"), ("text", "card"), ("muted", "card"), ("muted", "bg"), ("link", "card"), ("on", "accent")):
        assert pagekit.contrast(p[a], p[b]) >= 4.5, (s["id"], a, b, p)
assert pagekit.guess("Ich will eine Präsentation") == "slides" and pagekit.guess("") == "landing"
assert pagekit._num("1.234 €") == 1234 and pagekit._num("3,5 %") == 3.5 and pagekit._num("x") is None
c = pagekit.parse("slides", "", "Video", ["Start", "Ende"])
assert c["title"] == "Video" and [n for n, _ in c["items"]] == ["Start", "Ende"] and not c["example"]
print("pagekit ok")
