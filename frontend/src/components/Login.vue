<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { login } = useStore()
const username = ref('')
const password = ref('')
const showPwd = ref(false)
const submitting = ref(false)
const localError = ref('')
const dateText = ref('')
const timeText = ref('')
const activeIdx = ref(0)
const showcaseHovered = ref(false)
const beamAngle = ref(-135)
const canvasRef = ref(null)
const dockRef = ref(null)
const usernameInputRef = ref(null)

let clockTimer = null
let rotateTimer = null
let rafId = 0
let cleanupCanvas = null

const ORBIT_MODULES = [
  {
    key: 'business',
    label: '经营分析',
    short: '营',
    icon: 'chart',
    tone: 'cyan',
    accentHex: '#38BDF8',
    angleDeg: -135,
    slotClass: 'orbit-node--tl',
    tag: '趋势与对比',
    capability: 'GMV · 订单 · 学期 · 年度同比',
    detail: '汇聚征订日、月、年全链路销售趋势与同环比波动，辅助精准把握征订季节奏。'
  },
  {
    key: 'product',
    label: '商品与自研',
    short: '品',
    icon: 'book',
    tone: 'green',
    accentHex: '#34D399',
    angleDeg: -45,
    slotClass: 'orbit-node--tr',
    tag: '刊物与退款',
    capability: '套餐排行 · 出版社 · 自研杂志',
    detail: '直击畅销套餐、杂志销量、年级分布与退款排行，秒级快照支撑选品复盘。'
  },
  {
    key: 'retention',
    label: '续订与转化',
    short: '转',
    icon: 'refresh',
    tone: 'purple',
    accentHex: '#A78BFA',
    angleDeg: 135,
    slotClass: 'orbit-node--bl',
    tag: '留存与漏斗',
    capability: '期满续订 · 支付漏斗 · RFM 分层',
    detail: '追踪订阅期满续订时效、未支付订单挽回与用户分层留存，沉淀运营跟进闭环。'
  },
  {
    key: 'finance',
    label: '财务对账',
    short: '账',
    icon: 'receipt',
    tone: 'orange',
    accentHex: '#FB923C',
    angleDeg: 45,
    slotClass: 'orbit-node--br',
    tag: '双渠道导出',
    capability: '农行 · 连连 · 税局报送模板',
    detail: '按商户自动核算交易金额与 1% 平台服务费，一键生成报税与财务对账文件。'
  }
]

const SUMMARY_BULLETS = ['19 个业务分析与报表视图', '农行 · 连连双渠道对账', '每日同步最新数据，核心指标即时呈现']
const activeModule = computed(() => ORBIT_MODULES[activeIdx.value] || ORBIT_MODULES[0])

/** 选择星环聚焦模块，并按最短圆弧路径旋转雷达扇束 */
function selectModule(idx) {
  activeIdx.value = idx
  const target = ORBIT_MODULES[idx]?.angleDeg ?? -135
  let delta = ((((target - beamAngle.value) % 360) + 540) % 360) - 180
  if (delta === -180) delta = 180
  beamAngle.value += delta
}

/** tablist 方向键 / Home / End 循环切换模块并同步焦点 */
function onModuleTabsKeydown(e) {
  const n = ORBIT_MODULES.length
  let next = null
  if (e.key === 'ArrowLeft') next = (activeIdx.value + n - 1) % n
  else if (e.key === 'ArrowRight') next = (activeIdx.value + 1) % n
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = n - 1
  if (next === null) return
  e.preventDefault()
  selectModule(next)
  const tabs = e.currentTarget?.querySelectorAll('[role="tab"]')
  if (tabs && tabs[next]) tabs[next].focus()
}

