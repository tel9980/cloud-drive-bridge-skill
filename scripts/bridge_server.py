#!/usr/bin/env python3
"""网盘桥接服务：把 115 / 天翼云盘包装成 DSH 插件约定的 5 个 HTTP 端点。

端点（provider = '115' 或 'tianyiyun'）：
  GET  /<provider>/list?q=&path=
  GET  /<provider>/read?path=
  GET  /<provider>/search?q=&path=&limit=
  POST /<provider>/upload   body {"localPath","remotePath"}
  PUT  /<provider>/write    body {"path","content"}
  GET  /health              （自检，无需 token）
"""

import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# vendored deps (py115 needs a Py3.11 shim; oss2 needs its deps)
sys.path.insert(0, os.path.join(HERE, 'vendor'))
sys.path.insert(0, os.path.join(HERE, 'vendor', 'lib', 'oss2'))

CONFIG_PATH = os.path.join(HERE, "config.json")
BRIDGE_TOKEN = ""
PROVIDERS = {}


def load_config():
    if not os.path.exists(CONFIG_PATH):
        return None
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def init_providers(cfg):
    from providers import build_provider

    out = {}
    for key, pcfg in (cfg.get("providers") or {}).items():
        if not pcfg.get("cookie"):
            continue
        try:
            out[key] = build_provider(key, pcfg)
        except Exception as exc:
            print(f"[warn] provider {key} 初始化失败: {exc}", file=sys.stderr)
    return out


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "CloudDriveBridge/1.0"

    def log_message(self, fmt, *args):
        print("[http] " + (fmt % args), file=sys.stderr)

    def _reply(self, code, obj):
        # The DSH plugin treats any non-2xx as a thrown error and, in its catch
        # path, drops schema-required fields (entries/results), which fails tool
        # output validation. Always answer HTTP 200 and carry error info in JSON.
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None

    def _auth_ok(self):
        if not BRIDGE_TOKEN:
            return True
        return self.headers.get("Authorization", "") == f"Bearer {BRIDGE_TOKEN}"

    def do_GET(self):
        try:
            parts = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

            if parts == ["health"]:
                self._reply(200, {"ok": True, "providers": list(PROVIDERS)})
                return
            if not self._auth_ok():
                self._reply(200, {"ok": False, "entries": [], "results": [], "error": "token 不对（需 Authorization: Bearer <token>）"})
                return
            if not parts:
                self._reply(200, {"ok": False, "entries": [], "results": [], "error": "路径形如 /115/list?path=/"})
                return
            # plugin config uses baseUrl like .../drive/115, so requests arrive
            # as /drive/115/list — accept an optional '/drive' prefix.
            if parts and parts[0] == 'drive':
                parts = parts[1:]
            pid, endpoint = parts[0], parts[1] if len(parts) > 1 else ""
            provider = PROVIDERS.get(pid)
            if provider is None:
                # NOTE: must return HTTP 200 here. The plugin's bridgeJson() throws
                # on any non-2xx, and its catch path drops required fields (entries/
                # results), which makes the tool output fail schema validation.
                self._reply(200, {"ok": False, "entries": [], "results": [], "error": f"provider {pid!r} 未配置或 Cookie 为空。当前已配置：{list(PROVIDERS) or '（无）'}。请先在 config.json 填入该网盘 Cookie 并重启服务。"})
                return

            if endpoint == "list":
                result = provider.list(query.get("path", "/"))
                out = {"provider": pid, "path": query.get("path", "/"), **result}
                out.setdefault("entries", [])
                self._reply(200, out)
            elif endpoint == "read":
                result = provider.read(query.get("path", ""))
                out = {"provider": pid, "path": query.get("path", ""), **result}
                self._reply(200, out)
            elif endpoint == "search":
                result = provider.search(query.get("q", ""), query.get("path", "/"), int(query.get("limit", 20)))
                out = {"provider": pid, **result}
                out.setdefault("results", [])
                self._reply(200, out)
            else:
                self._reply(404, {"ok": False, "entries": [], "results": [], "error": f"未知端点 {endpoint}"})
        except Exception as exc:
            self._reply(500, {"ok": False, "entries": [], "results": [], "error": f"{type(exc).__name__}: {exc}"})

    def do_POST(self):
        try:
            parts = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
            if not self._auth_ok():
                self._reply(401, {"ok": False, "error": "token 不对"})
                return
            # plugin config uses baseUrl like .../drive/115, so requests arrive
            # as /drive/115/list — accept an optional '/drive' prefix.
            if parts and parts[0] == 'drive':
                parts = parts[1:]
            pid, endpoint = parts[0], parts[1] if len(parts) > 1 else ""
            provider = PROVIDERS.get(pid)
            if provider is None:
                self._reply(404, {"ok": False, "error": f"provider {pid!r} 未配置"})
                return
            body = self._body()
            if endpoint == "upload" and isinstance(body, dict):
                self._reply(200, {"provider": pid, **provider.upload(body.get("localPath"), body.get("remotePath"))})
            else:
                self._reply(404, {"ok": False, "error": f"未知端点 {endpoint}"})
        except Exception as exc:
            self._reply(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def do_PUT(self):
        try:
            parts = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
            if not self._auth_ok():
                self._reply(401, {"ok": False, "error": "token 不对"})
                return
            # plugin config uses baseUrl like .../drive/115, so requests arrive
            # as /drive/115/list — accept an optional '/drive' prefix.
            if parts and parts[0] == 'drive':
                parts = parts[1:]
            pid, endpoint = parts[0], parts[1] if len(parts) > 1 else ""
            provider = PROVIDERS.get(pid)
            if provider is None:
                self._reply(404, {"ok": False, "error": f"provider {pid!r} 未配置"})
                return
            body = self._body()
            if endpoint == "write" and isinstance(body, dict):
                self._reply(200, {"provider": pid, **provider.write(body.get("path"), body.get("content", ""))})
            else:
                self._reply(404, {"ok": False, "error": f"未知端点 {endpoint}"})
        except Exception as exc:
            self._reply(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def main():
    global BRIDGE_TOKEN, PROVIDERS
    cfg = load_config()
    if cfg is None:
        print("找不到 config.json，请复制 config.example.json 后填写。", file=sys.stderr)
        sys.exit(1)
    BRIDGE_TOKEN = cfg.get("token", "")
    PROVIDERS = init_providers(cfg)
    port, host = int(cfg.get("port", 8787)), cfg.get("host", "127.0.0.1")
    print(f"网盘桥接服务已启动: http://{host}:{port}")
    print(f"已配置: {list(PROVIDERS.keys()) or '（无，请检查 config.json 的 cookie）'}")
    ThreadingHTTPServer((host, port), BridgeHandler).serve_forever()


if __name__ == "__main__":
    main()
