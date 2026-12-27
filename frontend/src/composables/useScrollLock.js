// 全局引用计数滚动锁与浮层 Esc 栈：多个浮层并存时互不干扰，单次 Esc 仅关最上层
let lockCount = 0
let savedOverflow = ''
const escStack = []
let escBound = false

function onGlobalKeydown(e) {
  if (e.key !== 'Escape' || !escStack.length) return
  const top = escStack[escStack.length - 1]
  if (typeof top === 'function') {
    e.stopImmediatePropagation()
    e.stopPropagation()
    top(e)
  }
}

export function registerEscHandler(handler) {
  if (typeof window === 'undefined' || typeof handler !== 'function') return () => {}
  if (!escBound) {
    escBound = true
    window.addEventListener('keydown', onGlobalKeydown)
  }
  escStack.push(handler)
  let removed = false
  return () => {
    if (removed) return
    removed = true
    const idx = escStack.lastIndexOf(handler)
    if (idx >= 0) escStack.splice(idx, 1)
    if (!escStack.length && escBound) {
      escBound = false
      window.removeEventListener('keydown', onGlobalKeydown)
    }
  }
}

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])'
].join(',')

/** 轻量级 Tab 焦点循环工具：容器内焦点到达边界时回到另一端。返回释放函数。 */
export function createFocusTrap(getContainer) {
  if (typeof document === 'undefined') return () => {}
  const resolve = () => (typeof getContainer === 'function' ? getContainer() : getContainer)
  function onKeydown(e) {
    if (e.key !== 'Tab') return
    const container = resolve()
    if (!container || typeof container.querySelectorAll !== 'function') return
    const list = Array.from(container.querySelectorAll(FOCUSABLE_SELECTOR)).filter(el => (
      !el.disabled &&
      el.getAttribute('aria-hidden') !== 'true' &&
      !el.hidden &&
      el.style.display !== 'none'
    ))
    if (!list.length) {
      e.preventDefault()
      return
    }
    const first = list[0]
    const last = list[list.length - 1]
    const active = document.activeElement
    if (!container.contains(active)) {
      e.preventDefault()
      ;(e.shiftKey ? last : first).focus()
    } else if (e.shiftKey && active === first) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && active === last) {
      e.preventDefault()
      first.focus()
    }
  }
  document.addEventListener('keydown', onKeydown, true)
  let released = false
  return () => {
    if (released) return
    released = true
    document.removeEventListener('keydown', onKeydown, true)
  }
}

export function lockBodyScroll() {
  if (typeof document === 'undefined') return () => {}
  if (lockCount === 0) {
    savedOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  }
  lockCount += 1
  let released = false
  return () => {
    if (released) return
    released = true
    lockCount = Math.max(0, lockCount - 1)
    if (lockCount === 0) document.body.style.overflow = savedOverflow
  }
}
