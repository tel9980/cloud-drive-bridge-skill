---
name: cloud-drive-bridge
description: |
  在 115、天翼云盘或演示网盘中列出文件、读取内容、按名搜索、上传本地文件、写回文本，并对取回的文档做摘要、润色、翻译或格式转换。
  当用户提到网盘/云盘文件、115、天翼云盘，或说「看看网盘里的 XX」「把这份文档传到网盘」「找找网盘里有没有 XX」时使用。
version: 1.0.0
changelog: |
  v1.0.0 2026-12-17：首个公开版。DSH 插件提供 6 个 cloud_drive_* 工具 + 本地 HTTP 桥接服务，支持 115 / 天翼云盘 / 内置 demo。
---

# cloud-drive-bridge · 在聊天框里操作网盘文件

让 DSH 助手在对话里直接列目录、读文档、搜索、上传、写回网盘文件。真实网盘走**本地 HTTP 桥接**：Cookie 只留在你自己电脑的服务里，不进模型、不进对话。

## 组件

| 部分 | 位置 | 作用 |
|---|---|---|
| DSH 插件（bundle） | 本仓库根目录 | 提供 6 个 `cloud_drive_*` 工具 |
| 桥接服务 | `scripts/bridge_server.py` | 把网盘 API 封装成 HTTP 端点 |
| 本技能 | `skills/cloud-drive-bridge/SKILL.md` | 教 Agent 何时用哪个工具 |

## 安装

### 1. 克隆到 DSH 技能目录

```bash
git clone https://github.com/tel9980/cloud-drive-bridge-skill.git ~/.dsh/skills/cloud-drive-bridge
cd ~/.dsh/skills/cloud-drive-bridge
```

### 2. 安装桥接服务的 Python 依赖（真实网盘才需要）

```bash
bash scripts/install_deps.sh     # 装 py115 + oss2 到 scripts/vendor/（不污染系统）
```

> `demo` 模式不需要这一步，也不需要任何 Cookie。

### 3. 配置并启动桥接服务

```bash
cp config.example.json config.json
# 编辑 config.json，填入你的网盘 Cookie（见下方），demo 可留空
python3 scripts/bridge_server.py
```

看到 `网盘桥接服务已启动: http://127.0.0.1:8787` 即可。保持终端开着。

### 4. 安装 DSH 插件

在 DSH 对话里让助手执行：

```js
plugin_manager({ action: 'install_bundle', target: '~/.dsh/skills/cloud-drive-bridge' })
```

安装后编辑 `cordis.patch.yml`，把 `customSkillDirs` 里的 `./skills` 改成实际绝对路径（如 `~/.dsh/skills/cloud-drive-bridge/skills`）。装完**不用重启 DSH**。

### 5. 配插件的网盘地址

在插件配置里填（token 可选，会以 `Authorization: Bearer` 发送）：

```yaml
- id: cloud-drive-bridge
  config:
    providers:
      "115":
        baseUrl: http://127.0.0.1:8787/drive/115
      tianyiyun:
        baseUrl: http://127.0.0.1:8787/drive/tianyiyun
      demo:
        baseUrl: http://127.0.0.1:8787/drive/demo
```

> 桥接服务对所有响应返回 HTTP 200，错误信息放在 JSON 的 `error` 字段——这是为了兼容 DSH 插件的输出校验，勿改成非 2xx。

## 六个工具

| 工具 | 用途 |
|---|---|
| `cloud_drive_status` | 先看哪个 provider 可用（第一次调用前用它探状态） |
| `cloud_drive_list` | 列目录 |
| `cloud_drive_read` | 读文本（二进制只返回占位说明） |
| `cloud_drive_search` | 按名字/路径搜 |
| `cloud_drive_upload` | 传本地文件（要本地绝对路径） |
| `cloud_drive_write` | 写回文本（写前先向用户确认目标路径） |

## 拿 Cookie

- **115**：登录 <https://115.com> → F12 → Network → 点任意 `webapi.115.com` 请求 → 复制整行 `Cookie`，须含 `UID`/`CID`/`SEID`（通常还有 `KID`）。
- **天翼**：登录 <https://cloud.189.cn> → F12 → Network → 点任意 `cloud.189.cn` 请求 → 复制整行 `Cookie`，须含 `SSON`（最关键）。

Cookie 是账号钥匙，只在你自己电脑上操作，别发公开场合。过期就重新登录网页、重新复制。

## 给 Agent 的工作流

1. 先 `cloud_drive_status` 探状态；未配置就如实说明，不编造网盘内容。
2. 用户没指定真实网盘、或想先看效果 → 用 `provider: "demo"`（内置示例树）。
3. `cloud_drive_list` / `cloud_drive_search` 定位文件，把候选路径念给用户确认。
4. `cloud_drive_read` 取回文本；二进制别假装读过。
5. 摘要/润色/翻译/生成 PPT 由 Agent 完成（生成 Office 用 `office` 技能）。
6. 结果用 `cloud_drive_write` 写回，或 `cloud_drive_upload` 上传本地生成的文件；**写回前先确认目标路径**。
7. 返回 `NOT_CONFIGURED` 时，说明该网盘没配地址，给出本文件配置方式，别反复重试。

## 边界与免责

- 不内置任何账号/凭证；Cookie 只在本地服务。
- `demo` 的上传/写回只在会话内存，要明确告诉用户。
- 115 基于 `deadblue/py115`（MIT）逆向 Web API；天翼是逆向私有 API，平台变动可能导致接口失效。
- 天翼没有原地覆盖接口，写回是上传同名文件，可能多出副本。
- 大文件读取上限 1MB，先问用户要不要分段。
- 本技能只做文件访问与文本处理，不构成任何投资/法律/医疗建议。

## 来源

- `deadblue/py115`（MIT）—— 115 Web API 客户端
- `aliyun/oss-python-sdk2`（MIT）—— OSS 直传
- DSH 本地改造与插件封装

纯 Python 3 标准库 + 上述两个依赖；插件是原生 DSH bundle。
