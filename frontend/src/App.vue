<script setup>
import { ref, onMounted, onUnmounted, computed, watch, nextTick, defineAsyncComponent } from 'vue'
import * as api from './api'
import { useStore, hasPage, isSuperadmin, showToast } from './store'
import { useRouteState } from './composables/useRouteState'
import { prefetchAnalytics } from './composables/useAnalytics'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from './composables/useScrollLock'
import Icon from './components/Icon.vue'
import TimeRangeCard from './components/TimeRangeCard.vue'
import StatusPanel from './components/StatusPanel.vue'
import LogConsole from './components/LogConsole.vue'
import ReportFilesPanel from './components/ReportFilesPanel.vue'
import ToastHost from './components/ToastHost.vue'
import Login from './components/Login.vue'

const asyncView = (loader) => defineAsyncComponent({
  loader,
  delay: 150,
  timeout: 15000
})

const viewLoaders = {
  dashboard: () => import('./views/Dashboard.vue'),
  business: () => import('./views/BusinessView.vue'),
  annual: () => import('./views/AnnualView.vue'),
  product: () => import('./views/ProductView.vue'),
  own_magazines: () => import('./views/OwnMagazinesView.vue'),
  silent_merchants: () => import('./views/SilentMerchantsView.vue'),
  user: () => import('./views/UserView.vue'),
  region: () => import('./views/RegionView.vue'),
  channel: () => import('./views/ChannelView.vue'),
  subscription: () => import('./views/SubscriptionView.vue'),
  pay: () => import('./views/PayView.vue'),
  school: () => import('./views/SchoolView.vue'),
  screen: () => import('./views/ScreenView.vue'),
  platform: () => import('./views/OpsPlatformView.vue'),
  users: () => import('./views/UsersView.vue'),
  targets: () => import('./views/TargetsAlertsView.vue'),
  tax: () => import('./views/TaxReport.vue'),
  detail: () => import('./views/MerchantDetail.vue'),
  finance: () => import('./views/FinanceExport.vue'),
  reconciliation: () => import('./views/ReconciliationView.vue')
}

const Dashboard = asyncView(viewLoaders.dashboard)
const BusinessView = asyncView(viewLoaders.business)
const AnnualView = asyncView(viewLoaders.annual)
const loadProductView = viewLoaders.product
const ProductView = asyncView(loadProductView)
const OwnMagazinesView = asyncView(viewLoaders.own_magazines)
const SilentMerchantsView = asyncView(viewLoaders.silent_merchants)
const UserView = asyncView(viewLoaders.user)
const RegionView = asyncView(viewLoaders.region)
const ChannelView = asyncView(viewLoaders.channel)
const SubscriptionView = asyncView(viewLoaders.subscription)
const PayView = asyncView(viewLoaders.pay)
const SchoolView = asyncView(viewLoaders.school)
const ScreenView = asyncView(viewLoaders.screen)
const OpsPlatformView = asyncView(viewLoaders.platform)
const UsersView = asyncView(viewLoaders.users)
const TargetsAlertsView = asyncView(viewLoaders.targets)
const TaxReport = asyncView(viewLoaders.tax)
const MerchantDetail = asyncView(viewLoaders.detail)
const FinanceExport = asyncView(viewLoaders.finance)
const ReconciliationView = asyncView(viewLoaders.reconciliation)

