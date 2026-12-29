<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { useStore, showToast, isSuperadmin } from '../store'
import { lockBodyScroll, registerEscHandler, createFocusTrap } from '../composables/useScrollLock'
import { clearAnalyticsCache } from '../composables/useAnalytics'
import { copyToClipboard } from '../utils/clipboard'

const { state } = useStore()
const actorIsSuper = computed(() => isSuperadmin())
const actorUsername = computed(() => String(state.user?.username || '').toLowerCase())
const actorPages = computed(() => new Set(state.user?.pages || []))

const loading = ref(false)
const error = ref('')
const items = ref([])
const total = ref(0)
const summary = ref({ total: 0, active: 0, disabled: 0, superadmin: 0, active_superadmin: 0 })
const menuCatalog = ref([])
const menuPresets = ref([])
const togglingIds = ref(new Set())

const query = ref('')
const page = ref(1)
const pageSize = ref(20)
let searchTimer = null
let reqSeq = 0

const menuLabelMap = computed(() => {
  const m = {}
  for (const it of menuCatalog.value) m[it.key] = it.label
  return m
})

const groupedCatalog = computed(() => {
  const order = ['analytics', 'ops', 'reports']
  const groups = {}
  for (const it of menuCatalog.value) {
    if (!groups[it.group]) {
      groups[it.group] = { key: it.group, label: it.group_label || it.group, items: [] }
    }
    groups[it.group].items.push(it)
  }
  return order.map(k => groups[k]).filter(Boolean)
})

const allMenuKeys = computed(() => menuCatalog.value.map(m => m.key))
const totalPages = computed(() => Math.max(1, Math.ceil((total.value || 0) / pageSize.value)))

async function loadUsers() {
  const mySeq = ++reqSeq
  loading.value = true
  error.value = ''
  try {
    const r = await api.getUsers({
      q: query.value.trim(),
      page: page.value,
      page_size: pageSize.value
    })
    if (mySeq !== reqSeq) return
    items.value = r.items || []
    total.value = r.total || 0
    summary.value = r.summary || { total: 0, active: 0, disabled: 0, superadmin: 0, active_superadmin: 0 }
    menuCatalog.value = r.menu_catalog || []
    menuPresets.value = r.menu_presets || []
  } catch (e) {
    if (mySeq !== reqSeq) return
    error.value = e.message || '用户列表加载失败'
  } finally {
    if (mySeq === reqSeq) loading.value = false
  }
}

function onSearchInput() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 1
    loadUsers()
  }, 300)
}

function clearSearch() {
  if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }
  query.value = ''
  page.value = 1
  loadUsers()
}

function onPageSizeChange(e) {
  const next = Number(e.target.value) || 20
  if (next === pageSize.value) return
  pageSize.value = next
  page.value = 1
  loadUsers()
}

function goPage(p) {
  const next = Math.max(1, Math.min(totalPages.value, p))
  if (next === page.value) return
  page.value = next
  loadUsers()
}

function isSelf(row) {
  return String(row.username || '').toLowerCase() === actorUsername.value
}

function isBuiltinAdmin(row) {
  return String(row.username || '').toLowerCase() === 'admin' && !!row.is_superadmin
}

function isLastActiveSuper(row) {
  if (!row.is_superadmin || row.status !== 1) return false
  if (typeof summary.value.active_superadmin === 'number') {
    return summary.value.active_superadmin <= 1
  }
  return summary.value.superadmin <= 1
}

function canEditRow(row) {
  if (row.is_superadmin && !actorIsSuper.value) return false
  return true
}

function disableToggleReason(row) {
  if (!canEditRow(row)) return '无权修改超级管理员账号'
  if (row.status === 1 && isSelf(row)) return '不能禁用当前登录账号自身'
  if (row.status === 1 && isLastActiveSuper(row)) return '不能禁用最后一个启用态超级管理员'
  return ''
}

function deleteDisableReason(row) {
  if (!canEditRow(row)) return '无权删除超级管理员账号'
  if (isBuiltinAdmin(row)) return '不能删除系统内置超级管理员'
  if (isSelf(row)) return '不能删除当前登录账号自身'
  if (row.status === 1 && isLastActiveSuper(row)) return '不能删除最后一个启用态超级管理员'
  return ''
}

function generateStrongPassword() {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%&*'
  const buf = new Uint32Array(12)
  crypto.getRandomValues(buf)
  return Array.from(buf, n => chars[n % chars.length]).join('')
}

