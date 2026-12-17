// Provider adapters for the cloud-drive bridge.
//
// `demo` is a self-contained fixture so the full tool flow is testable without
// credentials. `115` and `tianyiyun` talk to an HTTP bridge you host yourself:
// fill `baseUrl` (and optionally `token`) in the plugin config and the tools
// forward to the endpoints documented in README.md. No credentials are baked
// into this package.

const PRESETS = {
  demo: { name: '演示网盘（内置示例文件）' },
  '115': { name: '115 网盘' },
  tianyiyun: { name: '天翼云盘' },
}


const ALIASES = {
  '115pan': '115',
  '115网盘': '115',
  ctyun: 'tianyiyun',
  天翼云盘: 'tianyiyun',
  天翼云: 'tianyiyun',
}

export function providers() {
  return Object.entries(PRESETS).map(([id, preset]) => ({ id, name: preset.name }))
}

function normalizeProvider(provider) {
  const raw = String(provider ?? '').trim()
  const key = ALIASES[raw] ?? raw.toLowerCase()
  if (!PRESETS[key]) {
    throw new Error(`未知网盘 provider: ${provider}；可用值：${Object.keys(PRESETS).join(' / ')}`)
  }
  return key
}

// ---------------------------------------------------------------- demo fixture

const DEMO_TREE = [
  { name: '年度报告.docx', path: '/年度报告.docx', type: 'file', size: 245760, modified: '2026-12-10' },
  { name: '项目计划.md', path: '/项目计划.md', type: 'file', size: 8192, modified: '2026-12-12' },
  { name: '财务数据.xlsx', path: '/财务数据.xlsx', type: 'file', size: 153600, modified: '2026-12-15' },
  { name: '资料', path: '/资料', type: 'directory', size: 0, modified: '2026-12-16' },
  { name: '会议纪要.md', path: '/资料/会议纪要.md', type: 'file', size: 4096, modified: '2026-12-16' },
  { name: '产品说明.pdf', path: '/资料/产品说明.pdf', type: 'file', size: 524288, modified: '2026-12-14' },
]

const DEMO_CONTENT = {
  '/项目计划.md': '# 项目计划（演示）\n\n这是演示网盘里的示例文件，用于验证读取流程。\n\n## 里程碑\n- 完成需求确认\n- 接入真实网盘凭证\n- 上线文档处理流程\n',
  '/资料/会议纪要.md': '# 会议纪要（演示）\n\n日期：2026-12-16\n\n- 确认接入 115 与天翼云盘\n- 凭证先留占位\n',
}

const demoState = { uploads: [], writes: {} }

const demoAdapter = {
  mode: 'demo',
  async list(path = '/') {
    const prefix = path === '/' ? '/' : path.replace(/\/$/, '') + '/'
    const depth = prefix === '/' ? 0 : prefix.split('/').filter(Boolean).length
    const entries = DEMO_TREE.filter((entry) => {
      if (!entry.path.startsWith(prefix) && entry.path !== path) return false
      const rest = entry.path.slice(prefix.length)
      return rest.length > 0 && !rest.includes('/')
    }).map((entry) => ({ ...entry }))
    for (const [remotePath, content] of Object.entries(demoState.writes)) {
      const parent = remotePath.slice(0, remotePath.lastIndexOf('/')) || '/'
      if (parent === path && !entries.some((e) => e.path === remotePath)) {
        entries.push({ name: remotePath.split('/').pop(), path: remotePath, type: 'file', size: Buffer.byteLength(content), modified: new Date().toISOString().slice(0, 10) })
      }
    }
    for (const item of demoState.uploads) {
      const parent = item.remotePath.slice(0, item.remotePath.lastIndexOf('/')) || '/'
      if (parent === path && !entries.some((e) => e.path === item.remotePath)) entries.push({ ...item.entry })
    }
    return { provider: 'demo', path, entries, depth }
  },
  async read(path) {
    const written = demoState.writes[path]
    if (written !== undefined) return { provider: 'demo', path, mimeType: 'text/plain', content: written, truncated: false }
    const uploaded = demoState.uploads.find((item) => item.remotePath === path)
    if (uploaded) return { provider: 'demo', path, mimeType: uploaded.entry.mimeType ?? 'application/octet-stream', content: '[二进制文件，演示模式不返回内容]', truncated: false }
    if (!DEMO_TREE.some((e) => e.path === path && e.type === 'file')) throw new Error(`文件不存在: ${path}`)
    const content = DEMO_CONTENT[path] ?? `[演示文件内容占位：${path}]`
    return { provider: 'demo', path, mimeType: 'text/plain', content, truncated: false }
  },
  async search(query, path = '/', limit = 20) {
    const q = String(query).toLowerCase()
    const results = DEMO_TREE.filter((e) => e.type === 'file' && (e.name.toLowerCase().includes(q) || e.path.toLowerCase().includes(q)))
      .slice(0, limit).map((e) => ({ ...e }))
    return { provider: 'demo', query, path, results }
  },
  async upload(localPath, remotePath) {
    const name = remotePath.split('/').pop()
    const entry = { name, path: remotePath, type: 'file', size: 0, modified: new Date().toISOString().slice(0, 10) }
    demoState.uploads.push({ localPath, remotePath, entry })
    return { provider: 'demo', remotePath, ok: true, message: '演示模式：已登记上传记录（未真正写入远端）' }
  },
  async write(path, content) {
    demoState.writes[path] = content
    return { provider: 'demo', path, ok: true, message: '演示模式：已写入会话内模拟文件' }
  },
}