/** 更新左侧实时日期与时钟 */
function updateClock() {
  const d = new Date()
  const p = n => String(n).padStart(2, '0')
  dateText.value = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
  timeText.value = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

/** 直接更新 CSS 变量驱动认证舱鼠标聚光 */
function onDockMouseMove(e) {
  const el = dockRef.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  el.style.setProperty('--spot-x', `${e.clientX - rect.left}px`)
  el.style.setProperty('--spot-y', `${e.clientY - rect.top}px`)
}

/** 启动星轨粒子背景画布 */
function initStarfield() {
  const canvas = canvasRef.value
  if (!canvas || typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent)) return
  let ctx = null
  try {
    ctx = canvas.getContext('2d')
  } catch {
    return
  }
  if (!ctx) return

  const reduced = false
  const palette = ['#60A5FA', '#38BDF8', '#34D399', '#A78BFA', '#FB923C']
  const hexToRgba = (hex, alpha) => {
    const clean = hex.replace('#', '')
    const r = parseInt(clean.slice(0, 2), 16)
    const g = parseInt(clean.slice(2, 4), 16)
    const b = parseInt(clean.slice(4, 6), 16)
    return `rgba(${r}, ${g}, ${b}, ${alpha})`
  }
  const createRand = (seed) => {
    let s = seed
    return () => {
      s = (s * 1664525 + 1013904223) % 4294967296
      return s / 4294967296
    }
  }

  let width = window.innerWidth || 1440
  let height = window.innerHeight || 900
  let running = true
  let nodes = []
  let pulses = []
  const pointer = { x: -9999, y: -9999, active: false }

  const seedScene = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    width = window.innerWidth || 1440
    height = window.innerHeight || 900
    canvas.width = Math.floor(width * dpr)
    canvas.height = Math.floor(height * dpr)
    canvas.style.width = `${width}px`
    canvas.style.height = `${height}px`
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    const count = width < 768 ? 24 : width < 1200 ? 40 : 56
    const rand = createRand(20261226)
    nodes = Array.from({ length: count }, (_, idx) => {
      const angle = rand() * Math.PI * 2
      const vel = 0.14 + rand() * 0.26
      return {
        x: rand() * width,
        y: rand() * height,
        vx: Math.cos(angle) * vel,
        vy: Math.sin(angle) * vel,
        r: 1.3 + rand() * 1.8,
        color: palette[idx % palette.length],
        phase: rand() * Math.PI * 2,
        speed: 0.012 + rand() * 0.016
      }
    })
    pulses = []
  }

  const drawFrame = (time) => {
    ctx.clearRect(0, 0, width, height)
    const linkDist = width < 768 ? 118 : 162
    const pointerDist = 210
    const accent = activeModule.value.accentHex || '#60A5FA'

    if (!reduced) {
      for (const n of nodes) {
        n.x += n.vx
        n.y += n.vy
        n.phase += n.speed
        if (n.x < -24) n.x = width + 24
        else if (n.x > width + 24) n.x = -24
        if (n.y < -24) n.y = height + 24
        else if (n.y > height + 24) n.y = -24
        if (pointer.active) {
          const dx = pointer.x - n.x
          const dy = pointer.y - n.y
          const d2 = dx * dx + dy * dy
          if (d2 > 400 && d2 < pointerDist * pointerDist) {
            const d = Math.sqrt(d2)
            const pull = (1 - d / pointerDist) * 0.016
            n.x += (dx / d) * pull * 8
            n.y += (dy / d) * pull * 8
          }
        }
      }
    }

    const pairs = []
    ctx.lineWidth = 1
    for (let i = 0; i < nodes.length; i += 1) {
      const a = nodes[i]
      for (let j = i + 1; j < nodes.length; j += 1) {
        const b = nodes[j]
        const dx = a.x - b.x
        const dy = a.y - b.y
        const d2 = dx * dx + dy * dy
        if (d2 < linkDist * linkDist) {
          const ratio = 1 - Math.sqrt(d2) / linkDist
          ctx.strokeStyle = hexToRgba('#60A5FA', ratio * 0.16)
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(b.x, b.y)
          ctx.stroke()
          if (ratio > 0.32 && pairs.length < 28) pairs.push([i, j])
        }
      }
    }

    if (pointer.active) {
      for (const n of nodes) {
        const dx = pointer.x - n.x
        const dy = pointer.y - n.y
        const d2 = dx * dx + dy * dy
        if (d2 < pointerDist * pointerDist) {
          const ratio = 1 - Math.sqrt(d2) / pointerDist
          ctx.strokeStyle = hexToRgba(accent, ratio * 0.34)
          ctx.lineWidth = 1.15
          ctx.beginPath()
          ctx.moveTo(n.x, n.y)
          ctx.lineTo(pointer.x, pointer.y)
          ctx.stroke()
        }
      }
    }

    if (!reduced && pairs.length > 0) {
      const maxPulses = width < 768 ? 4 : 9
      if (pulses.length < maxPulses && Math.floor(time / 120) % 2 === 0) {
        const pair = pairs[Math.floor((time * 0.07 + pulses.length * 7) % pairs.length)]
        if (pair) pulses.push({ a: pair[0], b: pair[1], t: 0, s: 0.011 + (pulses.length % 3) * 0.004 })
      }
      for (let i = pulses.length - 1; i >= 0; i -= 1) {
        const p = pulses[i]
        p.t += p.s
        const a = nodes[p.a]
        const b = nodes[p.b]
        if (!a || !b || p.t >= 1) {
          pulses.splice(i, 1)
          continue
        }
        const px = a.x + (b.x - a.x) * p.t
        const py = a.y + (b.y - a.y) * p.t
        const g = ctx.createRadialGradient(px, py, 0, px, py, 10)
        g.addColorStop(0, hexToRgba(accent, 0.9))
        g.addColorStop(1, hexToRgba(accent, 0))
        ctx.fillStyle = g
        ctx.beginPath()
        ctx.arc(px, py, 10, 0, Math.PI * 2)
        ctx.fill()
      }
    }

    for (const n of nodes) {
      const pulse = reduced ? 0.72 : 0.48 + 0.42 * Math.sin(n.phase)
      const halo = ctx.createRadialGradient(n.x, n.y, 0, n.x, n.y, n.r * 4.2)
      halo.addColorStop(0, hexToRgba(n.color, 0.34 * pulse))
      halo.addColorStop(1, hexToRgba(n.color, 0))
      ctx.fillStyle = halo
      ctx.beginPath()
      ctx.arc(n.x, n.y, n.r * 4.2, 0, Math.PI * 2)
      ctx.fill()
      ctx.fillStyle = hexToRgba(n.color, 0.88)
      ctx.beginPath()
      ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2)
      ctx.fill()
    }
  }

  const tick = (time) => {
    if (!running) return
    if (document.visibilityState !== 'hidden') drawFrame(time)
    rafId = window.requestAnimationFrame(tick)
  }
  const onMove = (e) => { pointer.x = e.clientX; pointer.y = e.clientY; pointer.active = true }
  const onLeave = () => { pointer.active = false }
  const onResize = () => { seedScene(); if (reduced) drawFrame(0) }

  seedScene()
  if (reduced) drawFrame(0)
  else rafId = window.requestAnimationFrame(tick)

  window.addEventListener('resize', onResize)
  window.addEventListener('mousemove', onMove, { passive: true })
  window.addEventListener('mouseleave', onLeave)
  cleanupCanvas = () => {
    running = false
    if (rafId) window.cancelAnimationFrame(rafId)
    window.removeEventListener('resize', onResize)
    window.removeEventListener('mousemove', onMove)
    window.removeEventListener('mouseleave', onLeave)
  }
}