// ===== 弹窗通用焦点与遮罩控制 =====
const formOpen = ref(false)
const formMode = ref('create') // 'create' | 'edit' | 'perms'
const formSaving = ref(false)
const formError = ref('')
const showInitPwd = ref(false)
const editingId = ref(null)
const formDialogRef = ref(null)
const formFirstInputRef = ref(null)
const formDisplayNameRef = ref(null)
const formCloseBtnRef = ref(null)

const form = ref({
  username: '',
  display_name: '',
  password: '',
  remark: '',
  status: 1,
  is_superadmin: false,
  menu_permissions: []
})

const resetOpen = ref(false)
const resetTarget = ref(null)
const resetPasswordVal = ref('')
const resetError = ref('')
const resetSaving = ref(false)
const resetDialogRef = ref(null)
const resetInputRef = ref(null)

const deleteOpen = ref(false)
const deleteTarget = ref(null)
const deleteError = ref('')
const deleteSaving = ref(false)
const deleteDialogRef = ref(null)
const deleteCancelRef = ref(null)

let releaseScroll = null
let releaseEsc = null
let releaseTrap = null
let prevFocusEl = null
let activeDialogGetter = null
let downOnMask = false

function acquireModalAids(getEl, onClose, focusTarget) {
  releaseModalAids(false)
  activeDialogGetter = getEl
  prevFocusEl = typeof document !== 'undefined' ? document.activeElement : null
  if (!releaseScroll) releaseScroll = lockBodyScroll()
  if (!releaseEsc) releaseEsc = registerEscHandler(() => onClose())
  if (!releaseTrap) releaseTrap = createFocusTrap(getEl)
  nextTick(() => focusTarget.value?.focus?.())
}

function releaseModalAids(restoreFocus = true) {
  const containerEl = activeDialogGetter ? activeDialogGetter() : null
  activeDialogGetter = null
  if (releaseTrap) { releaseTrap(); releaseTrap = null }
  if (releaseEsc) { releaseEsc(); releaseEsc = null }
  if (releaseScroll) { releaseScroll(); releaseScroll = null }
  const shouldRestore = !containerEl || containerEl.contains(document.activeElement) || document.activeElement === document.body
  if (restoreFocus && shouldRestore && prevFocusEl?.isConnected && typeof prevFocusEl.focus === 'function') {
    try { prevFocusEl.focus() } catch (_) {}
  }
  prevFocusEl = null
}

function onMaskMouseDown(e) {
  downOnMask = e.target === e.currentTarget
}

function onFormMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) closeFormModal()
}

function onResetMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) closeResetModal()
}

function onDeleteMaskClick(e) {
  const shouldClose = downOnMask && e.target === e.currentTarget
  downOnMask = false
  if (shouldClose) closeDeleteModal()
}

function openCreateModal() {
  formMode.value = 'create'
  editingId.value = null
  formError.value = ''
  showInitPwd.value = false
  form.value = {
    username: '',
    display_name: '',
    password: '',
    remark: '',
    status: 1,
    is_superadmin: false,
    menu_permissions: []
  }
  formOpen.value = true
  acquireModalAids(() => formDialogRef.value, closeFormModal, formFirstInputRef)
}

function openEditModal(row, mode = 'edit') {
  formMode.value = mode
  editingId.value = row.id
  formError.value = ''
  showInitPwd.value = false
  form.value = {
    username: row.username,
    display_name: row.display_name || '',
    password: '',
    remark: row.remark || '',
    status: row.status,
    is_superadmin: !!row.is_superadmin,
    menu_permissions: [...(row.menu_permissions || [])]
  }
  formOpen.value = true
  const initialFocus = mode === 'perms' ? formCloseBtnRef : formDisplayNameRef
  acquireModalAids(() => formDialogRef.value, closeFormModal, initialFocus)
}

function closeFormModal(force = false) {
  if (!force && formSaving.value) return
  formOpen.value = false
  form.value.password = ''
  showInitPwd.value = false
  releaseModalAids()
}

function applyPreset(pages) {
  if (actorIsSuper.value) {
    form.value.menu_permissions = [...pages]
  } else {
    form.value.menu_permissions = pages.filter(k => actorPages.value.has(k))
  }
}

function canToggleMenuKey(key) {
  return actorIsSuper.value || actorPages.value.has(key)
}

function toggleMenuKey(key) {
  if (!canToggleMenuKey(key)) return
  const set = new Set(form.value.menu_permissions)
  if (set.has(key)) set.delete(key)
  else set.add(key)
  form.value.menu_permissions = allMenuKeys.value.filter(k => set.has(k))
}

function groupKeys(group) {
  return group.items.map(i => i.key).filter(k => canToggleMenuKey(k))
}

