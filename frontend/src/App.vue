<script setup>
import { ref, onMounted, onUnmounted, computed, watch, defineAsyncComponent } from 'vue'
import * as api from './api'
import { useStore } from './store'
import { useRouteState } from './composables/useRouteState'
import { prefetchAnalytics } from './composables/useAnalytics'
import Icon from './components/Icon.vue'
import TimeRangeCard from './components/TimeRangeCard.vue'
import StatusPanel from './components/StatusPanel.vue'
import LogConsole from './components/LogConsole.vue'
import ReportFilesPanel from './components/ReportFilesPanel.vue'
import BottomBar from './components/BottomBar.vue'
import Login from './components/Login.vue'

const asyncView = (loader) => defineAsyncComponent({
  loader,
  delay: 150,
  timeout: 15000
})

const Dashboard = asyncView(() => import('./views/Dashboard.vue'))
const BusinessView = asyncView(() => import('./views/BusinessView.vue'))
const AnnualView = asyncView(() => import('./views/AnnualView.vue'))
const loadProductView = () => import('./views/ProductView.vue')
const ProductView = asyncView(loadProductView)
const OwnMagazinesView = asyncView(() => import('./views/OwnMagazinesView.vue'))
const SilentMerchantsView = asyncView(() => import('./views/SilentMerchantsView.vue'))
const UserView = asyncView(() => import('./views/UserView.vue'))
const RegionView = asyncView(() => import('./views/RegionView.vue'))
const ChannelView = asyncView(() => import('./views/ChannelView.vue'))
const SubscriptionView = asyncView(() => import('./views/SubscriptionView.vue'))
const PayView = asyncView(() => import('./views/PayView.vue'))
const SchoolView = asyncView(() => import('./views/SchoolView.vue'))
const ScreenView = asyncView(() => import('./views/ScreenView.vue'))
const OpsPlatformView = asyncView(() => import('./views/OpsPlatformView.vue'))
const TargetsAlertsView = asyncView(() => import('./views/TargetsAlertsView.vue'))
const TaxReport = asyncView(() => import('./views/TaxReport.vue'))
const MerchantDetail = asyncView(() => import('./views/MerchantDetail.vue'))
const FinanceExport = asyncView(() => import('./views/FinanceExport.vue'))

const { state, bootstrap, logout } = useStore()
const { routeView, navigateTo, syncFromHash, buildHash } = useRouteState()
const current = routeView
const mobileMenuOpen = ref(false)

// 侧栏默认展开；769px~1024px 平板自动收起，手动切换后尊重用户选择
const sidebarCollapsed = ref(false)
const userToggledSidebar = ref(false)
let tabletMq = null

function isMobileViewport() {
  return typeof window !== 'undefined' && window.matchMedia('(max-width: 768px)').matches
}
function syncTabletSidebar(e) {
  if (isMobileViewport() || userToggledSidebar.value) return
  sidebarCollapsed.value = Boolean(e.matches)
}
function toggleSidebar() {
  if (isMobileViewport()) {
    mobileMenuOpen.value = !mobileMenuOpen.value
    return
  }
  userToggledSidebar.value = true
  sidebarCollapsed.value = !sidebarCollapsed.value
}
function openMobileMenu() {
  mobileMenuOpen.value = true
}
function closeMobileMenu() {
  mobileMenuOpen.value = false
}
// 收起态点击侧栏任意非按钮区域可展开
function onSidebarClick(e) {
  if (isMobileViewport() || !sidebarCollapsed.value) return
  if (e && e.target && e.target.closest && e.target.closest('button')) return
  userToggledSidebar.value = true
  sidebarCollapsed.value = false
}

watch(mobileMenuOpen, (open) => {
  if (typeof document !== 'undefined') {
    document.body.style.overflow = open ? 'hidden' : ''
  }
})

