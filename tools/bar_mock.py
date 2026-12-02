# -*- coding: utf-8 -*-
"""缺口条肉眼验收：用真的模板 CSS + 真的 paintBar 画三种情况。

1. 2344 帧（自适应 240 列），整段收齐、只差第 1200 帧一帧 + 1800–1860 一段
2. 33 帧，硬塞 240 列（改之前的形状：摊成断续的点）
3. 33 帧，自适应列数（改之后：一列一帧，连续的一条）

输出 D:\\Temp\\wink-bar.png。
"""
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
        if ch in "\"'":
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


PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
%s
body { background:#f6f7f9; padding:16px; margin:0; font: 600 13px/1.6 system-ui; color:#334155; }
.wrap { width: 760px; }
canvas.bar { display:block; width:100%%; height:22px; margin:0 0 4px; }
h3 { margin: 18px 0 6px; font-size: 13px; }
</style></head><body><div class="wrap">
<h3>2344 帧：整段收齐，只差第 1200 帧一帧 + 1800–1860 一段</h3>
<canvas class="bar" id="g1"></canvas>
<h3>33 帧，硬塞 240 列（改之前：摊成断续的点）</h3>
<canvas class="bar" id="g2"></canvas>
<h3>33 帧，列数自适应（改之后：一列一帧，连续；第 7 帧那一块就是缺口）</h3>
<canvas class="bar" id="g3"></canvas>
</div>
<script>
var BARCOLS = __BARCOLS__, MODE = 3, TARGET = null;
var st = { total: 0, colGot: null, colWant: null, cols: 0, curIdx: undefined, lastIdx: undefined };
function $(id) { return TARGET || document.getElementById(id); }
%s
%s
%s
function draw(id, total, skip, forceCols, curIdx) {
  TARGET = document.getElementById(id);
  st.total = total; st.curIdx = curIdx;
  barInit();
  if (forceCols) {
    st.cols = forceCols;
    st.colGot = new Uint32Array(forceCols);
    st.colWant = new Uint32Array(forceCols);
    for (var k = 0; k < total; k++) { st.colWant[colOf(k)]++; }
  }
  for (var i = 0; i < total; i++) {
    if (skip(i)) { continue; }
    var c = colOf(i);
    if (c >= 0 && c < st.cols) { st.colGot[c]++; }
  }
  paintBar();
  TARGET = null;
}
draw('g1', 2344, function (i) { return i === 1200 || (i >= 1800 && i < 1860); }, 0, 40);
draw('g2', 33, function (i) { return i === 7; }, 240, 12);
draw('g3', 33, function (i) { return i === 7; }, 0, 12);
</script></body></html>
"""

work = work_dir("wink-bar-")
bars = re.search(r"var BARCOLS = (\d+);", TPL).group(1)
page = (PAGE % (TPL[TPL.index("<style>") + 7:TPL.index("</style>")],
                grab("colOf"), grab("barInit"), grab("paintBar"))).replace("__BARCOLS__", bars)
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
                "--window-size=820,380", "--force-device-scale-factor=2",
                "--virtual-time-budget=1500", f"--user-data-dir={prof}",
                f"--screenshot={out}", f"http://127.0.0.1:{port}/bar.html"],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
kill_by_profile(prof)
srv.shutdown()
print("shot:", out, out.stat().st_size if out.exists() else "MISSING")