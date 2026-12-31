import json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from plugins import buildapi

tmp = tempfile.mkdtemp()
fake = os.path.join(tmp, "yt-dlp")
with open(fake, "w") as fh:
    fh.write("""#!/usr/bin/env python3
import sys, json, os
a = sys.argv
if '--load-info-json' in a:
    if os.environ.get('FAKE_429'): sys.exit(1)
    assert a[a.index('--sub-langs') + 1] == 'en-orig' and '--write-auto-subs' in a
    open(a[a.index('-o') + 1].replace('%(ext)s', 'en-orig.vtt'), 'w').write(
        'WEBVTT\\n\\n00:00:01.000 --> 00:00:02.000\\n<c>Hallo</c> Welt\\n\\n'
        '00:00:02.000 --> 00:00:03.000\\nHallo Welt\\nzweite Zeile >>> Ende\\n')
elif os.environ.get('FAKE_NULL'):
    print('null'); print('ERROR: gesperrt', file=sys.stderr); sys.exit(1)
else:
    print(json.dumps({'title': 'Demo', 'duration': 3, 'language': 'en-US', 'chapters': [{'title': 'Start'}],
                      'automatic_captions': {'de': [], 'en': [], 'de-orig': [], 'en-orig': []}}))
""")
os.chmod(fake, 0o755)
os.environ["DKZ_YTDLP"] = fake
r = buildapi.video({"payload": {"url": "https://youtu.be/abcdefghijk?t=5"}})
assert r["ok"] and r["transcript"] == "Hallo Welt zweite Zeile >>> Ende", r
assert r["url"] == "https://www.youtube.com/watch?v=abcdefghijk", r
for var in ("FAKE_429", "FAKE_NULL"):
    os.environ[var] = "1"
    x = buildapi.video({"payload": {"url": "https://youtu.be/abcdefghijk"}})
    if var == "FAKE_429":
        assert x["ok"] and x["title"] == "Demo" and not x["transcript"] and x["note"], x
    else:
        assert x[0] == 502 and "gesperrt" in x[1]["error"], x
    del os.environ[var]
assert buildapi._pick_subs({"subtitles": {"live_chat": [], "fr": [], "de-DE": []}}) == ("--write-subs", "de-DE")
text = buildapi.build_prompt(r, None)
assert "Kapitel: Start" in text and "> > > Ende" in text, text

os.environ["DKZ_YTDLP"] = "gibt-es-nicht-xyz"
assert buildapi.video({"payload": {"url": "https://youtu.be/abcdefghijk"}})[1]["needs"] == "yt-dlp"

designs = os.path.join(tmp, "designs", "probe")
os.makedirs(designs)
with open(os.path.join(designs, "DESIGN.md"), "w") as fh:
    fh.write('---\nname: Probe\ndescription: Warm und ruhig.\ncolors:\n  primary: "#112233"\n  on-primary: "#fff"\n'
             'typography:\n  body:\n    fontFamily: Inter, sans-serif\n---\n# Text\n')
os.environ["DKZ_DESIGNS"] = os.path.join(tmp, "designs")
s = [x for x in buildapi.styles({})["styles"] if x["id"] == "md:probe"][0]
assert s["colors"] == {"primary": "#112233", "on-primary": "#fff"} and s["font"] == "Inter, sans-serif", s


prose = os.path.join(tmp, "designs", "prosa")
os.makedirs(prose)
with open(os.path.join(prose, "DESIGN.md"), "w") as fh:
    fh.write("# X\n\n## 1. Visual Theme & Atmosphere\n\nKlar und hell.\n\n## 2. Color\n- **Violett** (`#7132f5`): CTA\n")
s = [x for x in buildapi.styles({})["styles"] if x["id"] == "md:prosa"][0]
assert s["colors"] == {"Violett": "#7132f5"} and s["description"] == "Klar und hell.", s


class Model(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"data":[{"id":"klein"},{"id":"gross"}]}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        Model.seen = json.dumps(json.loads(self.rfile.read(int(self.headers["Content-Length"]))), ensure_ascii=False)
        body = json.dumps({"choices": [{"message": {"content": "Hier:\n```html\n<!DOCTYPE html><div>ok</div>\n```"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["BUILD_BASE_URL"] = f"http://127.0.0.1:{srv.server_port}/v1"
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["BUILD_AUTODETECT"] = "0"
ids = [m["id"] for m in buildapi.models({})["models"]]
assert [i.split("|")[1] for i in ids] == ["klein", "gross"], ids
assert buildapi.run({"payload": {"prompt": "x", "model": ids[1]}})["model"] == "gross"
assert buildapi.run({"payload": {"prompt": "x", "model": "http://boese.example/v1|m"}})[0] == 503
out = buildapi.run({"payload": {"prompt": "bau"}})
assert out["ok"] and out["html"] == "<!DOCTYPE html><div>ok</div>", out
out = buildapi.run({"payload": {"prompt": "bau", "html": "<p>alt</p>", "change": "Knopf rot"}})
assert out["ok"] and "# Änderung\\nKnopf rot" in Model.seen and "<p>alt</p>" in Model.seen, Model.seen
assert buildapi.run({"payload": {"prompt": "x" * 200001}})[0] == 413
assert buildapi.extract_html("Das kann ich nicht.") == ""
assert buildapi.extract_html("<think>```html\n<p>a</think>```html\n<div>halb") == "<div>halb"
srv.shutdown()
print("build-fakes ok")