const navGroups = computed(() => {
  const role = state.user?.role
  const groups = []
  if (role === 'admin' || role === 'ops') {
    groups.push({
      title: '数据分析',
      items: [
        { key: 'dashboard', label: '运营概览', icon: 'grid' },
        { key: 'business', label: '经营分析', icon: 'chart' },
        { key: 'annual', label: '年度对比', icon: 'calendar' },
        { key: 'product', label: '商品分析', icon: 'box' },
        { key: 'own_magazines', label: '自研杂志', icon: 'book' },
        { key: 'user', label: '用户分析', icon: 'users' },
        { key: 'region', label: '区域分析', icon: 'mapPin' },
        { key: 'channel', label: '渠道与质量', icon: 'layers' },
        { key: 'subscription', label: '订阅续订', icon: 'refresh' },
        { key: 'pay', label: '支付转化', icon: 'wallet' },
        { key: 'school', label: '学校分析', icon: 'building' },
        { key: 'targets', label: '目标与预警', icon: 'target' },
        { key: 'screen', label: '监控大屏', icon: 'monitor' }
      ]
    })
  }
  if (role === 'admin' || role === 'ops') {
    groups.push({
      title: '平台运维',
      items: [
        { key: 'platform', label: '调度与审计', icon: 'server' },
        { key: 'silent_merchants', label: '沉默商户', icon: 'alert' }
      ]
    })
  }
  if (role === 'admin' || role === 'finance') {
    groups.push({
      title: '报表与导出',
      items: [
        { key: 'tax', label: '税局报送', icon: 'shield', badge: '01' },
        { key: 'detail', label: '商户明细对账', icon: 'receipt', badge: '02' },
        { key: 'finance', label: '财务对账导出', icon: 'file', badge: '03' }
      ]
    })
  }
  return groups
})

const visibleNav = computed(() => navGroups.value.flatMap(g => g.items))
const allowedKeys = () => visibleNav.value.map(n => n.key)
const defaultView = () => {
  const keys = allowedKeys()
  if (!keys.length) return 'dashboard'
  return keys.includes('dashboard') ? 'dashboard' : keys[0]
}
function syncView() {
  const { view, query, redirected } = syncFromHash(allowedKeys(), defaultView())
  current.value = view
  if (state.user) {
    const targetHash = buildHash(view, query)
    if (redirected || window.location.hash !== targetHash) {
      window.history.replaceState(null, '', targetHash)
    }
  }
}
function onHashChange() {
  const { view, query, redirected } = syncFromHash(allowedKeys(), defaultView())
  current.value = view
  if (state.user && redirected) {
    window.history.replaceState(null, '', buildHash(view, query))
  }
}

const currentView = computed(() => ({
  dashboard: Dashboard,
  business: BusinessView,
  annual: AnnualView,
  product: ProductView,
  own_magazines: OwnMagazinesView,
  user: UserView,
  region: RegionView,
  channel: ChannelView,
  subscription: SubscriptionView,
  pay: PayView,
  school: SchoolView,
  platform: OpsPlatformView,
  silent_merchants: SilentMerchantsView,
  targets: TargetsAlertsView,
  tax: TaxReport,
  detail: MerchantDetail,
  finance: FinanceExport
})[current.value])

const currentNav = computed(() => visibleNav.value.find(n => n.key === current.value) || { label: '运营概览', icon: 'grid' })
const isReportView = computed(() => ['tax', 'detail', 'finance'].includes(current.value))
const reportCategory = computed(() => current.value === 'tax' ? 'tax' : 'detail')
/** 进度与运行日志面板展开态（空闲时默认收起） */
const runPanelOpen = ref(false)
watch(() => state.running, (running) => {
  if (running) runPanelOpen.value = true
}, { immediate: true })
watch(() => state.lastLaunchSeq, (seq) => {
  if (seq > 0) runPanelOpen.value = true
})
watch(current, () => {
  if (!state.running) runPanelOpen.value = false
})

let prefetchTimer = null
function onNavPrefetch(key) {
  if (prefetchTimer) clearTimeout(prefetchTimer)
  prefetchTimer = setTimeout(() => {
    if (key === 'product') {
      loadProductView()
      prefetchAnalytics('product', 90, (d, s, e) => api.getProductAnalytics(d, 10, s, e))
    }
  }, 80)
}
function cancelNavPrefetch() {
  if (prefetchTimer) {
    clearTimeout(prefetchTimer)
    prefetchTimer = null
  }
}

function navigate(key) {
  if (state.user && !allowedKeys().includes(key)) return
  navigateTo(key, {})
  if (isMobileViewport()) closeMobileMenu()
  else if (sidebarCollapsed.value) sidebarCollapsed.value = false
}

function exitScreen() {
  navigateTo(defaultView(), {})
}

function onLogout() {
  logout()
  current.value = 'dashboard'
  window.history.replaceState(null, '', '#/')
}

function onUnauthorized() {
  logout()
}

watch(() => state.user, (u) => {
  if (u) syncView()
  else current.value = 'dashboard'
})

