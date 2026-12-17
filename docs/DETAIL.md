# 网盘助手 · 桥接协议细节

插件不内置任何账号/凭证，采用**本地 HTTP 桥接**：你运行一个服务，把网盘 API 封装成下面 5 个端点，插件在对话里调用它。

## 现在就能试（demo）

`demo` 是桥接服务内置的演示文件树，不需要凭证。直接对 DSH 说：

- 「列出演示网盘根目录」
- 「读一下 /项目计划.md」
- 「搜一下演示网盘里有没有会议纪要」

demo 的上传/写回只记录在会话内存中，不写真实网盘。

## HTTP 端点

provider = `115` / `tianyiyun` / `demo`，插件 baseUrl 形如 `http://127.0.0.1:8787/drive/<provider>`，服务同时接受带 `/drive` 前缀和不带前缀的路径。

| 端点 | 方法 | 参数 / 请求体 | 返回 |
|---|---|---|---|
| `/list` | GET | `path` | `{ entries: [{name,path,type,size,modified}] }` |
| `/read` | GET | `path` | `{ path, mimeType, content, truncated }` |
| `/search` | GET | `q`, `path`, `limit` | `{ results: [...] }` |
| `/upload` | POST | `{ localPath, remotePath }` | `{ ok, remotePath, message }` |
| `/write` | PUT | `{ path, content }` | `{ ok, path, message }` |
| `/health` | GET | — | `{ ok, providers: [...] }` |

**重要**：桥接服务对所有请求都返回 **HTTP 200**，错误放在 JSON 的 `error` 字段，并带上 `entries`/`results` 空数组。原因是 DSH 插件对非 2xx 会在 catch 路径丢掉 schema 必填字段，导致工具输出校验失败。自己实现桥接服务时务必照此约定。

## 插件配置

```yaml
- id: cloud-drive-bridge
  config:
    providers:
      "115":
        baseUrl: http://127.0.0.1:8787/drive/115
        token: ""          # 可选，会以 Authorization: Bearer 发送
      tianyiyun:
        baseUrl: http://127.0.0.1:8787/drive/tianyiyun
      demo:
        baseUrl: http://127.0.0.1:8787/drive/demo
```

凭证与 token 放在桥接服务侧（`config.json`），不要写进聊天或公开仓库。配置改动后需重新加载插件才生效。

## 文档处理

读文件只是取回文本；润色、翻译、摘要、生成 PPT 由智能体配合 `office`、`selfmedia-creator` 等技能完成，再用 `cloud_drive_write` 写回网盘。写回前先确认目标路径。
