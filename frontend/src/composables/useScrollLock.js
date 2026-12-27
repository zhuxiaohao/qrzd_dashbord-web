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
