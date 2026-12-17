"""网盘 provider 实现。

- demo：内存文件树，自测用。
- 115：基于 deadblue/py115（逆向 Web API，Cookie: UID/CID/KID/SEID）。
- tianyiyun：天翼云盘 Cookie 通道（逆向私有 API，HTTP 标准库实现）。

每个 provider 暴露统一接口：list(path) / read(path) / search(q,path,limit)
/ upload(localPath,remotePath) / write(path,content)，返回 dict。
"""

import io
import json
import os
import time
import hashlib
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timezone

import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
sys.path.insert(0, os.path.join(HERE, "vendor", "lib", "oss2"))


class BridgeError(Exception):
    pass


def _cookies_from_config(config):
    """config['cookie'] 可以是整行 'UID=x; CID=y; ...' 或 dict。"""
    raw = config.get("cookie") or ""
    if isinstance(raw, dict):
        return {str(k).strip(): str(v).strip() for k, v in raw.items()}
    out = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


# ------------------------------------------------------------------ demo

class _DemoProvider:
    def __init__(self, config):
        self.files = {
            "/项目说明.md": "# 演示文件\n\n这是网盘桥接服务的自测文件，证明 HTTP 链路是通的。\n",
            "/资料/会议纪要.md": "# 会议纪要（演示）\n\n- 桥接服务已启动\n",
        }

    def list(self, path="/"):
        path = path or "/"
        prefix = path.rstrip("/") + "/" if path != "/" else "/"
        names, dirs = [], set()
        for p in self.files:
            if path != "/" and not p.startswith(prefix):
                continue
            rest = p[len(prefix):] if path != "/" else p.lstrip("/")
            if "/" in rest:
                d = rest.split("/", 1)[0]
                if d not in dirs:
                    dirs.add(d)
                    names.append({"name": d, "path": (prefix + d), "type": "directory", "size": 0})
            else:
                names.append({"name": rest, "path": p, "type": "file", "size": len(self.files[p].encode())})
        return {"entries": names}

    def read(self, path):
        if path in self.files:
            return {"content": self.files[path], "mimeType": "text/plain", "truncated": False}
        return {"error": f"文件不存在: {path}"}

    def search(self, query, path="/", limit=20):
        q = (query or "").lower()
        result = [{"name": p.split("/")[-1], "path": p, "type": "file"} for p in self.files if q in p.lower()]
        return {"results": result[:limit]}

    def upload(self, local_path, remote_path):
        return {"ok": True, "message": "演示模式：上传只登记，不真正读本地文件", "remotePath": remote_path}

    def write(self, path, content):
        self.files[path] = content
        return {"ok": True, "path": path, "message": "演示模式：已写入内存文件"}


# -------------------------------------------------------------------- 115

