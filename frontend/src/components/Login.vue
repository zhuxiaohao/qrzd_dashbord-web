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
const clockText = ref('')
const canvasRef = ref(null)

// 4 大核心真实业务模块（与雷达四象限联动）
const modules = [
  {
    key: 'business',
    char: '营',
    title: '经营分析',
    sub: '趋势与区域',
    icon: 'chart',
    pos: 'tl',
    angle: -135,
    accent: '#60A5FA',
    glow: 'rgba(59, 130, 246, 0.24)',
    tag: '日 / 月 / 季 / 学期 · 全景趋势',
    desc: '汇聚双渠道订单量、GMV、客单价与省市下钻热力，辅助全链路经营决策。'
  },
  {
    key: 'subscription',
    char: '续',
    title: '订阅续订',
    sub: '到期与留存',
    icon: 'refresh',
    pos: 'tr',
    angle: -45,
    accent: '#818CF8',
    glow: 'rgba(129, 140, 248, 0.24)',
    tag: '90 天续订窗口 · 年级与学校分层',
    desc: '追踪各批次到期账号续订率与续订时效分布，快速定位未续订名单跟进。'
  },
  {
    key: 'pay',
    char: '付',
    title: '支付转化',
    sub: '漏斗与挽回',
    icon: 'wallet',
    pos: 'bl',
    angle: 135,
    accent: '#34D399',
    glow: 'rgba(52, 211, 153, 0.22)',
    tag: '下单 → 支付漏斗 · 未支付名单',
    desc: '监测农行与连连双渠道支付转化率与平均耗时，实时输出可挽回未支付订单。'
  },
  {
    key: 'finance',
    char: '账',
    title: '财务对账',
    sub: '涉税与明细',
    icon: 'shield',
    pos: 'br',
    angle: 45,
    accent: '#F59E0B',
    glow: 'rgba(245, 158, 11, 0.22)',
    tag: '农行流水 + 连连提款 · 自动核算',
    desc: '精确拆分商户金额与平台服务费，一键导出税局报送 CSV 与双渠道合并对账单。'
  }
]

const activeIdx = ref(0)
const activeMod = computed(() => modules[activeIdx.value])

let clockTimer = null
let cycleTimer = null
let rafId = null
let resizeHandler = null
let mouseHandler = null
let leaveHandler = null

function selectModule(idx) {
  activeIdx.value = idx
  restartCycle()
}

function restartCycle() {
  if (cycleTimer) clearInterval(cycleTimer)
  cycleTimer = window.setInterval(() => {
    activeIdx.value = (activeIdx.value + 1) % modules.length
  }, 4500)
}