/** 计算星环四象限锚点坐标 */
function anchorPos(angleDeg) {
  const rad = (angleDeg * Math.PI) / 180
  return { cx: 210 + Math.cos(rad) * 142, cy: 210 + Math.sin(rad) * 142 }
}

/** 提交账号密码登录 */
async function onSubmit() {
  if (submitting.value) return
  localError.value = ''
  if (!username.value.trim() || !password.value) {
    localError.value = '请输入账号和密码'
    return
  }
  submitting.value = true
  try {
    await login(username.value.trim(), password.value)
  } catch (e) {
    localError.value = e.message || '登录失败'
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  updateClock()
  clockTimer = window.setInterval(updateClock, 1000)
  const reduced = false
  if (!reduced) {
    rotateTimer = window.setInterval(() => {
      if (document.visibilityState === 'hidden' || showcaseHovered.value) return
      selectModule((activeIdx.value + 1) % ORBIT_MODULES.length)
    }, 4800)
  }
  initStarfield()
  if (typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(min-width: 1024px)').matches) {
    usernameInputRef.value?.focus()
  }
})

onUnmounted(() => {
  if (clockTimer) clearInterval(clockTimer)
  if (rotateTimer) clearInterval(rotateTimer)
  if (cleanupCanvas) cleanupCanvas()
})
</script>