const { state, bootstrap, logout } = useStore()
const { routeView, navigateTo, syncFromHash, buildHash } = useRouteState()
const current = routeView
const mobileMenuOpen = ref(false)
const isMobile = ref(typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(max-width: 768px)').matches : false)

// 侧栏默认展开；769px~1024px 平板自动收起，手动切换后尊重用户选择
const sidebarCollapsed = ref(false)
const userToggledSidebar = ref(false)
let tabletMq = null
let desktopMq = null
let releaseMenuScroll = null
let releaseMenuEsc = null
let releaseMenuTrap = null
const sidebarRef = ref(null)
const menuToggleRef = ref(null)

function isMobileViewport() {
  return typeof window !== 'undefined' && window.matchMedia('(max-width: 768px)').matches
}
function syncTabletSidebar(e) {
  if (isMobileViewport() || userToggledSidebar.value) return
  sidebarCollapsed.value = Boolean(e.matches)
}
function syncDesktopMenu(e) {
  isMobile.value = !e.matches
  if (e.matches && mobileMenuOpen.value) mobileMenuOpen.value = false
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
  if (open) {
    if (!releaseMenuScroll) releaseMenuScroll = lockBodyScroll()
    if (!releaseMenuEsc) releaseMenuEsc = registerEscHandler(closeMobileMenu)
    if (!releaseMenuTrap) {
      releaseMenuTrap = createFocusTrap(() => sidebarRef.value)
      nextTick(() => {
        const target = sidebarRef.value?.querySelector('.nav-item, .sidebar-close-btn, button')
        if (target && typeof target.focus === 'function') {
          try { target.focus() } catch (_) {}
        }
      })
    }
  } else {
    if (releaseMenuEsc) { releaseMenuEsc(); releaseMenuEsc = null }
    if (releaseMenuTrap) { releaseMenuTrap(); releaseMenuTrap = null }
    if (releaseMenuScroll) {
      releaseMenuScroll()
      releaseMenuScroll = null
    }
    // 关闭抽屉后仅在移动端且未切往大屏时把焦点还给菜单按钮
    if (isMobile.value && current.value !== 'screen' && typeof document !== 'undefined' && menuToggleRef.value) {
      try { menuToggleRef.value.focus() } catch (_) {}
    }
  }
})

const ALL_NAV_GROUPS = [
  {
    key: 'analytics',
    title: '数据分析',
    items: [
      { key: 'dashboard', label: '运营概览', icon: 'grid' },
      { key: 'business', label: '经营分析', icon: 'chart' },
      { key: 'annual', label: '年度对比', icon: 'calendar' },
      { key: 'product', label: '商品分析', icon: 'box' },
      { key: 'own_magazines', label: '自研杂志', icon: 'book' },
      { key: 'user', label: '订阅用户', icon: 'users' },
      { key: 'region', label: '区域分析', icon: 'mapPin' },
      { key: 'channel', label: '渠道与退款', icon: 'layers' },
      { key: 'subscription', label: '期满续订', icon: 'refresh' },
      { key: 'pay', label: '支付转化', icon: 'wallet' },
      { key: 'school', label: '学校分析', icon: 'building' },
      { key: 'targets', label: '目标与预警', icon: 'target' },
      { key: 'silent_merchants', label: '沉默商户', icon: 'alert' },
      { key: 'screen', label: '监控大屏', icon: 'monitor' }
    ]
  },
  {
    key: 'ops',
    title: '平台运维',
    items: [
      { key: 'platform', label: '运维与审计', icon: 'server' },
      { key: 'users', label: '账号与权限', icon: 'shield' }
    ]
  },
  {
    key: 'reports',
    title: '报表与导出',
    items: [
      { key: 'tax', label: '税局报送', icon: 'file' },
      { key: 'detail', label: '商户明细对账', icon: 'receipt' },
      { key: 'finance', label: '财务对账导出', icon: 'file' },
      { key: 'reconciliation', label: '资金对账中心', icon: 'wallet' }
    ]
  }
]

const navGroups = computed(() => {
  return ALL_NAV_GROUPS
    .map(g => ({ ...g, items: g.items.filter(item => hasPage(item.key)) }))
    .filter(g => g.items.length > 0)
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
  if (state.user) {
    const targetHash = buildHash(view, query)
    if (redirected || window.location.hash !== targetHash) {
      window.history.replaceState(null, '', targetHash)
    }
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
  users: UsersView,
  silent_merchants: SilentMerchantsView,
  targets: TargetsAlertsView,
  tax: TaxReport,
  detail: MerchantDetail,
  finance: FinanceExport,
  reconciliation: ReconciliationView
})[current.value])