function isGroupAllSelected(group) {
  const keys = groupKeys(group)
  if (!keys.length) return false
  return keys.every(k => form.value.menu_permissions.includes(k))
}

function isGroupIndeterminate(group) {
  const keys = groupKeys(group)
  if (!keys.length) return false
  const count = keys.filter(k => form.value.menu_permissions.includes(k)).length
  return count > 0 && count < keys.length
}

function toggleGroup(group) {
  const keys = groupKeys(group)
  if (!keys.length) return
  const set = new Set(form.value.menu_permissions)
  const allOn = keys.every(k => set.has(k))
  for (const k of keys) {
    if (allOn) set.delete(k)
    else set.add(k)
  }
  form.value.menu_permissions = allMenuKeys.value.filter(k => set.has(k))
}

const formTitle = computed(() => {
  if (formMode.value === 'create') return '开通新账号'
  if (formMode.value === 'perms') return `配置菜单权限 · ${form.value.username}`
  return `编辑账号 · ${form.value.username}`
})

async function submitForm() {
  if (formSaving.value) return
  formError.value = ''
  if (formMode.value !== 'perms' && !/^[a-zA-Z0-9._-]{3,32}$/.test(form.value.username.trim())) {
    formError.value = '账号须为 3-32 位字母、数字、点、下划线或短横线'
    return
  }
  if (formMode.value === 'create' && (form.value.password.length < 8 || form.value.password.length > 64)) {
    formError.value = '初始密码长度须在 8-64 位之间'
    return
  }
  if (formMode.value === 'create' && (!/[A-Za-z]/.test(form.value.password) || !/\d/.test(form.value.password))) {
    formError.value = '密码须同时包含字母和数字'
    return
  }
  formSaving.value = true
  try {
    if (formMode.value === 'create') {
      await api.createUser({
        username: form.value.username.trim(),
        display_name: form.value.display_name.trim(),
        password: form.value.password,
        is_superadmin: false,
        status: 1,
        menu_permissions: form.value.menu_permissions,
        remark: form.value.remark.trim()
      })
      showToast(`已开通账号 ${form.value.username.trim()}`, 'success')
    } else {
      const payload = {
        display_name: form.value.display_name.trim(),
        menu_permissions: form.value.is_superadmin ? allMenuKeys.value : form.value.menu_permissions,
        remark: form.value.remark.trim()
      }
      if (formMode.value === 'edit') payload.username = form.value.username.trim()
      const res = await api.updateUser(editingId.value, payload)
      if (res?.token) api.replaceToken(res.token)
      if (res?.user) {
        state.user = res.user
        clearAnalyticsCache()
      } else if (res?.item && String(res.item.username || '').toLowerCase() === actorUsername.value && state.user) {
        state.user = {
          ...state.user,
          username: res.item.username,
          name: res.item.display_name || res.item.username,
          display: res.item.display_name || res.item.username,
          is_superadmin: !!res.item.is_superadmin,
          pages: [...(res.item.menu_permissions || [])]
        }
        clearAnalyticsCache()
      }
      showToast(`已更新账号 ${res?.item?.username || form.value.username.trim()}`, 'success')
    }
    closeFormModal(true)
    loadUsers()
  } catch (e) {
    formError.value = e.message || '保存失败'
  } finally {
    formSaving.value = false
  }
}

async function toggleUserStatus(row) {
  const reason = disableToggleReason(row)
  if (reason || togglingIds.value.has(row.id)) return
  const nextStatus = row.status === 1 ? 0 : 1
  const nextSet = new Set(togglingIds.value)
  nextSet.add(row.id)
  togglingIds.value = nextSet
  try {
    const res = await api.updateUser(row.id, { status: nextStatus })
    if (res?.item && String(res.item.username || '').toLowerCase() === actorUsername.value && state.user) {
      state.user = {
        ...state.user,
        name: res.item.display_name || res.item.username,
        display: res.item.display_name || res.item.username,
        is_superadmin: !!res.item.is_superadmin,
        pages: [...(res.item.menu_permissions || [])]
      }
      clearAnalyticsCache()
    }
    showToast(`已${nextStatus === 1 ? '启用' : '禁用'}账号 ${row.username}`, 'success')
    loadUsers()
  } catch (e) {
    showToast(e.message || '状态变更失败', 'error')
  } finally {
    const doneSet = new Set(togglingIds.value)
    doneSet.delete(row.id)
    togglingIds.value = doneSet
  }
}