<template>
  <main class="login-gateway" :data-tone="activeModule.tone">
    <div class="login-gateway__aurora" aria-hidden="true"></div>
    <div class="login-gateway__grid" aria-hidden="true"></div>
    <canvas ref="canvasRef" class="login-starfield" aria-hidden="true"></canvas>

    <div class="login-stage">
      <section
        class="login-showcase"
        aria-label="征订运营数据中心核心能力预览"
        @mouseenter="showcaseHovered = true"
        @mouseleave="showcaseHovered = false"
      >
        <div class="login-showcase__top">
          <div class="login-brand-mark">
            <span class="login-brand-mark__emblem" aria-hidden="true">
              <Icon name="chart" :size="19" />
            </span>
            <span class="login-brand-mark__badge">
              <span class="login-live-pulse" aria-hidden="true"></span>
              <span>全盘数据中枢 · 实时监测</span>
            </span>
          </div>

          <div class="login-telemetry-clock" aria-hidden="true">
            <span class="login-telemetry-clock__date">{{ dateText }}</span>
            <span class="login-telemetry-clock__time mono">{{ timeText }}</span>
          </div>
        </div>

        <div class="login-hero-copy">
          <h1 class="login-hero-copy__title">征订运营数据中心</h1>
          <p class="login-hero-copy__desc">
            汇聚经营分析、商品刊物、续订转化及双渠道财务对账，辅助全链路精细化运营
          </p>
        </div>

        <div class="login-orbital-stage">
          <div class="login-orbital-ring" :style="{ '--beam-angle': `${beamAngle}deg` }">
            <svg class="login-orbital-svg" viewBox="0 0 420 420" fill="none" aria-hidden="true" focusable="false">
              <defs>
                <radialGradient id="qrzdCoreGlow" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" :stop-color="activeModule.accentHex" stop-opacity="0.28" />
                  <stop offset="55%" :stop-color="activeModule.accentHex" stop-opacity="0.06" />
                  <stop offset="100%" :stop-color="activeModule.accentHex" stop-opacity="0" />
                </radialGradient>
                <linearGradient id="qrzdBeamGrad" x1="50%" y1="50%" x2="100%" y2="50%">
                  <stop offset="0%" :stop-color="activeModule.accentHex" stop-opacity="0.34" />
                  <stop offset="100%" :stop-color="activeModule.accentHex" stop-opacity="0" />
                </linearGradient>
              </defs>

              <circle cx="210" cy="210" r="176" fill="url(#qrzdCoreGlow)" />
              <circle cx="210" cy="210" r="184" class="login-svg-ring login-svg-ring--outer" />
              <circle cx="210" cy="210" r="142" class="login-svg-ring login-svg-ring--mid" />
              <circle cx="210" cy="210" r="96" class="login-svg-ring login-svg-ring--inner" />
              <line x1="210" y1="20" x2="210" y2="400" class="login-svg-axis" />
              <line x1="20" y1="210" x2="400" y2="210" class="login-svg-axis" />
              <line x1="76" y1="76" x2="344" y2="344" class="login-svg-axis login-svg-axis--diag" />
              <line x1="344" y1="76" x2="76" y2="344" class="login-svg-axis login-svg-axis--diag" />

              <g class="login-svg-spin-cw">
                <circle cx="210" cy="210" r="168" class="login-svg-dash-arc" stroke-dasharray="24 14 6 14" />
                <circle cx="210" cy="42" r="3" fill="#38BDF8" opacity="0.85" />
                <circle cx="378" cy="210" r="2.5" fill="#34D399" opacity="0.85" />
                <circle cx="210" cy="378" r="3" fill="#A78BFA" opacity="0.85" />
                <circle cx="42" cy="210" r="2.5" fill="#FB923C" opacity="0.85" />
              </g>

              <g class="login-svg-spin-ccw">
                <circle cx="210" cy="210" r="118" class="login-svg-inner-arc" stroke-dasharray="46 32 12 32" />
              </g>

              <g class="login-svg-beam">
                <path d="M210 210 L358 148 A160 160 0 0 1 358 272 Z" fill="url(#qrzdBeamGrad)" />
                <line x1="210" y1="210" x2="364" y2="210" :stroke="activeModule.accentHex" stroke-width="1.6" stroke-opacity="0.85" />
                <circle cx="352" cy="210" r="4" :fill="activeModule.accentHex" />
              </g>

              <g v-for="(item, idx) in ORBIT_MODULES" :key="item.key">
                <circle
                  v-if="idx === activeIdx"
                  :cx="anchorPos(item.angleDeg).cx"
                  :cy="anchorPos(item.angleDeg).cy"
                  r="11"
                  fill="none"
                  :stroke="item.accentHex"
                  stroke-width="1.4"
                  stroke-opacity="0.55"
                />
                <circle
                  :cx="anchorPos(item.angleDeg).cx"
                  :cy="anchorPos(item.angleDeg).cy"
                  :r="idx === activeIdx ? 5.2 : 3.6"
                  :fill="item.accentHex"
                  :opacity="idx === activeIdx ? 1 : 0.62"
                />
              </g>

              <circle cx="210" cy="210" r="64" class="login-svg-pulse-ring" :stroke="activeModule.accentHex" />
              <circle cx="210" cy="210" r="52" class="login-svg-core-bezel" :stroke="activeModule.accentHex" />
            </svg>

            <div class="login-orbital-core" aria-live="polite">
              <span class="login-orbital-core__glyph">{{ activeModule.short }}</span>
              <span class="login-orbital-core__caption">征订数据核</span>
            </div>

            <button
              v-for="(item, idx) in ORBIT_MODULES"
              :key="item.key"
              type="button"
              :data-tone="item.tone"
              class="login-orbit-node"
              :class="[item.slotClass, { 'login-orbit-node--active': idx === activeIdx }]"
              :aria-pressed="idx === activeIdx"
              @click="selectModule(idx)"
              @mouseenter="selectModule(idx)"
            >
              <span class="login-orbit-node__icon" aria-hidden="true">
                <Icon :name="item.icon" :size="15" />
              </span>
              <span class="login-orbit-node__meta">
                <span class="login-orbit-node__label">{{ item.label }}</span>
                <span class="login-orbit-node__tag">{{ item.tag }}</span>
              </span>
            </button>
          </div>
        </div>

        <div class="login-telemetry-deck">
          <div class="login-module-pills" role="tablist" aria-label="核心业务模块预览" @keydown="onModuleTabsKeydown">
            <button
              v-for="(item, idx) in ORBIT_MODULES"
              :key="item.key"
              type="button"
              role="tab"
              :tabindex="idx === activeIdx ? 0 : -1"
              :aria-selected="idx === activeIdx"
              :data-tone="item.tone"
              class="login-module-pill"
              :class="{ 'login-module-pill--active': idx === activeIdx }"
              @click="selectModule(idx)"
            >
              <span class="login-module-pill__dot" aria-hidden="true"></span>
              <span>{{ item.label }}</span>
            </button>
          </div>

          <div class="login-telemetry-readout">
            <div class="login-telemetry-readout__head">
              <span class="login-telemetry-readout__name">{{ activeModule.label }}</span>
              <span class="login-telemetry-readout__cap">{{ activeModule.capability }}</span>
            </div>
            <p class="login-telemetry-readout__desc">{{ activeModule.detail }}</p>
          </div>

          <div class="login-arch-strip" aria-label="平台核心能力摘要">
            <span v-for="text in SUMMARY_BULLETS" :key="text" class="login-arch-strip__item">
              <span class="login-arch-strip__dot" aria-hidden="true"></span>
              {{ text }}
            </span>
          </div>
        </div>
      </section>

      <div class="login-dock-wrap">
        <div ref="dockRef" class="login-dock glass-card" @mousemove="onDockMouseMove">
          <div class="login-dock__spotlight" aria-hidden="true"></div>

          <div class="login-dock__header card-head">
            <div class="login-dock__heading">
              <span class="login-dock__shield" aria-hidden="true">
                <Icon name="shield" :size="19" />
              </span>
              <div>
                <h2 class="login-dock__title">身份认证</h2>
                <p class="login-dock__sub">请使用独立运营看板账号登录</p>
              </div>
            </div>
            <span class="login-dock__portal-pill">内部管理</span>
          </div>

          <form class="glass-form" @submit.prevent="onSubmit">
            <div class="g-field">
              <label for="login-username"><span class="req">*</span> 账号</label>
              <div class="g-input-wrap">
                <Icon name="user" :size="15" />
                <input
                  ref="usernameInputRef"
                  id="login-username"
                  v-model="username"
                  type="text"
                  placeholder="请输入登录账号"
                  autocomplete="username"
                />
              </div>
            </div>

            <div class="g-field">
              <label for="login-password"><span class="req">*</span> 密码</label>
              <div class="g-input-wrap">
                <Icon name="lock" :size="15" />
                <input
                  id="login-password"
                  v-model="password"
                  :type="showPwd ? 'text' : 'password'"
                  placeholder="请输入密码"
                  autocomplete="current-password"
                />
                <button
                  type="button"
                  class="g-eye"
                  :title="showPwd ? '隐藏密码' : '显示密码'"
                  :aria-label="showPwd ? '隐藏密码' : '显示密码'"
                  :aria-pressed="showPwd"
                  @click="showPwd = !showPwd"
                >
                  <svg v-if="!showPwd" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
                    <circle cx="12" cy="12" r="3" />
                  </svg>
                  <svg v-else width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M9.88 9.88a3 3 0 1 0 4.24 4.24" />
                    <path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68" />
                    <path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61" />
                    <line x1="2" y1="2" x2="22" y2="22" />
                  </svg>
                </button>
              </div>
            </div>

            <div v-if="localError" class="g-error" role="alert">
              <Icon name="alert" :size="14" />
              <span>{{ localError }}</span>
            </div>

            <button type="submit" class="g-submit" :disabled="submitting" :aria-busy="submitting">
              <Icon v-if="submitting" name="spin" :size="15" class="spin-icon" />
              <span>{{ submitting ? '正在验证身份…' : '登录' }}</span>
            </button>
          </form>

          <div class="login-dock__footer card-foot">
            <span class="login-dock__security">
              <Icon name="shield" :size="13" />
              <span>令牌临期自动续签</span>
            </span>
            <span>角色权限严格隔离</span>
          </div>
          <p class="card-note">内部独立账号登录 · 如需开通或忘记密码请联系管理员</p>
        </div>
      </div>
    </div>
  </main>