function updateClock() {
  const d = new Date()
  const p = n => String(n).padStart(2, '0')
  clockText.value = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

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

function initCanvas() {
  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  let width = 0
  let height = 0
  let dpr = Math.min(window.devicePixelRatio || 1, 2)
  const mouse = { x: -9999, y: -9999 }
  const NODE_COUNT = 58
  const LINK_DIST = 140
  const nodes = []
  const palette = ['rgba(96,165,250,0.85)', 'rgba(129,140,248,0.8)', 'rgba(245,158,11,0.75)', 'rgba(148,163,184,0.45)']

  function resize() {
    width = window.innerWidth
    height = window.innerHeight
    dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.max(1, Math.floor(width * dpr))
    canvas.height = Math.max(1, Math.floor(height * dpr))
    canvas.style.width = `${width}px`
    canvas.style.height = `${height}px`
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  }

  resize()
  for (let i = 0; i < NODE_COUNT; i++) {
    nodes.push({
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * 0.28,
      vy: (Math.random() - 0.5) * 0.28,
      r: Math.random() * 1.6 + 0.9,
      color: palette[i % palette.length]
    })
  }

  function draw() {
    if (document.hidden) {
      if (!reduceMotion) rafId = window.requestAnimationFrame(draw)
      return
    }
    ctx.clearRect(0, 0, width, height)

    if (mouse.x > 0 && mouse.y > 0) {
      const grad = ctx.createRadialGradient(mouse.x, mouse.y, 0, mouse.x, mouse.y, 220)
      grad.addColorStop(0, 'rgba(59, 130, 246, 0.12)')
      grad.addColorStop(1, 'rgba(59, 130, 246, 0)')
      ctx.fillStyle = grad
      ctx.fillRect(0, 0, width, height)
    }

    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i]
      if (!reduceMotion) {
        n.x += n.vx
        n.y += n.vy
        if (n.x < 0 || n.x > width) n.vx *= -1
        if (n.y < 0 || n.y > height) n.vy *= -1
      }
      const distM = Math.hypot(n.x - mouse.x, n.y - mouse.y)
      if (distM < 160 && distM > 0.1) {
        ctx.beginPath()
        ctx.moveTo(n.x, n.y)
        ctx.lineTo(mouse.x, mouse.y)
        ctx.strokeStyle = `rgba(96, 165, 250, ${(1 - distM / 160) * 0.24})`
        ctx.lineWidth = 0.75
        ctx.stroke()
      }
    }

    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i]
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j]
        const dist = Math.hypot(a.x - b.x, a.y - b.y)
        if (dist < LINK_DIST) {
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(b.x, b.y)
          ctx.strokeStyle = `rgba(148, 163, 184, ${(1 - dist / LINK_DIST) * 0.16})`
          ctx.lineWidth = 0.7
          ctx.stroke()
        }
      }
    }

    for (const n of nodes) {
      ctx.beginPath()
      ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2)
      ctx.fillStyle = n.color
      ctx.fill()
    }

    if (!reduceMotion) {
      rafId = window.requestAnimationFrame(draw)
    }
  }

  resizeHandler = resize
  mouseHandler = (e) => { mouse.x = e.clientX; mouse.y = e.clientY }
  leaveHandler = () => { mouse.x = -9999; mouse.y = -9999 }

  window.addEventListener('resize', resizeHandler)
  window.addEventListener('mousemove', mouseHandler)
  window.addEventListener('mouseleave', leaveHandler)
  draw()
}

onMounted(() => {
  updateClock()
  clockTimer = window.setInterval(updateClock, 1000)
  restartCycle()
  initCanvas()
})

onUnmounted(() => {
  if (clockTimer) clearInterval(clockTimer)
  if (cycleTimer) clearInterval(cycleTimer)
  if (rafId) cancelAnimationFrame(rafId)
  if (resizeHandler) window.removeEventListener('resize', resizeHandler)
  if (mouseHandler) window.removeEventListener('mousemove', mouseHandler)
  if (leaveHandler) window.removeEventListener('mouseleave', leaveHandler)
})
</script>

