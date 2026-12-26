<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'

const { login } = useStore()
const username = ref('')
const password = ref('')
const showPwd = ref(false)
const submitting = ref(false)
const localError = ref('')
const clockText = ref('')
let clockTimer = null

const capabilities = [
  { icon: 'chart', value: '19', unit: '页', title: '全链路经营分析', desc: '趋势、区域、订阅与转化全景洞察' },
  { icon: 'layers', value: '2', unit: '渠道', title: '农行 · 连连对账', desc: '商户金额 + 1% 服务费自动核算' },
  { icon: 'shield', value: 'T-1', unit: '宽表', title: '秒开与权限隔离', desc: '角色严格隔离，统计口径一致' }
]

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

onMounted(() => {
  updateClock()
  clockTimer = window.setInterval(updateClock, 1000)
})
onUnmounted(() => {
  if (clockTimer) clearInterval(clockTimer)
})
</script>

<template>
  <div class="login-stage">
    <div class="stage-bg" aria-hidden="true">
      <div class="stage-grid"></div>
      <div class="stage-aura aura-one"></div>
      <div class="stage-aura aura-two"></div>
    </div>

    <div class="stage-container">
      <section class="showcase-col">
        <div class="top-meta">
          <div class="top-brand">
            <div class="brand-badge"><Icon name="chart" :size="18" /></div>
            <span class="status-pill"><i class="status-dot"></i>数据中枢 · 实时监测</span>
          </div>
          <div class="clock-pill mono">{{ clockText }}</div>
        </div>

        <div class="hero-block">
          <h1>征订运营数据中心</h1>
          <p>汇聚征订经营趋势、订阅续订、支付转化与双渠道财务对账，辅助全链路精细化运营</p>
        </div>

        <div class="cap-grid">
          <div v-for="(c, idx) in capabilities" :key="c.title" class="cap-card stagger-in" :style="{ '--i': idx }">
            <div class="cap-icon"><Icon :name="c.icon" :size="16" /></div>
            <div class="cap-body">
              <div class="cap-metric"><b>{{ c.value }}</b><span>{{ c.unit }}</span></div>
              <div class="cap-title">{{ c.title }}</div>
              <div class="cap-desc">{{ c.desc }}</div>
            </div>
          </div>
        </div>
      </section>

      <main class="auth-col">
        <div class="auth-card">
          <div class="card-head">
            <div class="card-shield"><Icon name="shield" :size="18" /></div>
            <div>
              <h2>身份认证</h2>
              <p>请使用征订系统账号登录</p>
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

            <button type="submit" class="g-submit" :disabled="submitting" :aria-busy="submitting">
              <Icon v-if="submitting" name="spin" :size="15" class="spin-icon" />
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
  min-height: 100dvh;
  width: 100%;
  overflow-x: hidden;
  background: #060B16;
  color: #F8FAFC;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}
.stage-bg {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  overflow: hidden;
  background: radial-gradient(ellipse 80% 70% at 22% 42%, #0E1C3A 0%, #060B16 68%);
}
.stage-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(96, 165, 250, 0.06) 1px, transparent 1px),
    linear-gradient(90deg, rgba(96, 165, 250, 0.06) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(ellipse 75% 75% at 35% 45%, #000 20%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 75% 75% at 35% 45%, #000 20%, transparent 100%);
}
.stage-aura { position: absolute; border-radius: 50%; filter: blur(80px); }
.aura-one { width: 460px; height: 460px; top: -120px; left: 8%; background: rgba(37, 99, 235, 0.24); }
.aura-two { width: 380px; height: 380px; bottom: -140px; right: 12%; background: rgba(79, 70, 229, 0.22); }

.stage-container {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 1080px;
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
  gap: clamp(24px, 4vw, 56px);
  align-items: center;
}
.top-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 32px;
}
.top-brand { display: flex; align-items: center; gap: 12px; }
.brand-badge {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-control);
  background: var(--brand-gradient);
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 8px 20px rgba(37, 99, 235, 0.35);
}
.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 11px;
  color: #93C5FD;
  background: rgba(37, 99, 235, 0.12);
  border: 1px solid rgba(96, 165, 250, 0.24);
  border-radius: var(--radius-pill);
  padding: 4px 10px;
  white-space: nowrap;
}
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: #10B981; animation: livePulse 2s infinite; }
.clock-pill { font-size: 11px; color: #64748B; white-space: nowrap; }

.hero-block h1 {
  margin: 0 0 12px;
  font-size: clamp(24px, 2.6vw, 34px);
  font-weight: 650;
  letter-spacing: -0.02em;
  color: #F8FAFC;
}
.hero-block p {
  margin: 0 0 28px;
  font-size: 13.5px;
  line-height: 1.75;
  color: #94A3B8;
  max-width: 460px;
}
.cap-grid { display: flex; flex-direction: column; gap: 10px; }
.cap-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px 16px;
  background: rgba(15, 23, 42, 0.62);
  border: 1px solid rgba(96, 165, 250, 0.14);
  border-radius: var(--radius-card);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  transition: transform 220ms var(--ease-out-expo), border-color 180ms ease;
}
.cap-card:hover { transform: translateY(-2px); border-color: rgba(96, 165, 250, 0.38); }
.cap-icon {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-control);
  background: rgba(37, 99, 235, 0.18);
  color: #60A5FA;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.cap-body { min-width: 0; }