// ------------------------------------------------------------- HTTP bridge

function bridgeConfig(pluginConfig, key) {
  const cfg = pluginConfig?.providers?.[key]
  if (!cfg?.baseUrl) {
    throw new Error(
      `NOT_CONFIGURED: ${PRESETS[key].name} 尚未配置。请在插件配置的 providers.${key}.baseUrl 填入你的桥接服务地址（可选 token）；当前凭证仅留占位，未内置任何真实网盘账号。`
    )
  }
  return cfg
}

async function bridgeJson(cfg, endpoint, params = {}) {
  const base = String(cfg.baseUrl).replace(/\/$/, '')
  const url = new URL(base + endpoint)
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null) url.searchParams.set(k, String(v))
  }
  const headers = {}
  if (cfg.token) headers.Authorization = `Bearer ${cfg.token}`
  const res = await fetch(url, { method: 'GET', headers })
  const text = await res.text()
  if (!res.ok) throw new Error(`桥接服务 ${res.status}: ${text.slice(0, 300)}`)
  try { return JSON.parse(text) } catch { throw new Error(`桥接服务返回的不是 JSON: ${text.slice(0, 200)}`) }
}

async function bridgeWrite(cfg, endpoint, payload, method = 'PUT') {
  const base = String(cfg.baseUrl).replace(/\/$/, '')
  const headers = {}
  if (cfg.token) headers.Authorization = `Bearer ${cfg.token}`
  headers['Content-Type'] = 'application/json'
  const res = await fetch(base + endpoint, { method, headers, body: JSON.stringify(payload) })
  const text = await res.text()
  if (!res.ok) throw new Error(`桥接服务 ${res.status}: ${text.slice(0, 300)}`)
  try { return JSON.parse(text) } catch { return { ok: true, message: text.slice(0, 200) } }
}

function makeBridgeAdapter(key, cfg) {
  return {
    mode: 'bridge',
    async list(path = '/') { return bridgeJson(cfg, '/list', { path }) },
    async read(path) { return bridgeJson(cfg, '/read', { path }) },
    async search(query, path = '/', limit = 20) { return bridgeJson(cfg, '/search', { q: query, path, limit }) },
    async upload(localPath, remotePath) { return bridgeWrite(cfg, '/upload', { localPath, remotePath }, 'POST') },
    async write(path, content) { return bridgeWrite(cfg, '/write', { path, content }, 'PUT') },
  }
}

export async function getAdapter(provider, pluginConfig) {
  const key = normalizeProvider(provider)
  if (key === 'demo') return demoAdapter
  return makeBridgeAdapter(key, bridgeConfig(pluginConfig, key))
}

export function statusOf(pluginConfig) {
  return providers().map(({ id, name }) => {
    const cfg = pluginConfig?.providers?.[id]
    const configured = id === 'demo' || Boolean(cfg?.baseUrl)
    return {
      id,
      name,
      configured,
      mode: id === 'demo' ? 'demo' : configured ? 'bridge' : 'not-configured',
      message: configured
        ? (id === 'demo' ? '内置演示文件，可直接试用' : `桥接地址：${cfg.baseUrl}`)
        : '未配置：请在 providers.' + id + '.baseUrl 填入桥接服务地址；凭证仅留占位',
    }
  })
}