<template>
  <div class="login-stage" :style="{ '--mod-accent': activeMod.accent, '--mod-glow': activeMod.glow }">
    <!-- 全屏深色背景层 -->
    <div class="stage-bg">
      <div class="stage-grid"></div>
      <div class="stage-aura aura-left"></div>
      <div class="stage-aura aura-right"></div>
      <canvas ref="canvasRef" class="stage-canvas"></canvas>
    </div>

    <div class="stage-container">
      <!-- 左侧：数据中枢雷达展示区 -->
      <section class="showcase-col">
        <div class="top-meta">
          <div class="top-brand">
            <div class="brand-badge">
              <Icon name="chart" :size="18" />
            </div>
            <span class="status-pill">
              <i class="status-dot"></i>
              全盘数据中枢 · 实时监测
            </span>
          </div>
          <div class="clock-pill mono">{{ clockText }}</div>
        </div>

        <div class="hero-block">
          <h1>征订运营数据中心-数据看板</h1>
          <p>汇聚征订经营趋势、订阅续订、支付转化与双渠道财务对账，辅助全链路精细化运营</p>
        </div>

        <!-- 中心雷达与四象限模块节点 -->
        <div class="radar-zone">
          <div class="radar-core">
            <div class="radar-ring ring-1"></div>
            <div class="radar-ring ring-2"></div>
            <div class="radar-ring ring-3"></div>
            <div class="radar-cross-h"></div>
            <div class="radar-cross-v"></div>
            <div class="radar-sweep" :style="{ transform: `rotate(${activeMod.angle}deg)` }"></div>
            <div class="radar-hub">
              <span class="hub-char">{{ activeMod.char }}</span>
              <span class="hub-label">征订数据核</span>
            </div>
          </div>

          <button
            v-for="(m, idx) in modules"
            :key="m.key"
            type="button"
            class="orbit-node"
            :class="[`pos-${m.pos}`, { active: activeIdx === idx }]"
            :style="{ '--n-accent': m.accent, '--n-glow': m.glow }"
            @click="selectModule(idx)"
          >
            <span class="orbit-icon">
              <Icon :name="m.icon" :size="16" />
            </span>
            <span class="orbit-text">
              <b>{{ m.title }}</b>
              <span>{{ m.sub }}</span>
            </span>
          </button>
        </div>

        <!-- 模块切换胶囊 + 当前模块说明 -->
        <div class="showcase-bottom">
          <div class="pill-tabs">
            <button
              v-for="(m, idx) in modules"
              :key="m.key"
              type="button"
              class="pill-tab"
              :class="{ active: activeIdx === idx }"
              :style="{ '--n-accent': m.accent }"
              @click="selectModule(idx)"
            >
              <i class="pill-dot"></i>
              {{ m.title }}
            </button>
          </div>

          <div class="detail-box">
            <div class="detail-head">
              <b :style="{ color: activeMod.accent }">{{ activeMod.title }}</b>
              <span class="detail-tag">{{ activeMod.tag }}</span>
            </div>
            <p class="detail-desc">{{ activeMod.desc }}</p>
          </div>

          <div class="foot-metrics">
            <span><i class="m-dot"></i>多维实时分析视图</span>
            <span><i class="m-dot"></i>农行 / 连连双渠道对账</span>
            <span><i class="m-dot"></i>T-1 宽表 + 实时 DAU</span>
          </div>
        </div>
      </section>

      <!-- 右侧：深色悬浮磨砂玻璃登录卡片 -->
      <main class="auth-col">
        <div class="glass-card">
          <div class="card-specular"></div>

          <div class="card-head">
            <div class="card-head-left">
              <div class="card-shield">
                <Icon name="shield" :size="18" />
              </div>
              <div>
                <h2>身份认证</h2>
                <p>请使用征订系统管理员账号登录</p>
              </div>
            </div>
            <span class="role-badge">平台运营</span>
          </div>

          <div class="mode-bar">
            <div class="mode-tab active">
              <Icon name="user" :size="14" />
              <span>账号密码登录</span>
            </div>
          </div>

          <form class="glass-form" @submit.prevent="onSubmit">
            <div class="g-field">
              <label for="login-username"><span class="req">*</span> 账号</label>
              <div class="g-input-wrap">
                <Icon name="user" :size="15" />
                <input
                  id="login-username"
                  v-model="username"
                  type="text"
                  placeholder="请输入征订系统账号"
                  autocomplete="username"
                  autofocus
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

            <button type="submit" class="g-submit" :disabled="submitting">
              {{ submitting ? '正在验证身份...' : '登 录' }}
            </button>
          </form>

          <div class="card-foot">
            <span class="foot-item"><Icon name="shield" :size="13" />令牌签发校验</span>
            <span class="foot-item">角色权限严格隔离</span>
          </div>

          <p class="card-note">支持征订系统管理员账号登录（由管理员开通并启用）</p>
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped>
.login-stage {
  position: relative;
  min-height: 100vh;
  width: 100%;
  overflow-x: hidden;
  background: #060A17;
  color: #F8FAFC;
  display: flex;
  align-items: center;
  justify-content: center;
}

/* ============ 全屏深色背景 ============ */
.stage-bg {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  overflow: hidden;
  background: radial-gradient(ellipse 80% 70% at 24% 48%, #0E1833 0%, #060A17 65%);
}
.stage-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(148, 163, 184, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.045) 1px, transparent 1px);
  background-size: 52px 52px;
  mask-image: radial-gradient(ellipse 85% 85% at 50% 50%, #000 30%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 85% 85% at 50% 50%, #000 30%, transparent 100%);
}
.stage-aura {
  position: absolute;
  border-radius: 50%;
  filter: blur(110px);
  transition: background 0.6s ease;
}
.aura-left {
  width: 520px;
  height: 520px;
  top: 14%;
  left: 8%;
  background: var(--mod-glow, rgba(59, 130, 246, 0.22));
}
.aura-right {
  width: 460px;
  height: 460px;
  right: 4%;
  bottom: 8%;
  background: rgba(67, 56, 202, 0.2);
}
.stage-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