function openResetModal(row) {
  if (!canEditRow(row)) return
  resetTarget.value = row
  resetPasswordVal.value = ''
  resetError.value = ''
  resetOpen.value = true
  acquireModalAids(() => resetDialogRef.value, closeResetModal, resetInputRef)
}

function closeResetModal(force = false) {
  if (!force && resetSaving.value) return
  resetOpen.value = false
  resetPasswordVal.value = ''
  resetTarget.value = null
  releaseModalAids()
}

async function copyText(text) {
  const ok = await copyToClipboard(text)
  showToast(ok ? '已复制密码到剪贴板' : '复制失败，请手动复制', ok ? 'info' : 'error')
}

async function submitResetPassword() {
  if (resetSaving.value || !resetTarget.value) return
  resetError.value = ''
  if (resetPasswordVal.value.length < 8 || resetPasswordVal.value.length > 64) {
    resetError.value = '新密码长度须在 8-64 位之间'
    return
  }
  if (!/[A-Za-z]/.test(resetPasswordVal.value) || !/\d/.test(resetPasswordVal.value)) {
    resetError.value = '密码须同时包含字母和数字'
    return
  }
  resetSaving.value = true
  try {
    await api.resetUserPassword(resetTarget.value.id, resetPasswordVal.value)
    showToast(`已重置 ${resetTarget.value.username} 密码，该账号旧会话已强制下线`, 'success')
    closeResetModal(true)
  } catch (e) {
    resetError.value = e.message || '重置密码失败'
  } finally {
    resetSaving.value = false
  }
}

function openDeleteModal(row) {
  if (deleteDisableReason(row)) return
  deleteTarget.value = row
  deleteError.value = ''
  deleteOpen.value = true
  acquireModalAids(() => deleteDialogRef.value, closeDeleteModal, deleteCancelRef)
}

function closeDeleteModal(force = false) {
  if (!force && deleteSaving.value) return
  deleteOpen.value = false
  releaseModalAids()
}

async function submitDeleteUser() {
  if (deleteSaving.value || !deleteTarget.value) return
  deleteSaving.value = true
  deleteError.value = ''
  try {
    const uname = deleteTarget.value.username
    await api.deleteUser(deleteTarget.value.id)
    showToast(`已删除账号 ${uname}`, 'success')
    closeDeleteModal(true)
    if (items.value.length === 1 && page.value > 1) page.value -= 1
    loadUsers()
  } catch (e) {
    deleteError.value = e.message || '删除账号失败'
  } finally {
    deleteSaving.value = false
  }
}

onMounted(() => loadUsers())
onUnmounted(() => {
  if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }
  releaseModalAids(false)
})
</script>

