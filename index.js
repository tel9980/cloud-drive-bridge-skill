import { defineTool } from '@deepseek-ai/dsh-tools'
import { getAdapter, providers, statusOf } from './lib/adapters.js'

export const name = 'cloud-drive-bridge'
export const inject = ['tools']

const renderJson = (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }]

function toolResult(value) {
  return { ...value }
}

function fail(error) {
  const message = error instanceof Error ? error.message : String(error)
  return { ok: false, error: message }
}

export function apply(ctx, config = {}) {
  const providerParam = {
    type: 'string',
    required: true,
    description: '网盘标识：demo（内置演示）、115、tianyiyun。也接受 115网盘 / 天翼云盘。',
  }

  ctx.tools.register(defineTool({
    name: 'cloud_drive_status',
    host: 'independent',
    description: '查看各网盘（demo / 115 / tianyiyun）的配置状态与接入模式。在第一次列文件或读文件前调用，确认哪个网盘可用；凭证未配置时会明确提示。',
    parameters: {},
    output: {
      schema: {
        type: 'object',
        additionalProperties: true,
        properties: {
          providers: {
            type: 'array',
            required: true,
            description: '每个网盘的 id、名称、是否已配置、接入模式与提示。',
            items: {
              type: 'object',
              additionalProperties: true,
              properties: {
                id: { type: 'string', required: true },
                name: { type: 'string', required: true },
                configured: { type: 'boolean', required: true },
                mode: { type: 'string', required: true },
                message: { type: 'string', required: true },
              },
            },
          },
        },
      },
      render: renderJson,
    },
    async execute() {
      return toolResult({ providers: statusOf(config) })
    },
  }))

  ctx.tools.register(defineTool({
    name: 'cloud_drive_list',
    host: 'independent',
    description: '列出网盘某个目录下的文件与子目录（名称、路径、类型、大小、修改时间）。用于定位用户要处理的文档；path 省略时列根目录。输出有界。',
    parameters: {
      provider: providerParam,
      path: { type: 'string', description: '目录路径，默认 /。' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: true,
        properties: {
          entries: { type: 'array', required: true, description: '目录条目列表。', items: { type: 'object', additionalProperties: true } },
          path: { type: 'string' },
          provider: { type: 'string' },
          error: { type: 'string' },
        },
      },
      render: renderJson,
    },
    async execute(args) {
      try {
        const adapter = await getAdapter(args.provider, config)
        return toolResult(await adapter.list(args.path ?? '/'))
      } catch (error) { return fail(error) }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'cloud_drive_read',
    host: 'independent',
    description: '读取网盘中一个文件的文本内容，返回内容与是否被截断。用于摘要、润色、翻译等文档处理；二进制文件只返回占位说明。',
    parameters: {
      provider: providerParam,
      path: { type: 'string', required: true, description: '要读取的文件路径。' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: true,
        properties: {
          content: { type: 'string' },
          path: { type: 'string' },
          mimeType: { type: 'string' },
          truncated: { type: 'boolean' },
          error: { type: 'string' },
        },
      },
      render: renderJson,
    },
    async execute(args) {
      try {
        const adapter = await getAdapter(args.provider, config)
        return toolResult(await adapter.read(args.path))
      } catch (error) { return fail(error) }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'cloud_drive_search',
    host: 'independent',
    description: '按文件名或路径在网盘中搜索文件，返回有限条匹配结果。当用户说「找找网盘里的 XX」时使用。',
    parameters: {
      provider: providerParam,
      query: { type: 'string', required: true, description: '搜索关键词。' },
      path: { type: 'string', description: '限定搜索目录，默认根目录。' },
      limit: { type: 'number', description: '最多返回条数，默认 20。' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: true,
        properties: {
          results: { type: 'array', required: true, items: { type: 'object', additionalProperties: true } },
          query: { type: 'string' },
          error: { type: 'string' },
        },
      },
      render: renderJson,
    },
    async execute(args) {
      try {
        const adapter = await getAdapter(args.provider, config)
        return toolResult(await adapter.search(args.query, args.path ?? '/', args.limit ?? 20))
      } catch (error) { return fail(error) }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'cloud_drive_upload',
    host: 'independent',
    description: '把本地文件上传到网盘指定路径。需要用户提供本地绝对路径与目标网盘路径；演示模式只登记记录，不真正上传。',
    parameters: {
      provider: providerParam,
      localPath: { type: 'string', required: true, description: '本地文件的绝对路径。' },
      remotePath: { type: 'string', required: true, description: '网盘中的目标路径。' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: true,
        properties: {
          ok: { type: 'boolean' },
          remotePath: { type: 'string' },
          message: { type: 'string' },
          error: { type: 'string' },
        },
      },
      render: renderJson,
    },
    async execute(args) {
      try {
        const adapter = await getAdapter(args.provider, config)
        return toolResult(await adapter.upload(args.localPath, args.remotePath))
      } catch (error) { return fail(error) }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'cloud_drive_write',
    host: 'independent',
    description: '把文本内容写入网盘文件（新建或覆盖）。用于把润色/翻译后的文档写回网盘；写回前应先向用户确认目标路径。',
    parameters: {
      provider: providerParam,
      path: { type: 'string', required: true, description: '目标文件路径。' },
      content: { type: 'string', required: true, description: '要写入的文本内容。' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: true,
        properties: {
          ok: { type: 'boolean' },
          path: { type: 'string' },
          message: { type: 'string' },
          error: { type: 'string' },
        },
      },
      render: renderJson,
    },
    async execute(args) {
      try {
        const adapter = await getAdapter(args.provider, config)
        return toolResult(await adapter.write(args.path, args.content))
      } catch (error) { return fail(error) }
    },
  }))
}