/* ============ 主容器（双栏悬浮） ============ */
.stage-container {
  position: relative;
  z-index: 2;
  width: 100%;
  max-width: 1320px;
  padding: 28px 44px;
  display: grid;
  grid-template-columns: minmax(0, 1.32fr) 420px;
  gap: 56px;
  align-items: center;
}

/* ============ 左侧展示区 ============ */
.showcase-col {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-width: 0;
}

.top-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.top-brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.brand-badge {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: linear-gradient(135deg, #4F46E5, #2563EB);
  color: #FFFFFF;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 8px 24px rgba(59, 130, 246, 0.35);
}
.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  border-radius: 999px;
  font-size: 12px;
  color: #CBD5E1;
  background: rgba(15, 23, 48, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.18);
}
.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #34D399;
  box-shadow: 0 0 8px rgba(52, 211, 153, 0.8);
}
.clock-pill {
  padding: 6px 14px;
  border-radius: 8px;
  font-size: 12px;
  color: #93C5FD;
  background: rgba(15, 23, 48, 0.65);
  border: 1px solid rgba(96, 165, 250, 0.22);
}

.hero-block h1 {
  margin: 0 0 8px;
  font-size: clamp(26px, 2.8vw, 34px);
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #FFFFFF;
}
.hero-block p {
  margin: 0;
  font-size: 13.5px;
  color: #94A3B8;
  line-height: 1.6;
}

/* ============ 中心雷达 + 四象限卡片 ============ */
.radar-zone {
  position: relative;
  height: 290px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 4px 0;
}

.radar-core {
  position: relative;
  width: 248px;
  height: 248px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.radar-ring {
  position: absolute;
  border-radius: 50%;
  border: 1px solid rgba(148, 163, 184, 0.14);
}
.ring-1 { width: 244px; height: 244px; border-style: dashed; border-color: rgba(148, 163, 184, 0.18); }
.ring-2 { width: 184px; height: 184px; border-color: rgba(96, 165, 250, 0.18); }
.ring-3 { width: 124px; height: 124px; border-color: var(--mod-accent, #60A5FA); opacity: 0.35; }

.radar-cross-h,
.radar-cross-v {
  position: absolute;
  background: rgba(148, 163, 184, 0.1);
}
.radar-cross-h { width: 260px; height: 1px; }
.radar-cross-v { width: 1px; height: 260px; }

.radar-sweep {
  position: absolute;
  width: 240px;
  height: 240px;
  border-radius: 50%;
  background: conic-gradient(from -32deg, transparent 0deg, var(--mod-glow, rgba(59, 130, 246, 0.3)) 32deg, transparent 64deg);
  transition: transform 0.65s cubic-bezier(0.22, 1, 0.36, 1);
}

.radar-hub {
  position: relative;
  z-index: 2;
  width: 96px;
  height: 96px;
  border-radius: 50%;
  background: radial-gradient(circle at 35% 30%, #1E2D54 0%, #0D152C 78%);
  border: 1px solid rgba(148, 163, 184, 0.28);
  box-shadow: 0 0 36px var(--mod-glow, rgba(59, 130, 246, 0.3));
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
}
.hub-char {
  font-size: 26px;
  font-weight: 700;
  color: var(--mod-accent, #60A5FA);
  line-height: 1.1;
  transition: color 0.3s ease;
}
.hub-label {
  font-size: 10.5px;
  color: #94A3B8;
  letter-spacing: 0.04em;
}

.orbit-node {
  position: absolute;
  z-index: 3;
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 148px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(15, 23, 48, 0.78);
  backdrop-filter: blur(12px);
  color: #E2E8F0;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.25s, box-shadow 0.25s, transform 0.2s, background 0.25s;
}
.orbit-node:hover {
  border-color: rgba(148, 163, 184, 0.42);
  transform: translateY(-2px);
}
.orbit-node.active {
  border-color: var(--n-accent);
  background: rgba(20, 31, 62, 0.92);
  box-shadow: 0 0 0 1px var(--n-accent), 0 10px 28px var(--n-glow);
}
.pos-tl { top: 20px; left: 4%; }
.pos-tr { top: 20px; right: 4%; }
.pos-bl { bottom: 20px; left: 4%; }
.pos-br { bottom: 20px; right: 4%; }

.orbit-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.05);
  color: var(--n-accent);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.orbit-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.orbit-text b {
  font-size: 13px;
  font-weight: 600;
  color: #F8FAFC;
}
.orbit-text span {
  font-size: 11px;
  color: #94A3B8;
}

/* ============ 底部模块说明与能力条 ============ */
.showcase-bottom {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.pill-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.pill-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(15, 23, 48, 0.6);
  color: #94A3B8;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}
.pill-tab:hover {
  color: #E2E8F0;
  border-color: rgba(148, 163, 184, 0.36);
}
.pill-tab.active {
  color: #FFFFFF;
  border-color: var(--n-accent);
  background: rgba(30, 41, 78, 0.85);
}
.pill-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--n-accent);
}

.detail-box {
  padding: 14px 18px;
  border-radius: 12px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(13, 21, 44, 0.72);
  backdrop-filter: blur(12px);
}
.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 6px;
}
.detail-head b {
  font-size: 13.5px;
  font-weight: 600;
}
.detail-tag {
  font-size: 11.5px;
  color: #94A3B8;
}
.detail-desc {
  margin: 0;
  font-size: 12.5px;
  color: #CBD5E1;
  line-height: 1.6;
}

.foot-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  font-size: 11.5px;
  color: #64748B;
}
.foot-metrics span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.m-dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #60A5FA;
}