</template>

<style scoped>
.login-gateway {
  --screen-canvas: var(--dark-canvas);
  --screen-text: var(--dark-text);
  --screen-text-muted: var(--dark-text-muted);
  --screen-text-faint: var(--dark-text-muted);
  --screen-brand: var(--dark-accent);
  --screen-brand-rgb: 96, 165, 250;
  --screen-line-rgb: 148, 163, 184;
  --brand-rgb: 37, 99, 235;
  --accent: var(--terminal-info);
  --accent-rgb: 56, 189, 248;
  --ease: var(--ease-out-expo);

  position: relative;
  min-height: 100vh;
  min-height: 100dvh;
  width: 100%;
  overflow-x: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: clamp(20px, 3vw, 44px) clamp(16px, 3.2vw, 48px) calc(clamp(20px, 3vw, 44px) + env(safe-area-inset-bottom));
  background: var(--screen-canvas);
  color: var(--screen-text);
  isolation: isolate;
}
.login-gateway[data-tone='cyan'] { --accent: var(--terminal-info); --accent-rgb: 56, 189, 248; }
.login-gateway[data-tone='green'] { --accent: var(--accent-emerald); --accent-rgb: 52, 211, 153; }
.login-gateway[data-tone='purple'] { --accent: var(--accent-violet); --accent-rgb: 167, 139, 250; }
.login-gateway[data-tone='orange'] { --accent: var(--accent-orange); --accent-rgb: 251, 146, 60; }

.login-gateway__aurora {
  position: fixed;
  inset: 0;
  z-index: var(--z-base);
  pointer-events: none;
  background:
    radial-gradient(62% 54% at 22% 38%, rgba(var(--accent-rgb), 0.14) 0%, rgba(5, 11, 24, 0) 70%),
    radial-gradient(48% 52% at 84% 18%, rgba(var(--brand-rgb), 0.18) 0%, rgba(5, 11, 24, 0) 68%),
    radial-gradient(46% 42% at 78% 88%, rgba(var(--screen-brand-rgb), 0.09) 0%, rgba(5, 11, 24, 0) 72%);
  transition: background 360ms var(--ease-out-expo);
}
.login-gateway__grid {
  position: fixed;
  inset: 0;
  z-index: var(--z-base);
  pointer-events: none;
  opacity: 0.45;
  background-image:
    linear-gradient(to right, rgba(var(--screen-line-rgb), 0.06) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(var(--screen-line-rgb), 0.06) 1px, transparent 1px);
  background-size: 64px 64px;
  -webkit-mask-image: radial-gradient(78% 72% at 46% 48%, rgba(0, 0, 0, 1) 0%, rgba(0, 0, 0, 0) 100%);
  mask-image: radial-gradient(78% 72% at 46% 48%, rgba(0, 0, 0, 1) 0%, rgba(0, 0, 0, 0) 100%);
}
.login-starfield { position: fixed; inset: 0; z-index: var(--z-raised); pointer-events: none; }

.login-stage {
  position: relative;
  z-index: var(--z-sticky);
  width: 100%;
  max-width: 1240px;
  display: grid;
  grid-template-columns: minmax(0, 1.22fr) minmax(380px, 444px);
  align-items: center;
  gap: clamp(28px, 4.4vw, 68px);
  animation: loginStageEnter 520ms var(--ease) both;
}
@keyframes loginStageEnter {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: translateY(0); }
}

.login-showcase { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.login-showcase__top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px 16px; }
.login-brand-mark { display: inline-flex; align-items: center; gap: 12px; min-width: 0; }
.login-brand-mark__emblem {
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: var(--radius-control);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-on-primary);
  background: var(--brand-gradient);
  box-shadow: 0 6px 20px rgba(37, 99, 235, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.28);
}
.login-brand-mark__badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 12px;
  border-radius: var(--radius-pill);
  border: 1px solid rgba(var(--screen-line-rgb), 0.24);
  background: rgba(17, 34, 68, 0.62);
  font-size: 12px;
  font-weight: 500;
  color: var(--screen-text-muted);
  white-space: nowrap;
}
.login-live-pulse {
  width: 7px;
  height: 7px;
  border-radius: var(--radius-pill);
  background: var(--accent-emerald);
  box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.65);
  animation: loginPulseDot 2.4s ease-out infinite;
}
@keyframes loginPulseDot {
  0% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.65); }
  70% { box-shadow: 0 0 0 7px rgba(52, 211, 153, 0); }
  100% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0); }
}
.login-telemetry-clock {
  display: inline-flex;
  align-items: baseline;
  gap: 10px;
  padding: 5px 12px;
  border-radius: var(--radius-control);
  border: 1px solid rgba(var(--screen-line-rgb), 0.16);
  background: rgba(17, 34, 68, 0.42);
  white-space: nowrap;
}
.login-telemetry-clock__date { font-size: 12px; color: var(--screen-text-faint); letter-spacing: 0.04em; }
.login-telemetry-clock__time { font-size: 14px; font-weight: 600; color: var(--screen-brand); letter-spacing: 0.04em; }