onMounted(() => {
  bootstrap()
  window.addEventListener('hashchange', onHashChange)
  window.addEventListener('qrzd:unauthorized', onUnauthorized)
  if (typeof window !== 'undefined' && window.matchMedia) {
    tabletMq = window.matchMedia('(max-width: 1024px)')
    if (!isMobileViewport() && tabletMq.matches) sidebarCollapsed.value = true
    tabletMq.addEventListener?.('change', syncTabletSidebar)
  }
})
onUnmounted(() => {
  cancelNavPrefetch()
  window.removeEventListener('hashchange', onHashChange)
  window.removeEventListener('qrzd:unauthorized', onUnauthorized)
  tabletMq?.removeEventListener?.('change', syncTabletSidebar)
  if (typeof document !== 'undefined') document.body.style.overflow = ''
})

function avatarText() {
  const d = state.user?.display || state.user?.username || ''
  return d.slice(0, 1)
}
</script>

<template>
  <div v-if="!state.authReady" class="boot-loading">正在加载系统...</div>

  <Login v-else-if="!state.user" />

  <ScreenView v-else-if="current === 'screen'" @exit="exitScreen" />

  <div v-else class="app-shell" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <div v-if="mobileMenuOpen" class="sidebar-mask" @click="closeMobileMenu"></div>
    <aside class="sidebar" :class="{ open: mobileMenuOpen }" @click="onSidebarClick">
      <button class="sidebar-collapse-btn" type="button"
        :title="sidebarCollapsed ? '展开菜单' : '收起侧栏'"
        :aria-label="sidebarCollapsed ? '展开菜单' : '收起侧栏'"
        :aria-expanded="!sidebarCollapsed"
        @click="toggleSidebar"
      >
        <Icon :name="sidebarCollapsed ? 'sidebarExpand' : 'sidebarCollapse'" :size="16" />
        <span class="sidebar-collapse-text">{{ sidebarCollapsed ? '展开菜单' : '收起侧栏' }}</span>
      </button>

      <div class="brand">
        <div class="brand-logo" aria-hidden="true">
          <Icon name="chart" :size="17" />
        </div>
        <div class="brand-text">
          <b>征订运营数据中心</b>
          <span>数据看板</span>
        </div>
        <button class="sidebar-close-btn" type="button" title="关闭菜单" @click="closeMobileMenu">
          <Icon name="close" :size="16" />
        </button>
      </div>

      <template v-for="g in navGroups" :key="g.title">
        <div class="nav-section-title" :title="g.title">{{ g.title }}</div>
        <button
          v-for="n in g.items" :key="n.key"
          class="nav-item" :class="{ active: current === n.key }"
          :title="sidebarCollapsed ? n.label : ''"
          @click="navigate(n.key)"
          @mouseenter="onNavPrefetch(n.key)"
          @mouseleave="cancelNavPrefetch"
          @focus="onNavPrefetch(n.key)"
        >
          <Icon :name="n.icon" :size="16" />
          <span class="nav-label">{{ n.label }}</span>
          <span v-if="n.badge" class="badge">{{ n.badge }}</span>
        </button>
      </template>
    </aside>

    <div class="main-wrap">
      <header class="topbar">
        <div class="topbar-inner">
          <button class="menu-toggle-btn" type="button" title="打开菜单" @click="openMobileMenu">
            <Icon name="menu" :size="18" />
          </button>
          <div class="topbar-title-group">
            <h1>征订运营数据中心-数据看板</h1>
            <span class="subtitle">{{ currentNav.label }}</span>
          </div>
          <div class="topbar-right">
            <span class="env-dot" :class="{ running: state.running }">
              <i></i>{{ state.running ? '任务执行中' : '系统就绪' }}
            </span>
            <div class="topbar-user">
              <span class="user-avatar">{{ avatarText() }}</span>
              <div class="user-meta">
                <b>{{ state.user.display }}</b>
                <span>{{ state.user.role_label }} · {{ state.user.username }}</span>
              </div>
              <button class="btn-logout" @click="onLogout">退出</button>
            </div>
          </div>
        </div>
      </header>

      <main class="content">
        <div class="content-inner">
          <Dashboard v-if="current === 'dashboard'" @navigate="navigate" />

          <template v-else-if="isReportView">
            <TimeRangeCard />
            <div class="report-layout">
              <div class="card report-main report-main-card">
                <component :is="currentView" />
                <div class="run-section" :class="{ open: runPanelOpen }">
                  <StatusPanel
                    embedded
                    :open="runPanelOpen"
                    :log-count="state.logs.length"
                    @toggle="runPanelOpen = !runPanelOpen"
                  />
                  <LogConsole v-if="runPanelOpen" embedded />
                </div>
              </div>
              <div class="report-side">
                <ReportFilesPanel :category="reportCategory" :module="current" />
              </div>
            </div>
            <BottomBar />
          </template>

          <component v-else :is="currentView" />
        </div>
      </main>
    </div>
  </div>
</template>
