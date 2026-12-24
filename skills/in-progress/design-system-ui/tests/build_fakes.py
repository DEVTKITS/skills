import json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from plugins import buildapi

tmp = tempfile.mkdtemp()
fake = os.path.join(tmp, "yt-dlp")
with open(fake, "w") as fh:
    fh.write("#!/usr/bin/env python3\nimport sys,json\no=sys.argv[sys.argv.index('-o')+1]\n"
             "open(o.replace('%(ext)s','de.vtt'),'w').write('WEBVTT\\n\\n00:00:01.000 --> 00:00:02.000\\n<c>Hallo</c> Welt\\n\\n"
             "00:00:02.000 --> 00:00:03.000\\nHallo Welt\\nzweite Zeile >>> Ende\\n')\n"
             "print(json.dumps({'title':'Demo','duration':3,'chapters':[{'title':'Start'}],'url':sys.argv[-1]}))\n")
os.chmod(fake, 0o755)
os.environ["DKZ_YTDLP"] = fake
r = buildapi.video({"payload": {"url": "https://youtu.be/abcdefghijk?t=5"}})
assert r["ok"] and r["transcript"] == "Hallo Welt zweite Zeile >>> Ende", r
assert r["url"] == "https://www.youtube.com/watch?v=abcdefghijk", r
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
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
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
out = buildapi.run({"payload": {"prompt": "bau"}})
assert out["ok"] and out["html"] == "<!DOCTYPE html><div>ok</div>", out
assert buildapi.extract_html("Das kann ich nicht.") == ""
srv.shutdown()
print("build-fakes ok")