<template>
  <div class="analytics-page users-page">
    <Transition name="slide-down">
      <div v-if="error" class="error-banner" role="alert">{{ error }}</div>
    </Transition>

    <div class="kpi-grid four">
      <KpiCard label="总账号数" :value="summary.total" unit="个" icon="users" :stagger-index="0" />
      <KpiCard label="启用中" :value="summary.active" unit="个" icon="check" tone="ok" :stagger-index="1" />
      <KpiCard label="已禁用" :value="summary.disabled" unit="个" icon="lock" tone="neutral" :stagger-index="2" />
      <KpiCard label="超级管理员" :value="summary.superadmin" unit="个" icon="shield" tone="primary" :stagger-index="3" />
    </div>

    <div class="card">
      <div class="users-toolbar">
        <div class="users-search-wrap">
          <div class="users-search-box">
            <input
              v-model="query"
              class="ipt users-search"
              type="text"
              aria-label="搜索账号、姓名或备注"
              placeholder="搜索账号、姓名或备注"
              @input="onSearchInput"
              @keyup.enter="if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }; page = 1; loadUsers()"
            />
            <button v-if="query" class="users-search-clear" type="button" aria-label="清空搜索" @click="clearSearch">×</button>
          </div>
        </div>
        <button class="btn-primary" type="button" @click="openCreateModal">
          <Icon name="plus" :size="14" />开通账号
        </button>
      </div>

      <Transition name="panel-reveal" mode="out-in">
        <SkeletonBlock v-if="loading && !items.length" key="users-skel" preset="table" height="220px" />
        <EmptyState v-else-if="error" key="users-err" tone="error" title="账号列表加载失败" :description="error" retry @retry="loadUsers" />
        <EmptyState v-else-if="!items.length" key="users-empty" compact title="暂无匹配账号" description="可调整筛选条件或点击右上角开通新账号" />
        <div v-else key="users-table" class="table-scroll table-sticky-first" :class="{ 'is-refetching': loading }">
        <table class="data-table users-table">
          <thead>
            <tr>
              <th>账号</th>
              <th>姓名</th>
              <th>身份与菜单权限</th>
              <th>状态</th>
              <th>最近登录</th>
              <th>备注</th>
              <th class="col-actions">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in items" :key="row.id">
              <td class="mono">
                <span class="user-cell-name">{{ row.username }}</span>
                <span v-if="isSelf(row)" class="tag-self">当前</span>
              </td>
              <td>{{ row.display_name || '—' }}</td>
              <td>
                <div class="perm-cell">
                  <span v-if="row.is_superadmin" class="perm-badge is-super">全部权限 · 超级管理员</span>
                  <template v-else>
                    <span class="perm-count mono">已授权 {{ (row.menu_permissions || []).length }}/{{ menuCatalog.length || 19 }} 项</span>
                    <div class="perm-pills">
                      <span
                        v-for="pk in (row.menu_permissions || []).slice(0, 3)"
                        :key="pk"
                        class="perm-pill"
                      >{{ menuLabelMap[pk] || pk }}</span>
                      <span v-if="(row.menu_permissions || []).length > 3" class="perm-pill more">
                        +{{ row.menu_permissions.length - 3 }}
                      </span>
                    </div>
                  </template>
                </div>
              </td>
              <td>
                <span class="status-pill" :class="row.status === 1 ? 'is-ok' : 'is-off'">
                  {{ row.status === 1 ? '启用' : '禁用' }}
                </span>
              </td>
              <td class="mono text-muted">{{ row.last_login_at || '从未登录' }}</td>
              <td class="text-muted col-remark" :title="row.remark">{{ row.remark || '—' }}</td>
              <td class="col-actions">
                <span v-if="isBuiltinAdmin(row)" class="text-muted builtin-hint" title="内置超级管理员拥有全部权限，如需改密请使用右上角「修改密码」">系统内置</span>
                <div v-else class="row-actions">
                  <button
                    class="btn-mini"
                    type="button"
                    :disabled="!canEditRow(row)"
                    :title="canEditRow(row) ? '配置菜单权限' : '无权修改超级管理员账号'"
                    @click="openEditModal(row, 'perms')"
                  >权限</button>
                  <button
                    class="btn-mini"
                    type="button"
                    :disabled="!canEditRow(row)"
                    @click="openEditModal(row, 'edit')"
                  >编辑</button>
                  <button
                    class="btn-mini"
                    type="button"
                    :disabled="!canEditRow(row)"
                    @click="openResetModal(row)"
                  >重置密码</button>
                  <button
                    class="btn-mini"
                    :class="row.status === 1 ? 'btn-danger-ghost' : 'btn-ok-ghost'"
                    type="button"
                    :disabled="!!disableToggleReason(row) || togglingIds.has(row.id)"
                    :title="disableToggleReason(row) || (row.status === 1 ? '禁用该账号' : '启用该账号')"
                    @click="toggleUserStatus(row)"
                  >{{ togglingIds.has(row.id) ? '处理中…' : (row.status === 1 ? '禁用' : '启用') }}</button>
                  <button
                    class="btn-mini btn-danger-ghost"
                    type="button"
                    :disabled="!!deleteDisableReason(row)"
                    :title="deleteDisableReason(row) || '删除该账号'"
                    @click="openDeleteModal(row)"
                  >删除</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      </Transition>

      <div v-if="total > 0" class="users-pager">
        <span class="text-muted mono">共 {{ total }} 条 · 第 {{ page }}/{{ totalPages }} 页</span>
        <div class="pager-btns">
          <select class="btn-mini mono" aria-label="每页条数" :value="pageSize" @change="onPageSizeChange">
            <option :value="10">10 / 页</option>
            <option :value="20">20 / 页</option>
            <option :value="50">50 / 页</option>
          </select>
          <button class="btn-mini" type="button" :disabled="page <= 1 || loading" @click="goPage(page - 1)">上一页</button>
          <button class="btn-mini" type="button" :disabled="page >= totalPages || loading" @click="goPage(page + 1)">下一页</button>
        </div>
      </div>
    </div>

    <!-- 开通 / 编辑 / 配置权限弹窗 -->
    <Teleport to="body">
      <Transition name="modal-scale">
        <div v-if="formOpen" class="u-mask" @mousedown="onMaskMouseDown" @click="onFormMaskClick">
          <form ref="formDialogRef" class="u-dialog card modal-panel" role="dialog" aria-modal="true" :aria-label="formTitle" @submit.prevent="submitForm">
            <div class="u-dialog-head">
              <div class="card-title"><Icon name="users" :size="16" />{{ formTitle }}</div>
              <button ref="formCloseBtnRef" class="btn-mini" type="button" :disabled="formSaving" @click="closeFormModal()">关闭</button>
            </div>
            <div class="u-dialog-body">
              <Transition name="slide-down">
                <div v-if="formError" class="error-banner" role="alert">{{ formError }}</div>
              </Transition>

              <div v-if="formMode !== 'perms'" class="u-form-grid">
                <label class="u-field">
                  <span>登录账号 <em>*</em></span>
                  <input
                    ref="formFirstInputRef"
                    v-model="form.username"
                    class="ipt mono"
                    type="text"
                    placeholder="3-32 位字母/数字/._-"
                    :disabled="formSaving"
                  />
                </label>
                <label class="u-field">
                  <span>显示姓名</span>
                  <input
                    ref="formDisplayNameRef"
                    v-model="form.display_name"
                    class="ipt"
                    type="text"
                    placeholder="如：张三"
                    :disabled="formSaving"
                  />
                </label>
                <label v-if="formMode === 'create'" class="u-field">
                  <span>初始密码 <em>*</em></span>
                  <div class="u-pwd-row">
                    <input
                      v-model="form.password"
                      class="ipt mono"
                      :type="showInitPwd ? 'text' : 'password'"
                      placeholder="8-64 位密码"
                      :disabled="formSaving"
                    />
                    <button class="btn-mini" type="button" :disabled="formSaving" @click="showInitPwd = !showInitPwd">
                      {{ showInitPwd ? '隐藏' : '显示' }}
                    </button>
                    <button class="btn-mini" type="button" :disabled="formSaving" @click="form.password = generateStrongPassword(); showInitPwd = true">
                      随机
                    </button>
                  </div>
                </label>
                <label class="u-field" :class="{ 'u-field-full': formMode !== 'create' }">
                  <span>备注 / 部门</span>
                  <input v-model="form.remark" class="ipt" type="text" placeholder="选填，如：财务部" :disabled="formSaving" />
                </label>
              </div>

              <div class="u-perms-section">
                <div class="u-perms-head">
                  <span class="u-perms-title">菜单与接口权限</span>
                  <div v-if="!form.is_superadmin" class="u-preset-btns">
                    <button class="btn-mini" type="button" :disabled="formSaving" @click="applyPreset(allMenuKeys)">全选</button>
                    <button
                      v-for="pre in menuPresets"
                      :key="pre.key"
                      class="btn-mini"
                      type="button"
                      :disabled="formSaving"
                      @click="applyPreset(pre.pages)"
                    >{{ pre.label }}</button>
                    <button class="btn-mini" type="button" :disabled="formSaving" @click="form.menu_permissions = []">清空</button>
                  </div>
                </div>
                <div v-if="form.is_superadmin" class="u-super-note">
                  超级管理员默认拥有全部 {{ menuCatalog.length || 19 }} 项菜单及调度、审计、手动数据校验、账号与权限配置权限。
                </div>
                <div v-else class="u-perm-groups">
                  <div v-for="grp in groupedCatalog" :key="grp.key" class="u-perm-group">
                    <label class="u-perm-group-head">
                      <input
                        type="checkbox"
                        :checked="isGroupAllSelected(grp)"
                        :indeterminate="isGroupIndeterminate(grp)"
                        :disabled="formSaving || !groupKeys(grp).length"
                        @change="toggleGroup(grp)"
                      />
                      <span>{{ grp.label }}</span>
                    </label>
                    <div class="u-perm-grid">
                      <label
                        v-for="item in grp.items"
                        :key="item.key"
                        class="u-perm-card"
                        :title="item.label + ' (' + item.key + ')'"
                        :class="{ checked: form.menu_permissions.includes(item.key), disabled: formSaving || !canToggleMenuKey(item.key) }"
                      >
                        <input
                          type="checkbox"
                          :checked="form.menu_permissions.includes(item.key)"
                          :disabled="formSaving || !canToggleMenuKey(item.key)"
                          @change="toggleMenuKey(item.key)"
                        />
                        <span class="u-perm-card-label">{{ item.label }}</span>
                        <span class="u-perm-card-key mono">{{ item.key }}</span>
                      </label>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="u-dialog-foot">
              <button class="btn-outline" type="button" :disabled="formSaving" @click="closeFormModal()">取消</button>
              <button class="btn-primary" type="submit" :disabled="formSaving">
                {{ formSaving ? '保存中…' : '保存' }}
              </button>
            </div>
          </form>
        </div>
      </Transition>
    </Teleport>

    <!-- 重置密码弹窗 -->
    <Teleport to="body">
      <Transition name="modal-scale">
        <div v-if="resetOpen" class="u-mask" @mousedown="onMaskMouseDown" @click="onResetMaskClick">
          <form ref="resetDialogRef" class="u-dialog u-dialog-sm card modal-panel" role="dialog" aria-modal="true" aria-label="重置密码" @submit.prevent="submitResetPassword">
            <div class="u-dialog-head">
              <div class="card-title"><Icon name="lock" :size="16" />重置密码</div>
              <button class="btn-mini" type="button" :disabled="resetSaving" @click="closeResetModal()">关闭</button>
            </div>
            <div class="u-dialog-body">
              <p class="u-reset-desc">
                正在为 <b class="mono">{{ resetTarget?.username }}</b>（{{ resetTarget?.display_name || '未填姓名' }}）重置密码，提交后该账号旧会话将立即失效。
              </p>
              <Transition name="slide-down">
                <div v-if="resetError" class="error-banner" role="alert">{{ resetError }}</div>
              </Transition>
              <label class="u-field">
                <span>新密码 <em>*</em></span>
                <div class="u-pwd-row">
                  <input
                    ref="resetInputRef"
                    v-model="resetPasswordVal"
                    class="ipt mono"
                    type="text"
                    placeholder="8-64 位新密码"
                    :disabled="resetSaving"
                  />
                  <button class="btn-mini" type="button" :disabled="resetSaving" @click="resetPasswordVal = generateStrongPassword()">随机生成</button>
                  <button class="btn-mini" type="button" :disabled="!resetPasswordVal" @click="copyText(resetPasswordVal)">复制</button>
                </div>
              </label>
            </div>
            <div class="u-dialog-foot">
              <button class="btn-outline" type="button" :disabled="resetSaving" @click="closeResetModal()">取消</button>
              <button class="btn-primary" type="submit" :disabled="resetSaving">
                {{ resetSaving ? '重置中…' : '确认重置' }}
              </button>
            </div>
          </form>
        </div>
      </Transition>
    </Teleport>
    <!-- 删除账号确认弹窗 -->
    <Teleport to="body">
      <Transition name="modal-scale">
        <div v-if="deleteOpen" class="u-mask" @mousedown="onMaskMouseDown" @click="onDeleteMaskClick">
          <div ref="deleteDialogRef" class="u-dialog u-dialog-sm card modal-panel" role="dialog" aria-modal="true" aria-label="确认删除账号">
            <div class="u-dialog-head">
              <div class="card-title"><Icon name="alert" :size="16" />确认删除账号</div>
              <button class="btn-mini" type="button" :disabled="deleteSaving" @click="closeDeleteModal()">关闭</button>
            </div>
            <div class="u-dialog-body">
              <p class="u-reset-desc">
                确定永久删除账号 <b class="mono">{{ deleteTarget?.username }}</b>（{{ deleteTarget?.display_name || '未填姓名' }}）吗？删除后该账号立即无法登录且无法恢复。
              </p>
              <Transition name="slide-down">
                <div v-if="deleteError" class="error-banner" role="alert">{{ deleteError }}</div>
              </Transition>
            </div>
            <div class="u-dialog-foot">
              <button ref="deleteCancelRef" class="btn-outline" type="button" :disabled="deleteSaving" @click="closeDeleteModal()">取消</button>
              <button class="btn-primary btn-danger" type="button" :disabled="deleteSaving" @click="submitDeleteUser">
                {{ deleteSaving ? '删除中…' : '确认删除' }}
              </button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.kpi-grid.four {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--gap-md);
}
.users-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.users-search-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  min-width: 0;
}
.users-search-box { position: relative; display: inline-flex; align-items: center; max-width: 100%; }
.users-search { width: min(260px, 100%); height: var(--control-h-md); padding-right: 28px; }
.users-search-clear {
  position: absolute;
  right: 6px;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  line-height: 1;
}
.users-search-clear:hover { background: var(--surface-hover); color: var(--text-main); }
.user-cell-name { font-weight: 600; color: var(--text-main); }
.tag-self {
  margin-left: 6px;
  font-size: 11px;
  padding: 1px 5px;
  border-radius: var(--radius-badge);
  background: var(--primary-soft);
  color: var(--primary);
}
.perm-cell { display: flex; flex-direction: column; gap: 4px; }
.perm-badge.is-super {
  display: inline-flex;
  align-self: flex-start;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--role-super-bg);
  color: var(--role-super-text);
}
.perm-count { font-size: 11px; color: var(--text-sub); }
.perm-pills { display: flex; gap: 4px; flex-wrap: wrap; }
.perm-pill {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: var(--radius-badge);
  background: var(--surface-hover);
  color: var(--text-sub);
  border: 1px solid var(--border-subtle);
}
.perm-pill.more { color: var(--text-muted); }
.status-pill {
  display: inline-flex;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  font-size: 11px;
  font-weight: 500;
}
.status-pill.is-ok { background: var(--status-ok-bg); color: var(--status-ok); }
.status-pill.is-off { background: var(--surface-hover); color: var(--text-muted); }
.col-remark { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.col-actions { text-align: right; white-space: nowrap; }
.builtin-hint { font-size: 12px; color: var(--text-muted); }
.row-actions { display: inline-flex; justify-content: flex-end; gap: 6px; flex-wrap: nowrap; }
.btn-danger-ghost:hover:not(:disabled) { border-color: var(--status-err); color: var(--status-err); }
.btn-danger { background: var(--status-err); border-color: var(--status-err); }
.btn-danger:hover:not(:disabled) { background: var(--status-err-hover); border-color: var(--status-err-hover); }
.btn-ok-ghost:hover:not(:disabled) { border-color: var(--status-ok); color: var(--status-ok); }
.users-pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 14px;
  font-size: 12px;
}
.pager-btns { display: flex; gap: 6px; }

