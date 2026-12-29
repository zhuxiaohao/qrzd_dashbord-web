// 剪贴板写入工具：优先 Clipboard API，非 HTTPS 内网 IP 自动降级至 execCommand
export async function copyToClipboard(text) {
  const s = String(text ?? '')
  if (!s) return false
  if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(s)
      return true
    } catch (_) {
      // 降级到 textarea + execCommand
    }
  }
  if (typeof document === 'undefined') return false
  const ta = document.createElement('textarea')
  ta.value = s
  ta.setAttribute('readonly', '')
  ta.style.position = 'fixed'
  ta.style.left = '-9999px'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  let ok = false
  try { ok = document.execCommand('copy') } catch (_) { ok = false }
  ta.remove()
  return ok
}