/* ============ 右侧深色玻璃认证卡片 ============ */
.auth-col {
  display: flex;
  justify-content: center;
}

.glass-card {
  position: relative;
  width: 100%;
  padding: 28px 28px 22px;
  border-radius: 16px;
  background: rgba(16, 24, 52, 0.76);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  border: 1px solid rgba(129, 140, 248, 0.24);
  box-shadow:
    0 24px 64px rgba(0, 0, 0, 0.55),
    inset 0 1px 0 rgba(255, 255, 255, 0.08);
  overflow: hidden;
}

.card-specular {
  position: absolute;
  top: 0;
  left: 18%;
  right: 18%;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(147, 197, 253, 0.7), transparent);
  pointer-events: none;
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 20px;
}
.card-head-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.card-shield {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: rgba(59, 130, 246, 0.16);
  border: 1px solid rgba(96, 165, 250, 0.32);
  color: #93C5FD;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.card-head h2 {
  margin: 0 0 3px;
  font-size: 18px;
  font-weight: 600;
  color: #FFFFFF;
}
.card-head p {
  margin: 0;
  font-size: 12px;
  color: #94A3B8;
}
.role-badge {
  font-size: 11px;
  color: #93C5FD;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(37, 99, 235, 0.18);
  border: 1px solid rgba(96, 165, 250, 0.3);
  white-space: nowrap;
}