.cap-metric { display: flex; align-items: baseline; gap: 4px; font-family: var(--font-mono); }
.cap-metric b { font-size: 18px; color: #F8FAFC; }
.cap-metric span { font-size: 11px; color: #60A5FA; }
.cap-title { font-size: 12.5px; font-weight: 600; color: #E2E8F0; margin-top: 1px; }
.cap-desc { font-size: 11.5px; color: #64748B; margin-top: 2px; }

.auth-card {
  background: #FFFFFF;
  color: var(--text-main);
  border: 1px solid rgba(226, 232, 240, 0.9);
  border-radius: var(--radius-card);
  box-shadow: 0 24px 60px -12px rgba(2, 6, 23, 0.5);
  padding: 28px;
}
.card-head { display: flex; align-items: center; gap: 12px; margin-bottom: 24px; }
.card-shield {
  width: 38px;
  height: 38px;
  border-radius: var(--radius-control);
  background: var(--primary-soft);
  color: var(--primary);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.card-head h2 { margin: 0; font-size: 17px; font-weight: 650; color: var(--text-main); }
.card-head p { margin: 2px 0 0; font-size: 12px; color: var(--text-muted); }
.glass-form { display: flex; flex-direction: column; gap: 15px; }
.g-field { display: flex; flex-direction: column; gap: 6px; }
.g-field label { font-size: 12px; font-weight: 500; color: var(--text-sub); }
.req { color: var(--status-err); margin-right: 2px; }
.g-input-wrap {
  display: flex;
  align-items: center;
  gap: 9px;
  height: 40px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  padding: 0 12px;
  background: var(--surface-subtle);
  transition: border-color 160ms ease, box-shadow 160ms ease;
}
.g-input-wrap:focus-within {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.g-input-wrap > svg { color: var(--text-muted); flex-shrink: 0; }
.g-input-wrap input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: 13px;
  color: var(--text-main);
  height: 100%;
}
.g-input-wrap input::placeholder { color: var(--text-faint); font-size: 12px; }
.g-eye {
  border: none;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  padding: 2px;
}
.g-eye:hover { color: var(--primary); }
.g-error {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--status-err);
  background: var(--status-err-bg);
  border: 1px solid var(--status-err-border);
  border-radius: var(--radius-control);
  padding: 8px 10px;
  font-size: 12px;
}
.g-submit {
  width: 100%;
  height: 40px;
  margin-top: 2px;
  border: none;
  border-radius: var(--radius-control);
  background: var(--brand-gradient);
  color: #FFFFFF;
  font-size: 13.5px;
  font-weight: 600;
  letter-spacing: 0.08em;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  box-shadow: 0 8px 20px -6px rgba(37, 99, 235, 0.45);
  transition: transform 180ms var(--ease-out-expo), box-shadow 180ms ease;
}
.g-submit:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 12px 24px -6px rgba(37, 99, 235, 0.55); }
.g-submit:disabled { opacity: 0.72; cursor: not-allowed; }
.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 20px;
  padding-top: 14px;
  border-top: 1px solid var(--border-subtle);
  font-size: 11px;
  color: var(--text-muted);
}
.foot-item { display: inline-flex; align-items: center; gap: 5px; }
.card-note { margin: 10px 0 0; font-size: 11px; color: var(--text-faint); text-align: center; }

@media (max-width: 900px) {
  .stage-container { grid-template-columns: minmax(0, 1fr); max-width: 460px; gap: 20px; }
  .top-meta { margin-bottom: 16px; }
  .hero-block h1 { font-size: 22px; }
  .hero-block p { margin-bottom: 16px; }
  .cap-grid { flex-direction: row; gap: 8px; }
  .cap-card { flex: 1; flex-direction: column; padding: 10px; }
  .cap-desc { display: none; }
}
@media (max-width: 480px) {
  .login-stage { padding: 16px; align-items: flex-start; }
  .stage-container { padding-top: 12px; }
  .clock-pill { display: none; }
  .auth-card { padding: 20px; }
  .card-foot { flex-wrap: wrap; justify-content: center; }
}
@media (max-height: 500px) and (orientation: landscape) {
  .login-stage { padding: 10px 16px; }
  .stage-container { max-width: 620px; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
  .top-meta { margin-bottom: 8px; }
  .hero-block p { display: none; margin-bottom: 10px; }
  .cap-grid { flex-direction: column; gap: 6px; }
  .cap-card { flex-direction: row; padding: 8px 10px; }
  .cap-desc { display: none; }
  .auth-card { padding: 14px 16px; }
  .card-head { margin-bottom: 12px; }
  .card-foot, .card-note { display: none; }
  .glass-form { gap: 8px; }
  .g-input-wrap { height: 34px; }
  .g-submit { height: 34px; }
}
@media (prefers-reduced-motion: reduce) {
  .stage-aura, .status-dot, .stagger-in, .cap-card, .g-submit { animation: none !important; transition: none !important; }
}
</style>