.login-hero-copy { display: flex; flex-direction: column; gap: 8px; }
.login-hero-copy__title {
  margin: 0;
  font-size: clamp(26px, 2.8vw, 38px);
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: -0.025em;
  color: var(--screen-text);
}
.login-hero-copy__desc { margin: 0; max-width: 560px; font-size: 14px; line-height: 1.65; color: var(--screen-text-muted); }

.login-orbital-stage { position: relative; display: flex; align-items: center; justify-content: center; padding: 2px 0; }
.login-orbital-ring { position: relative; width: min(516px, 100%); height: 316px; display: flex; align-items: center; justify-content: center; }
.login-orbital-svg { width: 312px; height: 312px; overflow: visible; pointer-events: none; }
.login-svg-ring { stroke: rgba(var(--screen-line-rgb), 0.16); stroke-width: 1; }
.login-svg-ring--mid { stroke: rgba(var(--screen-line-rgb), 0.22); }
.login-svg-ring--inner { stroke: rgba(var(--accent-rgb), 0.28); transition: stroke 320ms var(--ease); }
.login-svg-axis { stroke: rgba(var(--screen-line-rgb), 0.1); stroke-width: 1; }
.login-svg-axis--diag { stroke-dasharray: 4 6; stroke: rgba(var(--screen-line-rgb), 0.14); }
.login-svg-dash-arc { stroke: rgba(var(--screen-brand-rgb), 0.36); stroke-width: 1.4; }
.login-svg-inner-arc { stroke: rgba(var(--accent-rgb), 0.55); stroke-width: 1.8; transition: stroke 320ms var(--ease); }
.login-svg-spin-cw { transform-origin: 210px 210px; animation: loginOrbitSpin 46s linear infinite; }
.login-svg-spin-ccw { transform-origin: 210px 210px; animation: loginOrbitSpinReverse 32s linear infinite; }
@keyframes loginOrbitSpin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
@keyframes loginOrbitSpinReverse { from { transform: rotate(360deg); } to { transform: rotate(0deg); } }
.login-svg-beam { transform-origin: 210px 210px; transform: rotate(var(--beam-angle, -135deg)); transition: transform 360ms var(--ease-out-expo); }
.login-svg-pulse-ring { stroke-width: 1.2; stroke-opacity: 0.45; transform-origin: 210px 210px; animation: loginCorePulse 3.2s var(--ease) infinite; }
@keyframes loginCorePulse {
  0% { transform: scale(0.92); stroke-opacity: 0.62; }
  70% { transform: scale(1.22); stroke-opacity: 0; }
  100% { transform: scale(1.22); stroke-opacity: 0; }
}
.login-svg-core-bezel { stroke-width: 1.6; stroke-opacity: 0.72; fill: rgba(5, 11, 24, 0.88); transition: stroke 320ms var(--ease); }

.login-orbital-core {
  position: absolute;
  width: 96px;
  height: 96px;
  border-radius: var(--radius-pill);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  pointer-events: none;
  background: radial-gradient(circle at 35% 30%, rgba(var(--accent-rgb), 0.22) 0%, rgba(17, 34, 68, 0.92) 72%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18), 0 12px 30px rgba(5, 11, 24, 0.65);
}
.login-orbital-core__glyph { font-size: 28px; font-weight: 700; line-height: 1.1; color: var(--accent); transition: color 260ms var(--ease); }
.login-orbital-core__caption { font-size: 11px; font-weight: 500; color: var(--screen-text-muted); letter-spacing: 0.06em; }