.mode-bar {
  display: flex;
  padding: 4px;
  border-radius: 10px;
  background: rgba(7, 11, 24, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  margin-bottom: 20px;
}
.mode-tab {
  flex: 1;
  height: 34px;
  border-radius: 7px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 500;
  color: #E2E8F0;
  background: rgba(59, 130, 246, 0.22);
  border: 1px solid rgba(96, 165, 250, 0.35);
}

.glass-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.g-field {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.g-field label {
  font-size: 12px;
  color: #CBD5E1;
  font-weight: 500;
}
.g-field .req {
  color: #F87171;
  margin-right: 2px;
}

.g-input-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 44px;
  padding: 0 12px;
  border-radius: 10px;
  background: rgba(7, 11, 24, 0.78);
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #64748B;
  transition: border-color 0.16s, box-shadow 0.16s, color 0.16s;
}
.g-input-wrap:focus-within {
  border-color: #60A5FA;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.18);
  color: #93C5FD;
}
.g-input-wrap input {
  flex: 1;
  min-width: 0;
  height: 100%;
  border: none;
  outline: none;
  background: transparent;
  color: #F8FAFC;
  font-size: 13.5px;
}
.g-input-wrap input::placeholder {
  color: #64748B;
  font-size: 13px;
}
.g-input-wrap input:-webkit-autofill,
.g-input-wrap input:-webkit-autofill:focus {
  -webkit-text-fill-color: #F8FAFC;
  -webkit-box-shadow: 0 0 0 1000px #090E1E inset;
  transition: background-color 5000s ease-in-out 0s;
}

.g-eye {
  border: none;
  background: transparent;
  color: #64748B;
  cursor: pointer;
  padding: 4px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: color 0.15s;
}
.g-eye:hover {
  color: #CBD5E1;
}

.g-error {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: rgba(220, 38, 38, 0.14);
  border: 1px solid rgba(248, 113, 113, 0.35);
  color: #FCA5A5;
  font-size: 12.5px;
}

.g-submit {
  margin-top: 6px;
  height: 44px;
  border: none;
  border-radius: 10px;
  background: linear-gradient(90deg, #4F46E5 0%, #2563EB 100%);
  color: #FFFFFF;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.12em;
  cursor: pointer;
  box-shadow: 0 10px 26px rgba(37, 99, 235, 0.38);
  transition: filter 0.16s, transform 0.12s, box-shadow 0.16s;
}
.g-submit:hover:not(:disabled) {
  filter: brightness(1.08);
  transform: translateY(-1px);
  box-shadow: 0 14px 32px rgba(37, 99, 235, 0.48);
}
.g-submit:active:not(:disabled) {
  transform: translateY(0);
}
.g-submit:disabled {
  opacity: 0.6;
  cursor: not-allowed;
  transform: none;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px solid rgba(148, 163, 184, 0.14);
  font-size: 11.5px;
  color: #94A3B8;
}
.foot-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.card-note {
  margin: 10px 0 0;
  font-size: 11px;
  color: #64748B;
  text-align: center;
}

/* ============ 响应式适配 ============ */
@media (max-width: 1100px) {
  .stage-container {
    grid-template-columns: 1fr 390px;
    gap: 32px;
    padding: 24px 24px;
  }
  .pos-tl, .pos-bl { left: 0; }
  .pos-tr, .pos-br { right: 0; }
}

@media (max-width: 900px) {
  .stage-container {
    grid-template-columns: 1fr;
    max-width: 460px;
    padding: 28px 18px;
    gap: 24px;
  }
  .radar-zone,
  .showcase-bottom,
  .clock-pill {
    display: none;
  }
  .hero-block h1 {
    font-size: 24px;
  }
}

.login-stage {
  overflow-x: hidden;
  min-height: 100vh;
  min-height: 100dvh;
}

@media (max-height: 760px) and (min-width: 901px) {
  .stage-container {
    padding: 16px 36px;
    gap: 36px;
  }
  .showcase-col { gap: 12px; }
  .radar-zone {
    transform: scale(0.86);
    transform-origin: center;
    margin: -18px 0;
  }
}

@media (max-width: 480px) {
  .stage-container {
    padding: 18px 14px;
    gap: 16px;
  }
  .hero-block h1 { font-size: 21px; }
  .glass-card { padding: 22px 18px; }
  .card-foot {
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px 12px;
  }
}

@media (max-height: 500px) and (orientation: landscape) {
  .stage-container { padding: 10px 16px; gap: 8px; max-width: 440px; }
  .hero-block p, .card-note, .mode-bar { display: none; }
  .glass-card { padding: 14px 18px; }
  .card-head { margin-bottom: 12px; }
  .glass-form { gap: 10px; }
  .g-input-wrap, .g-submit { height: 38px; }
  .card-foot { margin-top: 10px; padding-top: 8px; }
}
</style>