const currentNav = computed(() => visibleNav.value.find(n => n.key === current.value) || { label: '运营概览', icon: 'grid' })
const currentGroup = computed(() => navGroups.value.find(g => g.items.some(n => n.key === current.value)) || { title: '数据分析' })
/** 一级菜单分组折叠状态（持久化至 localStorage） */
const NAV_COLLAPSE_KEY = 'qrzd_nav_collapsed_groups'
function loadCollapsedGroups() {
  try {
    const raw = localStorage.getItem(NAV_COLLAPSE_KEY)
    const arr = raw ? JSON.parse(raw) : []
    return Array.isArray(arr) ? arr.filter(k => typeof k === 'string') : []
  } catch (_) {
    return []
  }
}
const collapsedGroups = ref(loadCollapsedGroups())
const isRailCollapsed = computed(() => !isMobile.value && sidebarCollapsed.value)
function isGroupCollapsed(key) {
  return collapsedGroups.value.includes(key)
}
function isGroupActive(group) {
  return group.items.some(n => n.key === current.value)
}
function saveCollapsedGroups(list) {
  try { localStorage.setItem(NAV_COLLAPSE_KEY, JSON.stringify(list)) } catch (_) {}
}
function toggleNavGroup(key) {
  if (isRailCollapsed.value) return
  const next = isGroupCollapsed(key)
    ? collapsedGroups.value.filter(k => k !== key)
    : [...collapsedGroups.value, key]
  collapsedGroups.value = next
  saveCollapsedGroups(next)
}
function ensureActiveGroupExpanded(viewKey) {
  const grp = navGroups.value.find(g => g.items.some(n => n.key === viewKey))
  if (grp && isGroupCollapsed(grp.key)) {
    const next = collapsedGroups.value.filter(k => k !== grp.key)
    collapsedGroups.value = next
    saveCollapsedGroups(next)
  }
}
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
function updateDocumentTitle() {
  if (typeof document === 'undefined') return
  document.title = `${currentNav.value?.label || '数据看板'} · 征订运营数据中心`
}
let routeBooted = false
watch(current, (v) => {
  updateDocumentTitle()
  hideNavTooltip()
  if (routeBooted) ensureActiveGroupExpanded(v)
  if (v === 'screen') {
    mobileMenuOpen.value = false
    runPanelOpen.value = false
  } else {
    if (!state.running) runPanelOpen.value = false
    if (typeof window !== 'undefined') window.scrollTo(0, 0)
  }
})

const navTooltip = ref({ visible: false, text: '', top: 0, left: 0 })
/** 收起态显示菜单项固定定位提示（侧栏固定 64px，横坐标锚定 74px） */
function showNavTooltip(label, ev) {
  if (!isRailCollapsed.value) return
  const el = ev?.currentTarget
  if (!el || typeof el.getBoundingClientRect !== 'function') return
  const rect = el.getBoundingClientRect()
  navTooltip.value = {
    visible: true,
    text: label,
    top: Math.round(rect.top + rect.height / 2),
    left: 74
  }
}
function hideNavTooltip() {
  if (navTooltip.value.visible) navTooltip.value.visible = false
}
function onGlobalTooltipEsc(e) {
  if (e && e.key === 'Escape') hideNavTooltip()
}
watch(isRailCollapsed, (collapsed) => {
  if (!collapsed) hideNavTooltip()
})

