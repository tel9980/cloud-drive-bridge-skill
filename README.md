# cloud-drive-bridge-skill

把 115 / 天翼云盘接进 DSH 对话：列目录、读文档、搜索、上传、写回，Cookie 只留本机。

- **技能说明 / 完整安装**：[skills/cloud-drive-bridge/SKILL.md](skills/cloud-drive-bridge/SKILL.md)
- **桥接协议（端点）**：[docs/DETAIL.md](docs/DETAIL.md)
- **小白配置指引**：[docs/小白版.md](docs/小白版.md)

## 一句话结构

```
DSH 对话  ──cloud_drive_* 工具──>  插件 bundle（根目录 index.js）
                                      │ HTTP
                                      ▼
                              桥接服务 scripts/bridge_server.py
                                      │ py115 / oss2（本地 vendor）
                                      ▼
                                  115 / 天翼云盘
```

## 快速开始

```bash
git clone https://github.com/tel9980/cloud-drive-bridge-skill.git ~/.dsh/skills/cloud-drive-bridge
cd ~/.dsh/skills/cloud-drive-bridge
bash scripts/install_deps.sh                 # 真实网盘才需要，demo 可跳过
cp config.example.json config.json           # 填 Cookie；demo 留默认即可
python3 scripts/bridge_server.py             # 起服务，保持开着
```

然后在 DSH 里安装 bundle：`plugin_manager({ action: 'install_bundle', target: '~/.dsh/skills/cloud-drive-bridge' })`，并把 `cordis.patch.yml` 里的 `customSkillDirs` 改成实际绝对路径。

## 组件

| 部分 | 文件 | 说明 |
|---|---|---|
| 插件清单 | `package.json` | DSH bundle 定义 |
| 工具入口 | `index.js` | 6 个 `cloud_drive_*` 工具 |
| 适配器 | `lib/adapters.js` | demo 内存树 + HTTP 桥接 |
| 桥接服务 | `scripts/bridge_server.py` | 5 端点 + `/health` |
| provider | `scripts/providers.py` | demo / 115 / 天翼实现 |
| 依赖安装 | `scripts/install_deps.sh` | 现场生成 `scripts/vendor/`（不进 git） |
| 配置样例 | `config.example.json` | 复制成 `config.json` 再填 |

## 安全

- 仓库**不含任何真实 Cookie / token**；`config.json` 已 gitignore。
- Cookie 只存在你本机的桥接服务，不发给模型，不写进对话。
- 桥接服务默认只监听 `127.0.0.1`。要改公网监听请自行评估风险并设置 `token`。

## 许可与来源

本机 DSH 改造与插件封装。依赖：deadblue/py115（MIT）、aliyun/oss-python-sdk2（MIT）。详见 SKILL.md「来源」。