.login-orbit-node {
  --node-accent: var(--accent);
  --node-rgb: var(--accent-rgb);
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 9px 13px;
  border-radius: var(--radius-card);
  border: 1px solid rgba(var(--screen-line-rgb), 0.22);
  background: rgba(17, 34, 68, 0.76);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  color: var(--screen-text);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  box-shadow: 0 10px 24px rgba(5, 11, 24, 0.45);
  transition: transform 220ms var(--ease), border-color 220ms var(--ease), background-color 220ms var(--ease), box-shadow 220ms var(--ease);
}
.login-orbit-node[data-tone='cyan'] { --node-accent: var(--terminal-info); --node-rgb: 56, 189, 248; }
.login-orbit-node[data-tone='green'] { --node-accent: var(--accent-emerald); --node-rgb: 52, 211, 153; }
.login-orbit-node[data-tone='purple'] { --node-accent: var(--accent-violet); --node-rgb: 167, 139, 250; }
.login-orbit-node[data-tone='orange'] { --node-accent: var(--accent-orange); --node-rgb: 251, 146, 60; }
.orbit-node--tl { top: 22px; left: 0; }
.orbit-node--tr { top: 22px; right: 0; }
.orbit-node--bl { bottom: 22px; left: 0; }
.orbit-node--br { bottom: 22px; right: 0; }
.login-orbit-node:hover { transform: translateY(-2px); border-color: rgba(var(--node-rgb), 0.62); background: rgba(22, 41, 79, 0.9); }
.login-orbit-node--active {
  border-color: var(--node-accent);
  background: rgba(22, 41, 79, 0.94);
  box-shadow: 0 12px 28px rgba(5, 11, 24, 0.62), 0 0 0 1px rgba(var(--node-rgb), 0.36);
}
.login-orbit-node:focus-visible { outline: 2px solid var(--node-accent); outline-offset: 2px; }
.login-orbit-node__icon {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: var(--radius-inner);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--node-accent);
  background: rgba(var(--node-rgb), 0.14);
  border: 1px solid rgba(var(--node-rgb), 0.28);
}
.login-orbit-node__meta { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.login-orbit-node__label { font-size: 13px; font-weight: 600; color: var(--screen-text); white-space: nowrap; }
.login-orbit-node__tag { font-size: 11px; color: var(--screen-text-faint); white-space: nowrap; }
.login-orbit-node--active .login-orbit-node__tag { color: var(--node-accent); }

.login-telemetry-deck { display: flex; flex-direction: column; gap: 12px; }
.login-module-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.login-module-pill {
  --pill-accent: var(--accent);
  --pill-rgb: var(--accent-rgb);
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 12px;
  border-radius: var(--radius-pill);
  border: 1px solid rgba(var(--screen-line-rgb), 0.18);
  background: rgba(17, 34, 68, 0.48);
  color: var(--screen-text-muted);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 180ms var(--ease), background-color 180ms var(--ease), color 180ms var(--ease);
}
.login-module-pill[data-tone='cyan'] { --pill-accent: var(--terminal-info); --pill-rgb: 56, 189, 248; }
.login-module-pill[data-tone='green'] { --pill-accent: var(--accent-emerald); --pill-rgb: 52, 211, 153; }
.login-module-pill[data-tone='purple'] { --pill-accent: var(--accent-violet); --pill-rgb: 167, 139, 250; }
.login-module-pill[data-tone='orange'] { --pill-accent: var(--accent-orange); --pill-rgb: 251, 146, 60; }
.login-module-pill:hover { border-color: rgba(var(--pill-rgb), 0.5); color: var(--screen-text); }
.login-module-pill--active { border-color: rgba(var(--pill-rgb), 0.72); background: rgba(var(--pill-rgb), 0.16); color: var(--screen-text); font-weight: 600; }
.login-module-pill__dot { width: 7px; height: 7px; border-radius: var(--radius-pill); background: var(--pill-accent); }

.login-telemetry-readout {
  padding: 13px 16px;
  border-radius: var(--radius-card);
  border: 1px solid rgba(var(--accent-rgb), 0.26);
  background: linear-gradient(135deg, rgba(17, 34, 68, 0.78) 0%, rgba(17, 34, 68, 0.48) 100%);
  transition: border-color 260ms var(--ease);
}
.login-telemetry-readout__head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 12px; }
.login-telemetry-readout__name { font-size: 14px; font-weight: 600; color: var(--accent); transition: color 240ms var(--ease); }
.login-telemetry-readout__cap { font-size: 12px; color: var(--screen-text-muted); }
.login-telemetry-readout__desc { margin: 6px 0 0; font-size: 12.5px; line-height: 1.6; color: var(--screen-text-faint); }

.login-arch-strip { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 18px; padding-top: 2px; }
.login-arch-strip__item { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--screen-text-faint); }
.login-arch-strip__dot { width: 5px; height: 5px; border-radius: var(--radius-pill); background: rgba(var(--screen-brand-rgb), 0.72); }

.login-dock-wrap { width: 100%; display: flex; justify-content: center; }
.login-dock {
  --spot-x: 50%;
  --spot-y: 0%;
  position: relative;
  width: 100%;
  max-width: 444px;
  padding: 28px 28px 22px;
  border-radius: var(--radius-modal);
  background: linear-gradient(162deg, rgba(22, 41, 79, 0.86) 0%, rgba(17, 34, 68, 0.92) 55%, rgba(5, 11, 24, 0.94) 100%);
  border: 1px solid rgba(var(--screen-line-rgb), 0.26);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  box-shadow: 0 24px 64px rgba(5, 11, 24, 0.72), inset 0 1px 0 rgba(255, 255, 255, 0.1);
  display: flex;
  flex-direction: column;
  gap: 18px;
  overflow: hidden;
}
.login-dock::before {
  content: '';
  position: absolute;
  top: 0;
  left: 10%;
  right: 10%;
  height: 1px;
  background: linear-gradient(90deg, transparent 0%, rgba(var(--screen-brand-rgb), 0.78) 35%, rgba(var(--accent-rgb), 0.92) 65%, transparent 100%);
  pointer-events: none;
}
.login-dock__spotlight {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0;
  background: radial-gradient(360px circle at var(--spot-x) var(--spot-y), rgba(var(--accent-rgb), 0.14) 0%, rgba(var(--screen-brand-rgb), 0.04) 40%, transparent 72%);
  transition: opacity 280ms var(--ease);
}
.login-dock:hover .login-dock__spotlight { opacity: 1; }
.login-dock > *:not(.login-dock__spotlight) { position: relative; z-index: var(--z-raised); }

.login-dock__header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.login-dock__heading { display: flex; align-items: center; gap: 12px; min-width: 0; }
.login-dock__shield {
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border-radius: var(--radius-card);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--screen-brand);
  background: rgba(var(--screen-brand-rgb), 0.14);
  border: 1px solid rgba(var(--screen-brand-rgb), 0.34);
}
.login-dock__title { margin: 0; font-size: 18px; font-weight: 700; line-height: 1.3; color: var(--screen-text); letter-spacing: -0.01em; }
.login-dock__sub { margin: 3px 0 0; font-size: 12px; color: var(--screen-text-muted); line-height: 1.45; }
.login-dock__portal-pill {
  flex-shrink: 0;
  padding: 4px 10px;
  border-radius: var(--radius-pill);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--screen-brand);
  background: rgba(var(--screen-brand-rgb), 0.14);
  border: 1px solid rgba(var(--screen-brand-rgb), 0.32);
  white-space: nowrap;
}

