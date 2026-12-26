// 全局引用计数滚动锁：多个浮层并存时不会互相恢复 overflow
let lockCount = 0
let savedOverflow = ''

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