class _P115Provider:
    """115 网盘：用 py115 库走逆向 Web 接口。

    配置：cookie（UID/CID/KID/SEID 整行或 dict）。
    path 以 '/' 开头，根目录 '/' 对应 dir_id='0'；子目录按名字逐级 getid 解析。
    """

    def __init__(self, config):
        cookies = _cookies_from_config(config)
        missing = [k for k in ("UID", "CID", "SEID") if not cookies.get(k)]
        if missing:
            raise BridgeError("115 cookie 缺少字段: " + ", ".join(missing) + "（需 UID/CID/KID/SEID）")
        import types
        import py115  # noqa: F401
        from py115 import Cloud
        from py115.lowlevel.api.dir import DirGetIdApi

        self.DirGetIdApi = DirGetIdApi
        self.cloud = Cloud(credential={k: cookies[k] for k in ("UID", "CID", "KID", "SEID") if k in cookies})
        self.storage = self.cloud.storage()
        self._low = self.cloud.lowlevel()
        self._dir_ids = {"/": "0"}

    def _resolve_dir(self, path):
        path = (path or "/").strip()
        if not path or path == "/":
            return "0"
        if path in self._dir_ids:
            return self._dir_ids[path]
        cur = "0"
        parts = [p for p in path.split("/") if p]
        for i, part in enumerate(parts):
            key = "/" + "/".join(parts[:i + 1])
            if key in self._dir_ids:
                cur = self._dir_ids[key]
                continue
            cur = self._low.call_api(self.DirGetIdApi("/" + "/".join(parts[:i + 1])))
            self._dir_ids[key] = cur
        return cur

    @staticmethod
    def _entry(f):
        return {
            "name": getattr(f, "name", ""),
            "path": "",  # 115 用 file_id；调用方可用 read 时的 path 约定
            "type": "directory" if getattr(f, "is_dir", False) else "file",
            "size": getattr(f, "size", 0) or 0,
            "id": getattr(f, "file_id", ""),
            "pickcode": getattr(f, "pickcode", ""),
        }

    def list(self, path="/"):
        dir_id = self._resolve_dir(path)
        entries = []
        for f in self.storage.list_files(dir_id):
            e = self._entry(f)
            # path 用目录路径 + 文件名；read 时再按名字找 pickcode
            e["path"] = path.rstrip("/") + "/" + e["name"]
            entries.append(e)
        return {"entries": entries, "path": path, "dir_id": dir_id}

    def _find_file(self, path):
        """path -> (file_id, pickcode, size)。逐级列目录按文件名精确匹配。"""
        parts = [p for p in (path or "").split("/") if p]
        if not parts:
            return None
        name = parts[-1]
        dir_path = "/" + "/".join(parts[:-1]) if len(parts) > 1 else "/"
        dir_id = self._resolve_dir(dir_path)
        for f in self.storage.list_files(dir_id):
            if getattr(f, "name", "") == name and not getattr(f, "is_dir", False):
                return f
        return None

    def read(self, path):
        f = self._find_file(path)
        if f is None:
            return {"error": f"文件不存在或不是文本文件: {path}"}
        from py115.types import DownloadTicket
        ticket = self.storage.request_download(getattr(f, "pickcode", ""))
        req = urllib.request.Request(ticket.url, headers=ticket.headers)
        # 绕过环境代理里 [::1] 的坏端口
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=30) as resp:
            data = resp.read(1024 * 1024)  # 上限 1MB，避免把大文件塞进上下文
        truncated = len(data) >= 1024 * 1024
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            return {"error": "文件不是 UTF-8 文本，无法按文本读取", "mimeType": "application/octet-stream"}
        return {"content": content, "mimeType": "text/plain", "truncated": truncated, "path": path}

    def search(self, query, path="/", limit=20):
        results = []
        for f in self.storage.search_files(query, "0"):
            e = self._entry(f)
            e["path"] = "/" + e["name"]
            results.append(e)
            if len(results) >= limit:
                break
        return {"results": results, "query": query, "path": path}

    def upload(self, local_path, remote_path):
        if not local_path or not os.path.isfile(local_path):
            return {"ok": False, "error": f"本地文件不存在: {local_path}"}
        parts = [p for p in (remote_path or "").split("/") if p]
        if not parts:
            return {"ok": False, "error": "remotePath 无效"}
        name = parts[-1]
        dir_path = "/" + "/".join(parts[:-1]) if len(parts) > 1 else "/"
        dir_id = self._resolve_dir(dir_path)
        result = self.storage.request_upload(dir_id, local_path)
        if isinstance(result, str):
            return {"ok": True, "remotePath": remote_path, "message": "秒传成功", "pickcode": result}
        return self._finish_oss_upload(result, local_path, remote_path)

    def _finish_oss_upload(self, ticket, local_path, remote_path):
        import oss2
        auth = oss2.Auth(ticket.access_key_id, ticket.access_key_secret)
        bucket = oss2.Bucket(auth, ticket.endpoint, ticket.bucket_name)
        headers = {"x-oss-callback": ticket.callback, "x-oss-callback-var": ticket.callback_var}
        with open(local_path, "rb") as fp:
            bucket.put_object(ticket.object_key, fp, headers=headers)
        return {"ok": True, "remotePath": remote_path, "message": "已上传到 OSS"}

    def write(self, path, content):
        """覆盖/新建文本文件：写到本地临时文件后走上传（115 无原地改内容 API）。"""
        if not path or not path.strip("/"):
            return {"ok": False, "error": "path 无效"}
        tmp = "/tmp/cloud-bridge-write-" + hashlib.md5((path + str(time.time())).encode()).hexdigest() + ".txt"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content or "")
        try:
            return self.upload(tmp, path)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


