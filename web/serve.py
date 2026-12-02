#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地静态服务：把同目录下的 send.html 和 recv.html 一起提供出来。

为什么需要它：接收端要调用 `getUserMedia`（摄像头）/ `getDisplayMedia`（录屏），
这两个 API 硬性要求 secure context。浏览器把 `http://127.0.0.1` 和 `http://localhost`
视作 potentially trustworthy origin —— 也就是说**本机访问走裸 HTTP 就是 secure
context，摄像头可用，完全不需要证书、不需要 HTTPS**。

发送端其实不需要服务（双击 send.html 用 file:// 就能发），但两个页面在同一个目录，
顺手一起提供：打开 http://127.0.0.1:8765/ 就是一个二选一的入口页。

用法：
    python serve.py                # 只绑 127.0.0.1，本机接收（推荐）
    python serve.py --port 9000
    python serve.py --no-browser
    python serve.py --lan          # 绑 0.0.0.0，供同局域网另一台机器访问（见警告）
"""

from __future__ import annotations

import argparse
import http.server
import socket
import socketserver
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent

LANDING = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>Wink</title>
<style>
  body {{ margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center;
         background:#0b1220; color:#e8eef7;
         font:15px/1.7 system-ui, "Microsoft YaHei", sans-serif; }}
  main {{ width:min(760px, 92vw); }}
  h1 {{ font-size:20px; font-weight:600; margin:0 0 4px; letter-spacing:.02em; }}
  p {{ color:#8fa3bd; margin:0 0 22px; font-size:13px; }}
  .cards {{ display:flex; gap:14px; flex-wrap:wrap; }}
  a.card {{ flex:1 1 300px; display:block; padding:18px 20px; border-radius:14px;
            background:#121b2b; border:1px solid #22314a; color:inherit; text-decoration:none; }}
  a.card:hover {{ border-color:#3b82f6; background:#152136; }}
  a.card b {{ display:block; font-size:17px; margin-bottom:6px; }}
  a.card span {{ color:#8fa3bd; font-size:12.5px; }}
  code {{ background:#1b2740; padding:1px 6px; border-radius:5px; font-size:12px; }}
</style></head><body><main>
  <h1>Wink</h1>
  <p>把一个文件变成二维码流过屏幕，另一台机器用摄像头收回来。两台机器各开一个页面。</p>
  <div class="cards">
    <a class="card" href="recv.html"><b>接收端 →</b>
      <span>在这台机器上开：选窗口/摄像头，自动收齐、校验、下载。<br>
      需要 <code>127.0.0.1</code> 或 <code>localhost</code> 访问（摄像头要求 secure context）。</span></a>
    <a class="card" href="send.html"><b>发送端 →</b>
      <span>在要发文件的那台机器上开：拖进文件，全屏播放。<br>
      也可以直接双击 <code>send.html</code>，不需要服务。</span></a>
  </div>
</main></body></html>
"""


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        # 根路径给一个二选一的入口，而不是目录列表
        if self.path in ("/", "/index.html"):
            body = LANDING.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        # 换版本后别让浏览器拿旧缓存
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stdout.write("  %s\n" % (fmt % args))


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def free_port(preferred: int) -> int:
    for port in [preferred, 0]:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
        except OSError:
            continue
    raise SystemExit("找不到可用端口")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--lan", action="store_true", help="绑 0.0.0.0，允许局域网其它机器访问")
    args = ap.parse_args()

    for need in ("recv.html", "send.html"):
        if not (ROOT / need).is_file():
            sys.exit(f"缺少 {need}：先跑 python tools/build_2d.py 生成")

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    port = args.port if args.lan else free_port(args.port)
    url = f"http://127.0.0.1:{port}/recv.html"

    httpd = Server((host, port), Handler)
    print("=" * 66)
    print(f"接收端：{url}")
    print(f"发送端：http://127.0.0.1:{port}/send.html")
    print(f"入口页：http://127.0.0.1:{port}/")
    if args.lan:
        ip = "127.0.0.1"
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
        except OSError:
            pass
        print("-" * 66)
        print(f"局域网发送端：http://{ip}:{port}/send.html")
        print(f"局域网接收端：http://{ip}:{port}/recv.html")
        print("！警告：局域网 IP 是明文 HTTP，不是 secure context，")
        print("        另一台机器的浏览器会拒绝摄像头/录屏。只当发送端时可用。")
    else:
        print("-" * 66)
        print("本机访问 = secure context，摄像头/录屏可直接用，无需证书。")
    print("Ctrl+C 停止")
    print("=" * 66)

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()