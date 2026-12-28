import { ref, watch, onUnmounted, toValue } from 'vue'

export function useCountUp(sourceGetter, options = {}) {
  const { duration = 520, decimals = 0 } = options
  const display = ref(0)
  let rafId = 0
  let initialized = false

  function prefersReduced() {
    return typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
  }

  function animateTo(targetVal) {
    if (rafId) { cancelAnimationFrame(rafId); rafId = 0 }
    const target = Number(targetVal)
    const dec = Math.max(0, Number(toValue(decimals)) || 0)
    if (!Number.isFinite(target)) {
      initialized = false
      display.value = 0
      return
    }
    initialized = true
    if (prefersReduced() || duration <= 0) {
      display.value = Number(target.toFixed(dec))
      return
    }
    const startVal = Number(display.value) || 0
    const startTime = performance.now()
    function tick(now) {
      const t = Math.min(1, (now - startTime) / duration)
      const eased = 1 - Math.pow(1 - t, 3)
      display.value = Number((startVal + (target - startVal) * eased).toFixed(dec))
      if (t < 1) rafId = requestAnimationFrame(tick)
      else rafId = 0
    }
    rafId = requestAnimationFrame(tick)
  }

  watch(sourceGetter, (v) => animateTo(v), { immediate: true })
  onUnmounted(() => { if (rafId) cancelAnimationFrame(rafId) })
  return display
}
