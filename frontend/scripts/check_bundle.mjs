import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'

const LIMIT_GZIP_BYTES = 120 * 1024
const distDir = path.resolve(process.cwd(), 'dist')
const assetsDir = path.join(distDir, 'assets')
const indexHtmlPath = path.join(distDir, 'index.html')

if (!fs.existsSync(indexHtmlPath) || !fs.existsSync(assetsDir)) {
  console.error('[check:bundle] dist/ 不存在，请先执行 npm run build')
  process.exit(1)
}

const indexHtml = fs.readFileSync(indexHtmlPath, 'utf8')
const entryMatch = indexHtml.match(/<script[^>]+src="\/?assets\/([^"]+\.js)"/)
if (!entryMatch) {
  console.error('[check:bundle] 未在 dist/index.html 中找到入口 JS script')
  process.exit(1)
}
const entryName = entryMatch[1]

const files = fs.readdirSync(assetsDir).filter(f => /\.(js|css)$/.test(f)).sort()
let entryGzip = 0
let totalJsGzip = 0
console.log('[check:bundle] 构建产物汇总:')
for (const name of files) {
  const buf = fs.readFileSync(path.join(assetsDir, name))
  const gzip = zlib.gzipSync(buf).length
  if (name.endsWith('.js')) totalJsGzip += gzip
  if (name === entryName) entryGzip = gzip
  const mark = name === entryName ? ' (entry)' : ''
  console.log(`  - ${name}${mark}: ${(buf.length / 1024).toFixed(2)} kB | gzip ${(gzip / 1024).toFixed(2)} kB`)
}
console.log(`[check:bundle] 入口 JS gzip: ${(entryGzip / 1024).toFixed(2)} kB / 上限 ${(LIMIT_GZIP_BYTES / 1024).toFixed(0)} kB`)
console.log(`[check:bundle] 全部 JS gzip 合计: ${(totalJsGzip / 1024).toFixed(2)} kB`)

if (entryGzip > LIMIT_GZIP_BYTES) {
  console.error(`[check:bundle] 失败：入口 JS gzip (${(entryGzip / 1024).toFixed(2)} kB) 超过预算 120 kB`)
  process.exit(1)
}
console.log('[check:bundle] 通过')
