#!/usr/bin/env python3
"""TagSoul 前端交付包 · Python 标准库静态服务器（没有 Node 时用）。

用法：
    python3 serve.py
    TAGSOUL_BACKEND=http://127.0.0.1:8000 PORT=4173 python3 serve.py
    HOST=0.0.0.0 python3 serve.py          # 手机同局域网
"""
from __future__ import annotations

import http.client
import json
import mimetypes
import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = (HERE / "dist").resolve()
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "4173"))
BACKEND = os.environ.get("TAGSOUL_BACKEND", "http://127.0.0.1:8000").rstrip("/")
BACKEND_URL = urllib.parse.urlsplit(BACKEND)


def guess_type(path: Path) -> str:
    ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
        ctype += "; charset=utf-8"
    return ctype


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TagSoulHandoff/1.0"

    def do_GET(self) -> None:
        self._route()

    def do_HEAD(self) -> None:
        self._route()

    def do_POST(self) -> None:
        self._route()

    def _route(self) -> None:
        path = urllib.parse.urlsplit(self.path).path

        if path == "/api" or path.startswith("/api/") or path in ("/readyz", "/healthz"):
            self._proxy()
            return

        if path.startswith("/images/"):
            if self._static(path):
                return
            self._proxy()
            return

        if self._static(path):
            return

        # 前端路由（/product/xxx、/advisor…）回退到 index.html。
        if not Path(path).suffix and self.command in ("GET", "HEAD"):
            index = ROOT / "index.html"
            if index.is_file():
                self._send_file(index)
                return

        self._send_text(404, "404")

    def _safe_path(self, path: str) -> Path | None:
        try:
            relative = urllib.parse.unquote(path).lstrip("/")
        except Exception:
            return None
        target = (ROOT / relative).resolve()
        if target != ROOT and ROOT not in target.parents:
            return None
        return target

    def _static(self, path: str) -> bool:
        target = self._safe_path(path)
        if target is None or not target.exists():
            return False
        if target.is_dir():
            target = target / "index.html"
        if target.is_file():
            self._send_file(target)
            return True
        return False

    def _send_file(self, target: Path) -> None:
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", guess_type(target))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send_text(self, status: int, text: str) -> None:
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _proxy(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None

        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in ("host", "connection", "content-length", "accept-encoding")
        }
        headers["Host"] = BACKEND_URL.netloc
        headers["Accept-Encoding"] = "identity"
        if body is not None:
            headers["Content-Length"] = str(len(body))

        connection_class = (
            http.client.HTTPSConnection if BACKEND_URL.scheme == "https" else http.client.HTTPConnection
        )
        connection = connection_class(BACKEND_URL.hostname, BACKEND_URL.port, timeout=180)
        try:
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            data = response.read()

            self.send_response(response.status, response.reason)
            for key, value in response.getheaders():
                if key.lower() in ("connection", "transfer-encoding", "content-length", "content-encoding"):
                    continue
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
        except Exception as error:  # noqa: BLE001 - 交接脚本要把原因原样告诉 A
            try:
                self._send_json(
                    502,
                    {"detail": f"连不上后端 {BACKEND}（{error}）。先确认 uvicorn 已在跑。"},
                )
            except Exception:
                pass
        finally:
            connection.close()

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[frontend] {fmt % args}\n")


def main() -> None:
    if not (ROOT / "index.html").is_file():
        print(f"找不到 {ROOT / 'index.html'}；请确认解压后 dist/ 和 serve.py 在同一层。")
        raise SystemExit(1)

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    shown_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    print(f"TagSoul 前端已启动：http://{shown_host}:{PORT}")
    print(f"API / 图片后端：{BACKEND}")
    print("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
