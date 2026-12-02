# -*- coding: utf-8 -*-
"""把缺口条单独画出来看（按花括号切函数，避免切坏）。"""
import re
import socket
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, r"D:\Projects\wink\tools")
from _browser import kill_by_profile, profile_dir, work_dir

TPL = Path(r"D:\Projects\wink\src\recv.tpl.html").read_text(encoding="utf-8")


def grab(name):
    i = TPL.index("function " + name + "(")
    j = TPL.index("{", i)
    depth = 0
    k = j
    while k < len(TPL):
        ch = TPL[k]
        if ch == '"' or ch == "'":
            q = ch
            k += 1
            while k < len(TPL) and TPL[k] != q:
                k += 2 if TPL[k] == "\\" else 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return TPL[i:k + 1]
        k += 1
    raise SystemExit("unbalanced " + name)


NEW = grab("paintBar")
COLOF = grab("colOf")
BARINIT = grab("barInit")

OLD = """
  function paintBarOld() {
    var cv = document.getElementById('gapbarOld');
    var w = cv.clientWidth || 600, h = cv.clientHeight || 22;
    var dpr = window.devicePixelRatio || 1;
    var pw = Math.round(w * dpr), ph = Math.round(h * dpr);
    if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
    var g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    var ty = Math.round(h * 0.30), th = Math.round(h * 0.32), c, cw = w / BARCOLS;
    g.fillStyle = '#e5e8ee';
    g.fillRect(0, ty, w, th);
    if (!st.total || !st.colGot) { return; }
    var reached = 0;
    for (c = 0; c < BARCOLS; c++) { if (st.colGot[c]) { reached = c; } }
    for (c = 0; c <= reached; c++) {
      var want = st.colWant[c], got = st.colGot[c];
      if (!want || !got) { continue; }
      g.fillStyle = got >= want ? '#2563eb' : '#93b4f5';
      g.fillRect(Math.floor(c * cw), ty, Math.ceil(cw) + 0.5, th);
    }
    for (c = 0; c <= reached; c++) {
      if (st.colWant[c] && !st.colGot[c]) {
        g.fillStyle = '#f59e0b';
        g.fillRect(Math.floor(c * cw), ty + th + 1, Math.ceil(cw) + 0.5, 2);
      }
    }
  }
"""

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
%s
body { background:#f6f7f9; padding:16px; margin:0; font: 600 13px/1.6 system-ui; color:#334155; }
.wrap { width: 760px; }
#gapbar { display:block; flex:none; height: 22px; width: 100%%; }
#gapbarOld { display:block; flex:none; height:22px; width:100%%; }
h3 { margin: 20px 0 6px; font-size: 13px; }
</style></head><body><div class="wrap">
<h3>新：整段收齐，只差第 1200 帧（单帧）与 1800–1860（一段）</h3>
<canvas id="gapbar" height="22"></canvas>
<h3>旧：同样的数据，单帧缺口被两侧蓝色盖住看不见</h3>
<canvas id="gapbarOld" height="22"></canvas>
</div>
<script>
var BARCOLS = __BARCOLS__, MODE = 3;
var st = { total: 2344, colGot: null, colWant: null, curIdx: 40, lastIdx: undefined };
function $(id) { return document.getElementById(id); }
%s
%s
%s
%s
barInit();
for (var i = 0; i < st.total; i++) {
  if (i === 1200) { continue; }
  if (i >= 1800 && i < 1860) { continue; }
  var c = colOf(i);
  if (c >= 0 && c < BARCOLS) { st.colGot[c]++; }
}
paintBarOld(); paintBar();
</script></body></html>
"""

work = work_dir("wink-bar-")
bars = re.search(r"var BARCOLS = (\d+);", TPL).group(1)
page = (PAGE % (TPL[TPL.index("<style>") + 7:TPL.index("</style>")],
                COLOF, BARINIT, OLD, NEW)).replace("__BARCOLS__", bars)
(work / "bar.html").write_text(page, encoding="utf-8")
print("BARCOLS =", bars)


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(work), **k)

    def log_message(self, *a):
        pass


with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
srv = ThreadingHTTPServer(("127.0.0.1", port), H)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()

out = Path(r"D:\Temp\wink-bar.png")
prof = profile_dir("bar-shot")
subprocess.run([r"C:\Program Files\Google\Chrome\Application\chrome.exe", "--headless=new",
                "--disable-gpu", "--no-sandbox", "--no-first-run", "--hide-scrollbars",
                "--window-size=820,260", "--force-device-scale-factor=2",
                "--virtual-time-budget=1500", f"--user-data-dir={prof}",
                f"--screenshot={out}", f"http://127.0.0.1:{port}/bar.html"],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
kill_by_profile(prof)
srv.shutdown()
print("shot:", out, out.stat().st_size if out.exists() else "MISSING")