.u-mask {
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
.u-dialog {
  width: min(740px, 100%);
  max-height: min(88dvh, 820px);
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
  box-shadow: var(--shadow-modal);
}
.u-dialog-sm { width: min(460px, 100%); }
.u-dialog-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border-subtle);
}
.u-dialog-head .card-title { margin-bottom: 0; }
.u-dialog-body {
  padding: 16px 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.u-dialog-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 20px;
  border-top: 1px solid var(--border-subtle);
}
.u-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.u-field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--text-sub); font-weight: 500; }
.u-field em { color: var(--status-err); font-style: normal; }
.u-field .ipt { height: var(--control-h-md); }
.u-field-full { grid-column: 1 / -1; }
.u-pwd-row { display: flex; gap: 6px; align-items: center; flex-wrap: nowrap; }
.u-pwd-row .ipt { flex: 1; min-width: 0; }
.u-perms-section { display: flex; flex-direction: column; gap: 12px; }
.u-perms-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.u-perms-title { font-size: 13px; font-weight: 600; color: var(--text-main); }
.u-preset-btns { display: flex; gap: 6px; flex-wrap: wrap; }
.u-super-note {
  padding: 12px 14px;
  border-radius: var(--radius-control);
  background: var(--role-super-surface);
  border: 1px solid var(--role-super-border);
  color: var(--role-super-text-strong);
  font-size: 13px;
}
.u-perm-groups { display: flex; flex-direction: column; gap: 12px; }
.u-perm-group {
  border-radius: var(--radius-control);
  padding: 12px;
  background: var(--surface-subtle);
}
.u-perm-group-head {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-main);
  margin-bottom: 10px;
  cursor: pointer;
}
.u-perm-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.u-perm-card {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 8px 10px;
  border-radius: var(--radius-inner);
  border: 1px solid var(--border);
  background: var(--card-bg);
  cursor: pointer;
  transition: border-color 140ms var(--ease-out-expo), background 140ms var(--ease-out-expo);
  min-width: 0;
}
.u-perm-card.checked { border-color: var(--primary); background: var(--primary-soft); }
.u-perm-card.disabled { opacity: 0.55; cursor: not-allowed; }
.u-perm-card-label { flex: 1 1 auto; min-width: 0; font-size: 12px; color: var(--text-main); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.u-perm-card-key { flex-shrink: 0; margin-left: auto; font-size: 11px; color: var(--text-muted); white-space: nowrap; }
.u-reset-desc { margin: 0; font-size: 13px; color: var(--text-sub); line-height: 1.6; }

@media (max-width: 1024px) {
  .kpi-grid.four { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .u-perm-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 768px) {
  .u-form-grid { grid-template-columns: 1fr; }
  .u-perm-grid { grid-template-columns: 1fr; }
  .u-perm-card-key { display: none; }
  .u-mask { align-items: flex-end; padding: 0; }
  .u-dialog, .u-dialog-sm { width: 100%; max-height: 92dvh; border-radius: var(--radius-modal) var(--radius-modal) 0 0; padding-bottom: env(safe-area-inset-bottom); }
}
</style>