# -------------------------------------------------------------- tianyiyun

class _TianyiProvider:
    """天翼云盘：网页 Cookie 通道，逆向私有 API。

    配置：cookie（整行 'SSON=...; ...' 或 dict）。注意 SSON 绑定登录 IP，
    失效时需重新抓 Cookie。
    """

    WEB = "https://cloud.189.cn"
    API = "https://api.cloud.189.cn"

    def __init__(self, config):
        self.cookies = _cookies_from_config(config)
        if not self.cookies:
            raise BridgeError("天翼云盘 cookie 为空")
        # 简单校验：至少一个关键字段
        if not any(k.upper() in ("SSON", "LT", "OPENINFO", "COOKIE_LOGIN_USER") for k in self.cookies):
            raise BridgeError("天翼云盘 cookie 缺少关键字段（SSON/LT/OPENINFO 或 COOKIE_LOGIN_USER）")

    def _headers(self):
        return {
            "Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items()),
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Referer": self.WEB + "/",
        }

    def _get(self, url, params=None):
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=self._headers())
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except Exception:
                return {"_raw": raw}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            return {"error": f"天翼接口 HTTP {exc.code}: {body[:200]}（多为 Cookie 失效或接口参数需调整）"}
        except Exception as exc:
            return {"error": f"天翼请求失败: {type(exc).__name__}: {exc}"}

    def _file_list(self, folder_id="-11", page=1):
        url = self.WEB + "/api/open/file/listFiles.action"
        params = {
            "folderId": folder_id, "orderBy": "lastOpTime", "descending": "true",
            "pageNum": page, "pageSize": 60, "iconOption": 5, "mediaType": 0,
        }
        data = self._get(url, params)
        ao = data.get("fileListAO") or data
        folders = ao.get("folderList") or []
        files = ao.get("fileList") or []
        out = []
        for f in folders:
            out.append({"name": f.get("name", ""), "path": "", "type": "directory",
                        "size": 0, "id": f.get("id"), "modified": f.get("lastOpTime", "")})
        for f in files:
            out.append({"name": f.get("name", ""), "path": "", "type": "file",
                        "size": f.get("size", 0), "id": f.get("id"), "modified": f.get("lastOpTime", "")})
        return out, ao.get("count", 0)

    def list(self, path="/"):
        # 天翼用 folderId，不直接用路径。这里把 path 当 folderId 用：'/'-11 表示根目录。
        folder_id = "-11" if path in ("", "/") else path
        entries, count = self._file_list(folder_id)
        for e in entries:
            e["path"] = ("" if e["type"] == "directory" else str(e["id"]))
            if e["type"] == "directory":
                e["path"] = str(e["id"])
        return {"entries": entries, "path": path, "folderId": folder_id, "count": count,
                "hint": "天翼云盘用 folderId 定位；子目录请用返回的 id 作为 path 再 list"}

    def _search(self, keyword, limit=20):
        url = self.WEB + "/api/cloud.189.cn/searchFiles.action"
        params = {"folderId": "-11", "fileName": keyword, "fileType": 0, "mediaType": 0}
        data = self._get(url, params)
        raw = data.get("fileList") or data.get("fileListAO", {}).get("fileList") or []
        out = []
        for f in raw[:limit]:
            out.append({"name": f.get("name", ""), "path": str(f.get("id", "")), "type": "file",
                        "size": f.get("size", 0), "id": f.get("id")})
        return out

    def search(self, query, path="/", limit=20):
        return {"results": self._search(query, limit), "query": query, "path": path}

    def _download_url(self, file_id):
        url = self.WEB + "/open/file/getFileDownloadUrl.action"
        data = self._get(url, {"fileId": file_id})
        link = data.get("downloadUrl") or data.get("url") or ""
        if link.startswith("//"):
            link = "https:" + link
        return link

    def read(self, path):
        file_id = path.strip("/")
        if not file_id:
            return {"error": "天翼云盘 read 需要文件 id 作为 path（先 list/search 获取）"}
        link = self._download_url(file_id)
        if not link:
            return {"error": "拿不到下载直链；可能是 Cookie 失效或文件需要登录态"}
        req = urllib.request.Request(link, headers={"User-Agent": self._headers()["User-Agent"]})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=30) as resp:
            data = resp.read(1024 * 1024)
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            return {"error": "文件不是 UTF-8 文本", "mimeType": "application/octet-stream"}
        return {"content": content, "mimeType": "text/plain", "truncated": len(data) >= 1024 * 1024}

    def upload(self, local_path, remote_path):
        if not local_path or not os.path.isfile(local_path):
            return {"ok": False, "error": f"本地文件不存在: {local_path}"}
        name = os.path.basename(remote_path)
        size = os.path.getsize(local_path)
        with open(local_path, "rb") as f:
            md5 = hashlib.md5(f.read()).hexdigest().upper()
        # 第一步：创建上传任务
        url = self.WEB + "/createUploadFile.action"
        params = {
            "parentFolderId": "-11", "fileName": name, "size": size, "md5": md5,
            "opertype": 1, "flag": 1, "resumePolicy": 1, "isLog": 0,
            "clientType": 1, "lastWrite": int(time.time() * 1000),
        }
        data = self._get(url, params)
        upload_url = data.get("fileUploadUrl") or data.get("uploadUrl")
        commit_url = data.get("fileCommitUrl") or data.get("commitUrl")
        if data.get("fileDataExists") == 1:
            return {"ok": True, "remotePath": remote_path, "message": "秒传成功"}
        if not upload_url or not commit_url:
            return {"ok": False, "error": "创建上传任务失败: " + json.dumps(data, ensure_ascii=False)[:300]}
        # 第二步：PUT 文件字节
        with open(local_path, "rb") as fp:
            body = fp.read()
        req = urllib.request.Request(upload_url, data=body, method="PUT", headers={
            "Edrive-UploadFileId": str(data.get("uploadFileId", "")),
            "Edrive-UploadFileRange": f"0-{size - 1}",
            "ResumePolicy": "1",
        })
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=120) as resp:
            resp.read()
        # 第三步：提交
        commit_params = {"uploadFileId": data.get("uploadFileId"), "opertype": 1, "isLog": 0}
        result = self._get(commit_url, commit_params)
        return {"ok": True, "remotePath": remote_path, "message": "上传完成", "result": str(result)[:200]}

    def write(self, path, content):
        """天翼无原地改内容 API：这里实现为上传同名文件（可能生成副本）。"""
        if not path or not path.strip("/"):
            return {"ok": False, "error": "path 无效"}
        name = path.strip("/").split("/")[-1]
        tmp = "/tmp/cloud-bridge-write-" + hashlib.md5((path + str(time.time())).encode()).hexdigest() + ".txt"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content or "")
        try:
            res = self.upload(tmp, "/" + name)
            if res.get("ok"):
                res["warning"] = "天翼云盘没有原地覆盖 API：这是上传同名文件，可能产生副本而非覆盖原文件"
            return res
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


class _UnconfiguredProvider:
    def __init__(self, name, reason):
        self.name = name
        self.reason = reason

    def _err(self):
        return {"ok": False, "error": self.reason}

    def list(self, path="/"):
        return self._err()

    def read(self, path):
        return self._err()

    def search(self, query, path="/", limit=20):
        return self._err()

    def upload(self, local_path, remote_path):
        return self._err()

    def write(self, path, content):
        return self._err()


def build_provider(key, config):
    key = str(key).lower()
    try:
        if key == "demo":
            return _DemoProvider(config)
        if key == "115":
            return _P115Provider(config)
        if key in ("tianyiyun", "ctyun", "天翼云盘"):
            return _TianyiProvider(config)
    except Exception as exc:
        return _UnconfiguredProvider(key, f"{key} provider 初始化失败: {type(exc).__name__}: {exc}")
    return _UnconfiguredProvider(key, f"未知 provider: {key}")