.glass-form { display: flex; flex-direction: column; gap: 16px; }
.g-field { display: flex; flex-direction: column; gap: 6px; }
.g-field label { font-size: 12.5px; font-weight: 500; color: var(--screen-text-muted); }
.req { color: var(--terminal-err); margin-right: 2px; }
.g-input-wrap {
  display: flex;
  align-items: center;
  gap: 9px;
  height: var(--control-h-lg);
  border: 1px solid rgba(var(--screen-line-rgb), 0.24);
  border-radius: var(--radius-control);
  padding: 0 12px;
  background: rgba(5, 11, 24, 0.72);
  transition: border-color 180ms var(--ease), box-shadow 180ms var(--ease), background-color 180ms var(--ease);
}
.g-input-wrap:hover { border-color: rgba(var(--screen-brand-rgb), 0.56); background: rgba(5, 11, 24, 0.84); }
.g-input-wrap:focus-within {
  border-color: var(--screen-brand);
  background: rgba(5, 11, 24, 0.9);
  box-shadow: 0 0 0 3px rgba(var(--screen-brand-rgb), 0.22);
}
.g-input-wrap > svg { color: var(--screen-text-faint); flex-shrink: 0; }
.g-input-wrap input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13.5px;
  color: var(--screen-text);
  height: 100%;
}
.g-input-wrap input:focus-visible {
  box-shadow: none;
  outline: none;
}
.g-input-wrap input::placeholder { color: var(--screen-text-faint); font-size: 12.5px; }
.g-input-wrap input:-webkit-autofill,
.g-input-wrap input:-webkit-autofill:hover,
.g-input-wrap input:-webkit-autofill:focus {
  -webkit-box-shadow: 0 0 0 1000px var(--screen-canvas) inset;
  box-shadow: 0 0 0 1000px var(--screen-canvas) inset;
  -webkit-text-fill-color: var(--dark-text);
  caret-color: var(--dark-text);
  transition: background-color 9999s ease-out 0s;
}
.g-eye { border: none; background: transparent; color: var(--screen-text-faint); cursor: pointer; display: inline-flex; align-items: center; padding: 2px; }
.g-eye:hover { color: var(--screen-text); }
.g-error {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--dark-err-text);
  background: var(--dark-err-bg);
  border: 1px solid var(--dark-err-border);
  border-radius: var(--radius-control);
  padding: 9px 11px;
  font-size: 12px;
}
.g-submit {
  position: relative;
  overflow: hidden;
  width: 100%;
  height: 44px;
  margin-top: 4px;
  border: none;
  border-radius: var(--radius-control);
  background: var(--brand-gradient);
  color: var(--text-on-primary);
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.08em;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  box-shadow: 0 10px 26px rgba(37, 99, 235, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.24);
  transition: transform 160ms var(--ease), box-shadow 200ms var(--ease);
}
.g-submit::after {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  width: 70%;
  height: 100%;
  background: linear-gradient(115deg, transparent 0%, rgba(255, 255, 255, 0.24) 50%, transparent 100%);
  transform: translateX(-140%);
  transition: transform 420ms var(--ease-out-expo);
  pointer-events: none;
}
@media (hover: hover) {
  .g-submit:not(:disabled):hover {
    transform: translateY(-1px);
    box-shadow: 0 14px 32px rgba(37, 99, 235, 0.54), inset 0 1px 0 rgba(255, 255, 255, 0.34);
  }
  .g-submit:not(:disabled):hover::after { transform: translateX(210%); }
}
.g-submit:not(:disabled):active { transform: scale(0.985); }
.g-submit:disabled { opacity: 0.72; cursor: not-allowed; }

.login-dock__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 14px;
  border-top: 1px solid rgba(var(--screen-line-rgb), 0.16);
  font-size: 11.5px;
  color: var(--screen-text-faint);
}
.login-dock__security { display: inline-flex; align-items: center; gap: 5px; }
.card-note { margin: -8px 0 0; font-size: 11px; color: var(--screen-text-faint); text-align: center; }

@media (max-height: 740px) and (min-width: 1024px) {
  .login-gateway { padding: 16px 24px; }
  .login-orbital-ring { height: 248px; }
  .login-orbital-svg { width: 240px; height: 240px; }
}
@media (max-width: 1024px) {
  .login-stage { grid-template-columns: minmax(0, 1fr); max-width: 520px; gap: 20px; }
  .login-showcase { gap: 14px; }
  .login-orbital-stage, .login-telemetry-readout, .login-module-pills { display: none; }
  .login-dock { max-width: 100%; }
}
@media (max-width: 768px) {
  .login-gateway { align-items: flex-start; padding: 18px 14px calc(24px + env(safe-area-inset-bottom)); }
  .login-telemetry-clock, .login-orbital-stage, .login-telemetry-readout, .login-arch-strip { display: none; }
  .login-hero-copy__title { font-size: 22px; }
  .login-hero-copy__desc { font-size: 12.5px; }
  .login-dock { padding: 20px 16px 18px; border-radius: var(--radius-modal); }
  .login-dock__header { align-items: center; flex-wrap: wrap; gap: 8px 10px; }
}
@media (max-width: 480px) {
  .login-gateway { padding: 14px 10px calc(20px + env(safe-area-inset-bottom)); }
  .glass-card { padding: 18px 14px 16px; }
  .login-dock__footer { flex-wrap: wrap; justify-content: center; }
}
@media (max-height: 500px) and (orientation: landscape) {
  .login-gateway { padding: 10px 16px; }
  .login-stage { max-width: 680px; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
  .login-telemetry-clock, .login-orbital-stage, .login-telemetry-readout, .login-arch-strip, .card-note { display: none; }
  .login-hero-copy__title { font-size: 20px; }
  .login-hero-copy__desc { display: none; }
  .glass-card { padding: 14px 16px; gap: 10px; }
  .card-head { margin-bottom: 0; }
  .login-dock__sub { display: none; }
  .glass-form { gap: 10px; }
  .g-input-wrap, .g-submit { height: var(--control-h-md); }
  .card-foot { padding-top: 8px; font-size: 10.5px; }
}
</style>
