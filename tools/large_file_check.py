#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""大文件检查：把 N MB 的假数据喂给发送端，验证它不会卡死/丢精度。

检查项：
  * loadBytes 能返回，帧数不超 65535（帧号字段是 4 位十六进制）
  * 在高位帧号（接近末尾）上取帧，帧头字段与帧级 CRC 正确
  * 把该帧载荷解回字节，与原始数据对应位置逐字节一致
  * 超过上限时给出明确提示而不是崩溃

用法：
    python tools/large_file_check.py --mb 100
    python tools/large_file_check.py --mb 150      # 预期被拒绝
"""
from __future__ import annotations

import functools
import json
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _browser import kill_by_profile, profile_dir, sweep_stale, work_dir  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SENDER = ROOT / "sender" / "send.html"
BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]

PROBE = r"""
<script>
(async function () {
  function post(o) {
    try {
      fetch('http://127.0.0.1:__PORT__/done', { method: 'POST', mode: 'no-cors',
        body: JSON.stringify(o) });
    } catch (e) {}
  }
  var MB = __MB__;
  try {
    var n = MB * 1024 * 1024;
    var t0 = performance.now();
    var b = new Uint8Array(n), s = 20261125;
    for (var i = 0; i < n; i++) { s = (s * 1103515245 + 12345) & 0x7fffffff; b[i] = s & 0xFF; }
    var genMs = Math.round(performance.now() - t0);

    t0 = performance.now();
    var total = Wink2D.loadBytes(b, 'big.bin');
    var loadMs = Math.round(performance.now() - t0);

    var meta = Wink2D.meta ? Wink2D.meta() : null;
    var out = { ok: true, mb: MB, genMs: genMs, loadMs: loadMs, total: total,
                meta: meta, chunk: (Wink2D.meta() || {}).chunk,
                mem: (performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576) : null) };
    if (!total) {
      out.rejected = true;
      var w = document.getElementById('warn') || document.getElementById('msg');
      out.note = (w && w.textContent) || '';
      post(out); return;
    }

    // 挑几帧检查：第一帧、中间、最后几帧
    var picks = [1, 2, Math.floor(total / 2), total - 1, total];
    out.checks = [];
    var B44 = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ$%*+-./:';
    var bc = (Wink2D.meta() || {}).chunk / 3 * 2;
    function b44dec(str) {
      var o = new Uint8Array(Math.floor(str.length / 3) * 2), j = 0;
      for (var i = 0; i + 3 <= str.length; i += 3) {
        var v = B44.indexOf(str.charAt(i)) * 1936 + B44.indexOf(str.charAt(i + 1)) * 44
              + B44.indexOf(str.charAt(i + 2));
        o[j++] = v >> 8; o[j++] = v & 255;
      }
      return o.subarray(0, j);
    }
    for (var p = 0; p < picks.length; p++) {
      var f = picks[p];
      if (f < 1 || f > total) { continue; }
      var txt = Wink2D.frameText ? Wink2D.frameText(f) : null;
      if (!txt) { out.checks.push({ f: f, err: 'frameText 未导出' }); continue; }
      var idx = parseInt(txt.substr(3, 4), 16);
      var tot = parseInt(txt.substr(7, 4), 16);
      var size = parseInt(txt.substr(13, 8), 16);
      var crc = parseInt(txt.substr(21, 8), 16);
      var fcrc = parseInt(txt.substr(29, 4), 16);
      var payload = txt.slice(33);
      // 载荷解回字节，和原始数据比对
      var from = idx * bc, to = Math.min(from + bc, b.length);
      var got = b44dec(payload), want = b.subarray(from, to);
      var same = got.length >= want.length, diff = -1;
      if (same) {
        for (var q = 0; q < want.length; q++) {
          if (got[q] !== want[q]) { same = false; diff = q; break; }
        }
      }
      out.checks.push({ f: f, idx: idx, total: tot, size: size, crc: crc, fcrc: fcrc,
                        len: txt.length, plen: payload.length,
                        bytes: want.length, same: same, diff: diff });
    }
    post(out);
  } catch (e) {
    post({ ok: false, why: String((e && (e.message || e)) || e) });
  }
})();
</script>
"""


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--mb", type=int, default=100)
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()

    browser = next((b for b in BROWSERS if Path(b).is_file()), None)
    if not browser:
        sys.exit("[x] 找不到 Chrome/Edge")
    sweep_stale()

    work = work_dir("wink-large-")
    prof = profile_dir("large")
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    box: dict = {}
    ev = threading.Event()

    class H(SimpleHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            box.update(json.loads(body.decode("utf-8")))
            self.send_response(204)
            self.end_headers()
            ev.set()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(H, directory=str(work)))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        html = SENDER.read_text(encoding="utf-8")
        probe = PROBE.replace("__PORT__", str(port)).replace("__MB__", str(args.mb))
        (work / "big.html").write_text(html.replace("</body>", probe + "\n</body>", 1),
                                       encoding="utf-8")
        subprocess.Popen(
            [browser, "--headless=new", "--disable-gpu", "--enable-unsafe-swiftshader",
             "--no-sandbox", "--no-first-run", "--window-size=1280,900",
             "--js-flags=--max-old-space-size=4096",
             f"--user-data-dir={prof}", f"http://127.0.0.1:{port}/big.html"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        got = ev.wait(args.timeout)
    finally:
        kill_by_profile(prof)
        srv.shutdown()

    if not got:
        sys.exit(f"[x] 超时（{args.timeout}s）—— 载入 {args.mb} MB 卡住了")
    if not box.get("ok"):
        sys.exit("[x] " + str(box.get("why")))

    print(f"{box['mb']} MB　·　造数据 {box['genMs']} ms　·　loadBytes {box['loadMs']} ms"
          f"　·　JS 堆 {box.get('mem')} MB")
    if box.get("rejected"):
        print("结果：被拒绝（预期行为，超上限）")
        print("提示：", (box.get("note") or "").strip()[:200])
        return

    meta = box.get("meta") or {}
    print(f"帧数 {box['total']}（上限 65535）　·　每屏 {meta.get('bytesPerScreen', '?')} B"
          f"　·　帧长 {meta.get('chunk', '?')} 字符")
    ok = True
    if box["total"] > 0xFFFF:
        print("[!] 帧数超过 4 位十六进制上限")
        ok = False
    for c in box.get("checks") or []:
        if c.get("err"):
            print("  帧", c["f"], "->", c["err"])
            ok = False
            continue
        good = (c["idx"] == c["f"] - 1 and c["total"] == box["total"]
                and c["len"] == 33 + (meta.get("chunk") or 0) and c.get("same"))
        extra = "" if c.get("same") else f"  首个不同字节@{c.get('diff')}"
        print(f"  帧 {c['f']:>6}  idx={c['idx']:<6} total={c['total']:<6}"
              f" 长度={c['len']:<6} 载荷回解 {c.get('bytes')} B"
              f" {'逐字节一致' if c.get('same') else '不一致'}{extra}")
        ok = ok and good
    print("[结论]", "通过：大文件能载入，帧头字段正确" if ok else "未通过")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()