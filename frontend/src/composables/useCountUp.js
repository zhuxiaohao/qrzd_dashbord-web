import { ref, watch, onUnmounted, toValue } from 'vue'

export function useCountUp(sourceGetter, options = {}) {
  const { duration = 520, decimals = 0 } = options
  const display = ref(0)
  let hasValidValue = false
  let rafId = 0

  function animateTo(targetVal) {
    if (rafId) { cancelAnimationFrame(rafId); rafId = 0 }
    const target = Number(targetVal)
    const dec = Math.max(0, Number(toValue(decimals)) || 0)
    if (!Number.isFinite(target)) {
      if (!hasValidValue) display.value = 0
      return
    }
    const hadValid = hasValidValue
    hasValidValue = true
    const next = Number(target.toFixed(dec))
    if (hadValid && next === display.value) return
    if (duration <= 0) {
      display.value = next
      return
    }
    const startVal = Number(display.value) || 0
    const startTime = performance.now()
    function tick(now) {
      const t = Math.min(1, (now - startTime) / duration)
      const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t)
      const rounded = Number((startVal + (target - startVal) * eased).toFixed(dec))
      if (rounded !== display.value) display.value = rounded
      if (t < 1) rafId = requestAnimationFrame(tick)
      else rafId = 0
    }
    rafId = requestAnimationFrame(tick)
  }

  watch(sourceGetter, (v) => animateTo(v), { immediate: true })
  onUnmounted(() => { if (rafId) cancelAnimationFrame(rafId) })
  return display
}