let prefetchTimer = null
function onNavPrefetch(key) {
  if (prefetchTimer) clearTimeout(prefetchTimer)
  prefetchTimer = setTimeout(() => {
    if (viewLoaders[key]) viewLoaders[key]().catch(() => {})
    if (key === 'product') {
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
function onNavItemEnter(item, ev) {
  onNavPrefetch(item.key)
  showNavTooltip(item.label, ev)
}
function onNavItemLeave() {
  cancelNavPrefetch()
  hideNavTooltip()
}

function navigate(key) {
  hideNavTooltip()
  if (state.user && !allowedKeys().includes(key)) return
  navigateTo(key, {})
  if (isMobileViewport()) closeMobileMenu()
}

function exitScreen() {
  navigateTo(defaultView(), {})
}

function onLogout() {
  closePwdModal(true)
  logout()
  current.value = 'dashboard'
  window.history.replaceState(null, '', '#/')
}

function onUnauthorized() {
  closePwdModal(true)
  logout()
  current.value = 'dashboard'
  if (typeof window !== 'undefined') window.history.replaceState(null, '', '#/')
}

watch(() => state.user, (u) => {
  if (u) {
    routeBooted = false
    syncView()
    updateDocumentTitle()
    nextTick(() => { routeBooted = true })
  } else {
    routeBooted = false
    current.value = 'dashboard'
    mobileMenuOpen.value = false
    runPanelOpen.value = false
  }
})

let resizeTooltipTimer = 0
function onResizeHideTooltip() {
  if (resizeTooltipTimer) return
  resizeTooltipTimer = requestAnimationFrame(() => {
    resizeTooltipTimer = 0
    hideNavTooltip()
  })
}
onMounted(() => {
  bootstrap()
  window.addEventListener('hashchange', onHashChange)
  window.addEventListener('qrzd:unauthorized', onUnauthorized)
  window.addEventListener('resize', onResizeHideTooltip)
  window.addEventListener('keydown', onGlobalTooltipEsc)
  if (typeof window !== 'undefined' && window.matchMedia) {
    tabletMq = window.matchMedia('(min-width: 769px) and (max-width: 1024px)')
    if (!isMobileViewport() && tabletMq.matches) sidebarCollapsed.value = true
    tabletMq.addEventListener?.('change', syncTabletSidebar)
    desktopMq = window.matchMedia('(min-width: 769px)')
    desktopMq.addEventListener?.('change', syncDesktopMenu)
  }
})
onUnmounted(() => {
  cancelNavPrefetch()
  hideNavTooltip()
  window.removeEventListener('hashchange', onHashChange)
  window.removeEventListener('qrzd:unauthorized', onUnauthorized)
  window.removeEventListener('resize', onResizeHideTooltip)
  if (resizeTooltipTimer) { cancelAnimationFrame(resizeTooltipTimer); resizeTooltipTimer = 0 }
  window.removeEventListener('keydown', onGlobalTooltipEsc)
  tabletMq?.removeEventListener?.('change', syncTabletSidebar)
  desktopMq?.removeEventListener?.('change', syncDesktopMenu)
  if (releaseMenuEsc) { releaseMenuEsc(); releaseMenuEsc = null }
  if (releaseMenuTrap) { releaseMenuTrap(); releaseMenuTrap = null }
  if (releaseMenuScroll) { releaseMenuScroll(); releaseMenuScroll = null }
  closePwdModal(true)
})

function avatarText() {
  const d = state.user?.name || state.user?.display || state.user?.username || ''
  return d.slice(0, 1)
}

// ===== 顶栏自助修改密码弹窗 =====
const pwdOpen = ref(false)
const pwdOld = ref('')
const pwdNew = ref('')
const pwdConfirm = ref('')
const pwdError = ref('')
const pwdSaving = ref(false)
const pwdDialogRef = ref(null)
const pwdOldRef = ref(null)
let releasePwdScroll = null
let releasePwdEsc = null
let releasePwdTrap = null
let pwdPrevFocus = null
let pwdDownOnMask = false

function openPwdModal() {
  pwdOld.value = ''
  pwdNew.value = ''
  pwdConfirm.value = ''
  pwdError.value = ''
  pwdPrevFocus = typeof document !== 'undefined' ? document.activeElement : null
  pwdOpen.value = true
  if (!releasePwdScroll) releasePwdScroll = lockBodyScroll()
  if (!releasePwdEsc) releasePwdEsc = registerEscHandler(() => closePwdModal())
  if (!releasePwdTrap) releasePwdTrap = createFocusTrap(() => pwdDialogRef.value)
  nextTick(() => pwdOldRef.value?.focus?.())
}

function closePwdModal(force = false) {
  if (!force && pwdSaving.value) return
  pwdOpen.value = false
  pwdOld.value = ''
  pwdNew.value = ''
  pwdConfirm.value = ''
  pwdError.value = ''
  if (releasePwdTrap) { releasePwdTrap(); releasePwdTrap = null }
  if (releasePwdEsc) { releasePwdEsc(); releasePwdEsc = null }
  if (releasePwdScroll) { releasePwdScroll(); releasePwdScroll = null }
  const containerEl = pwdDialogRef.value
  const shouldRestore = !containerEl || containerEl.contains(document.activeElement) || document.activeElement === document.body
  if (shouldRestore && pwdPrevFocus?.isConnected && typeof pwdPrevFocus.focus === 'function') {
    try { pwdPrevFocus.focus() } catch (_) {}
  }
  pwdPrevFocus = null
}

function onPwdMaskDown(e) { pwdDownOnMask = e.target === e.currentTarget }
function onPwdMaskClick(e) {
  const ok = pwdDownOnMask && e.target === e.currentTarget
  pwdDownOnMask = false
  if (ok) closePwdModal()
}

async function submitChangePassword() {
  if (pwdSaving.value) return
  pwdError.value = ''
  if (!pwdOld.value) { pwdError.value = '请输入原密码'; return }
  if (pwdNew.value.length < 8 || pwdNew.value.length > 64) { pwdError.value = '新密码长度须在 8-64 位之间'; return }
  if (pwdNew.value !== pwdConfirm.value) { pwdError.value = '两次输入的新密码不一致'; return }
  if (pwdNew.value === pwdOld.value) { pwdError.value = '新密码不能与原密码相同'; return }
  pwdSaving.value = true
  try {
    const r = await api.changePassword(pwdOld.value, pwdNew.value)
    if (r && r.token) api.replaceToken(r.token)
    if (r && r.user) state.user = r.user
    showToast('密码已更新，旧会话已失效', 'success')
    closePwdModal(true)
  } catch (e) {
    pwdError.value = e.message || '修改密码失败'
  } finally {
    pwdSaving.value = false
  }
}
</script>

<template>
  <div v-if="!state.authReady" class="boot-loading">
    <div class="boot-brand">
      <div class="boot-logo"><Icon name="chart" :size="22" /></div>
      <div class="boot-bars" aria-hidden="true">
        <i></i><i></i><i></i>
      </div>
      <span>正在加载征订运营数据中心…</span>
    </div>
  </div>

  <Login v-else-if="!state.user" />

  <Transition v-else-if="current === 'screen'" name="fade" mode="out-in">
    <ScreenView @exit="exitScreen" />
  </Transition>

  <div v-else class="app-shell" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <Transition name="fade">
      <div v-if="mobileMenuOpen" class="sidebar-mask" @click="closeMobileMenu"></div>
    </Transition>
    <aside ref="sidebarRef" class="sidebar" :class="{ open: mobileMenuOpen }" :inert="isMobile && !mobileMenuOpen" :role="mobileMenuOpen ? 'dialog' : undefined" :aria-modal="mobileMenuOpen ? 'true' : undefined" aria-label="导航菜单" @click="onSidebarClick">
      <div class="brand">
        <div class="brand-logo" aria-hidden="true">
          <Icon name="chart" :size="17" />
        </div>
        <div class="brand-text">
          <b>征订运营数据中心</b>
          <span>数据看板</span>
        </div>
        <button class="sidebar-close-btn" type="button" title="关闭菜单" aria-label="关闭菜单" @click="closeMobileMenu">
          <Icon name="close" :size="16" />
        </button>
      </div>

      <div class="sidebar-top">
        <button class="sidebar-collapse-btn" type="button"
          :title="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
          :aria-label="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
          :aria-expanded="!sidebarCollapsed"
          @click="toggleSidebar"
        >
          <Icon :name="sidebarCollapsed ? 'sidebarExpand' : 'sidebarCollapse'" :size="16" />
          <span class="sidebar-collapse-text">{{ sidebarCollapsed ? '展开侧栏' : '收起侧栏' }}</span>
        </button>
      </div>

      <nav class="sidebar-nav" aria-label="主导航" @scroll.passive="hideNavTooltip">
        <div v-for="g in navGroups" :key="g.key" class="nav-section-group">
          <button
            type="button"
            class="nav-section-title"
            :class="{ collapsed: !isRailCollapsed && isGroupCollapsed(g.key), 'has-active': isGroupActive(g) }"
            :aria-expanded="isRailCollapsed ? 'true' : String(!isGroupCollapsed(g.key))"
            :aria-controls="`nav-group-${g.key}`"
            :title="g.title"
            @click="toggleNavGroup(g.key)"
          >
            <span class="nav-section-label">
              {{ g.title }}
              <span v-if="isGroupCollapsed(g.key) && isGroupActive(g)" class="nav-section-dot" aria-hidden="true"></span>
            </span>
            <Icon name="chevron" :size="12" class="nav-section-chevron" />
          </button>
          <div
            :id="`nav-group-${g.key}`"
            class="nav-section-items"
            :class="{ collapsed: !isRailCollapsed && isGroupCollapsed(g.key) }"
            :inert="!isRailCollapsed && isGroupCollapsed(g.key)"
          >
            <div class="nav-section-items-inner">
              <button
                type="button"
                v-for="n in g.items" :key="n.key"
                class="nav-item" :class="{ active: current === n.key }"
                @click="navigate(n.key)"
                @mouseenter="onNavItemEnter(n, $event)"
                @mouseleave="onNavItemLeave"
                @focus="onNavItemEnter(n, $event)"
                @blur="onNavItemLeave"
              >
                <Icon :name="n.icon" :size="16" />
                <span class="nav-label">{{ n.label }}</span>
                <span v-if="n.badge" class="badge">{{ n.badge }}</span>
              </button>
            </div>
          </div>
        </div>
      </nav>
      <div v-if="isMobile" class="sidebar-mobile-foot">
        <button class="sidebar-mobile-pwd-btn" type="button" @click="closeMobileMenu(); openPwdModal()">
          <Icon name="lock" :size="16" />
          <span>修改密码</span>
        </button>
      </div>
    </aside>

    <Teleport to="body">
      <Transition name="tooltip-pop">
        <div
          v-if="navTooltip.visible"
          class="sidebar-nav-tooltip"
          aria-hidden="true"
          :style="{ top: navTooltip.top + 'px', left: navTooltip.left + 'px' }"
        >{{ navTooltip.text }}</div>
      </Transition>
    </Teleport>

    <div class="main-wrap">
      <header class="topbar">
        <div class="topbar-inner">
          <button ref="menuToggleRef" class="menu-toggle-btn" type="button" :title="mobileMenuOpen ? '关闭菜单' : '打开菜单'" :aria-label="mobileMenuOpen ? '关闭菜单' : '打开菜单'" @click="openMobileMenu">
            <Icon name="menu" :size="18" />
          </button>
          <div class="topbar-title-group">
            <span class="crumb-group">{{ currentGroup.title }}</span>
            <span class="crumb-sep" aria-hidden="true">›</span>
            <h1>{{ currentNav.label }}</h1>
          </div>
          <div class="topbar-right">
            <span class="env-dot" :class="{ running: state.running }">
              <i></i>{{ state.running ? '任务执行中' : '系统就绪' }}
            </span>
            <div class="topbar-user">
              <span class="user-avatar">{{ avatarText() }}</span>
              <div class="user-meta">
                <b>{{ state.user.name || state.user.display }} <span v-if="isSuperadmin()" class="sa-badge">超管</span></b>
                <span>{{ state.user.role_label }} · {{ state.user.username }}</span>
              </div>
              <button class="btn-logout btn-pwd-entry" type="button" @click="openPwdModal">修改密码</button>
              <button class="btn-logout" type="button" @click="onLogout">退出</button>
            </div>
          </div>
        </div>
      </header>

      <main class="content">
        <Transition name="view-fade" mode="out-in">
          <div v-if="!visibleNav.length" class="card empty-perm-card" key="no-perm">
            <h2>暂无已授权菜单</h2>
            <p>当前账号尚未分配任何菜单权限，请联系超级管理员在「账号与权限」中配置。</p>
          </div>
          <div v-else class="content-inner" :key="current">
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
                    <div class="log-collapse" :class="{ open: runPanelOpen }" :aria-hidden="!runPanelOpen" :inert="!runPanelOpen || undefined">
                      <div class="log-collapse-inner">
                        <LogConsole embedded />
                      </div>
                    </div>
                  </div>
                </div>
                <div class="report-side">
                  <ReportFilesPanel :category="reportCategory" :module="current" />
                </div>
              </div>
            </template>

            <component v-else :is="currentView" />
          </div>
        </Transition>
      </main>
    </div>
  </div>

  <ToastHost />

  <Teleport to="body">
    <Transition name="modal-scale">
      <div v-if="pwdOpen" class="pwd-mask" @mousedown="onPwdMaskDown" @click="onPwdMaskClick">
        <div ref="pwdDialogRef" class="pwd-dialog card modal-panel" role="dialog" aria-modal="true" aria-label="修改密码">
          <div class="pwd-head">
            <div class="card-title"><Icon name="lock" :size="16" />修改密码</div>
            <button class="btn-mini" type="button" :disabled="pwdSaving" @click="closePwdModal()">关闭</button>
          </div>
          <Transition name="slide-down">
            <div v-if="pwdError" class="error-banner" role="alert">{{ pwdError }}</div>
          </Transition>
          <form class="pwd-form" @submit.prevent="submitChangePassword">
            <label class="pwd-field">
              <span>原密码</span>
              <input ref="pwdOldRef" v-model="pwdOld" class="ipt" type="password" autocomplete="current-password" :disabled="pwdSaving" />
            </label>
            <label class="pwd-field">
              <span>新密码（8-64 位）</span>
              <input v-model="pwdNew" class="ipt" type="password" autocomplete="new-password" :disabled="pwdSaving" />
            </label>
            <label class="pwd-field">
              <span>确认新密码</span>
              <input v-model="pwdConfirm" class="ipt" type="password" autocomplete="new-password" :disabled="pwdSaving" />
            </label>
            <div class="pwd-actions">
              <button class="btn-outline" type="button" :disabled="pwdSaving" @click="closePwdModal()">取消</button>
              <button class="btn-primary" type="submit" :disabled="pwdSaving" :aria-busy="pwdSaving">
                <Icon v-if="pwdSaving" name="spin" :size="14" class="spin-icon" />
                {{ pwdSaving ? '提交中…' : '确认修改' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.crumb-group { font-size: 12px; color: var(--text-muted); white-space: nowrap; }
.crumb-sep { color: var(--text-faint); font-size: 13px; }
.sa-badge {
  display: inline-block;
  margin-left: 4px;
  padding: 0 6px;
  font-size: 11px;
  font-weight: 600;
  border-radius: var(--radius-pill);
  background: var(--role-super-bg);
  color: var(--role-super-text);
  vertical-align: middle;
}
.btn-pwd-entry {
  border-color: transparent;
  background: transparent;
  color: var(--text-sub);
}
.btn-pwd-entry:hover {
  border-color: var(--border);
  background: var(--surface-subtle);
  color: var(--primary);
}
.empty-perm-card { text-align: center; padding: 48px 24px; color: var(--text-sub); }
.empty-perm-card h2 { margin: 0 0 8px; font-size: 16px; color: var(--text-main); }
.empty-perm-card p { margin: 0; font-size: 13px; }
.pwd-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  background: var(--overlay-bg);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.pwd-dialog { width: min(420px, 100%); padding: 20px; box-shadow: var(--shadow-modal); }
.pwd-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.pwd-head .card-title { margin-bottom: 0; }
.pwd-form { display: flex; flex-direction: column; gap: 12px; }
.pwd-field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--text-sub); font-weight: 500; }
.pwd-field .ipt { height: var(--control-h-md); }
.pwd-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 4px; }
.sidebar-mobile-foot {
  padding: 10px 12px;
  border-top: 1px solid var(--border-subtle);
  flex-shrink: 0;
}
.sidebar-mobile-pwd-btn {
  width: 100%;
  height: var(--control-h-md);
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--card-bg);
  color: var(--text-sub);
  font-size: 13px;
  cursor: pointer;
}
.sidebar-mobile-pwd-btn:active { transform: scale(0.985); }
.log-collapse {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  pointer-events: none;
  transition: grid-template-rows 220ms var(--ease-out-expo), opacity 180ms var(--ease-out-expo);
}
.log-collapse.open {
  grid-template-rows: 1fr;
  opacity: 1;
  pointer-events: auto;
  flex: 1;
  min-height: 0;
}
.log-collapse-inner {
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
@media (max-width: 768px) {
  .crumb-group, .crumb-sep, .btn-pwd-entry { display: none; }
  .pwd-mask { align-items: flex-end; padding: 0; }
  .pwd-dialog { width: 100%; border-radius: var(--radius-modal) var(--radius-modal) 0 0; padding-bottom: calc(20px + env(safe-area-inset-bottom)); }
}
</style>
