<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import DataDrawer from '../components/DataDrawer.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import { useStore, showToast, isSuperadmin, hasPage } from '../store'

const { state } = useStore()
const isAdmin = computed(() => isSuperadmin())
const isOps = computed(() => hasPage('platform'))

const refreshing = ref(false)
const notice = ref('')

const sched = ref(null)
const schedLoading = ref(false)
const schedError = ref('')
const dq = ref(null)
const dqLoading = ref(false)
const dqError = ref('')
const reports = ref([])
const reportsLoading = ref(false)
const reportsError = ref('')
const audit = ref([])
const auditLoading = ref(false)
const auditError = ref('')
let schedReqSeq = 0
let dqReqSeq = 0
let reportsReqSeq = 0
let auditReqSeq = 0

const auditFilter = ref('all')
const drawerAuditFilter = ref('all')
const AUDIT_FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'write', label: '写操作' },
  { key: 'error', label: '异常' }
]

const auditDrawer = ref({ open: false, loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let auditDrawerReqSeq = 0
const auditCols = [
  { key: 'created_at', label: '时间', mono: true },
  { key: 'username', label: '用户' },
  { key: 'role', label: '角色' },
  { key: 'method', label: '方法', mono: true },
  { key: 'path', label: '路径', mono: true },
  { key: 'query', label: '参数', mono: true },
  { key: 'status_code', label: '状态码', align: 'right', mono: true },
  { key: 'ip', label: 'IP', mono: true }
]
async function loadAuditDrawer() {
  const mySeq = ++auditDrawerReqSeq
  auditDrawer.value.loading = true
  auditDrawer.value.error = ''
  try {
    const extra = {
      method: drawerAuditFilter.value === 'write' ? 'WRITE' : '',
      status_min: drawerAuditFilter.value === 'error' ? 400 : null
    }
    const r = await api.getAuditLogsPage(auditDrawer.value.page, auditDrawer.value.pageSize, auditDrawer.value.q, extra)
    if (mySeq !== auditDrawerReqSeq) return
    auditDrawer.value.rows = r.data.rows || []
    auditDrawer.value.total = r.data.total || 0
  } catch (e) {
    if (mySeq !== auditDrawerReqSeq) return
    auditDrawer.value.rows = []
    auditDrawer.value.total = 0
    auditDrawer.value.error = e.message || '加载失败'
  } finally {
    if (mySeq === auditDrawerReqSeq) auditDrawer.value.loading = false
  }
}
function openAuditDrawer() {
  drawerAuditFilter.value = auditFilter.value
  auditDrawer.value.q = ''
  auditDrawer.value.page = 1
  auditDrawer.value.open = true
  loadAuditDrawer()
}
const auditDrawerSubtitle = computed(() => {
  if (drawerAuditFilter.value === 'write') return '按时间倒序排列 · 仅写操作'
  if (drawerAuditFilter.value === 'error') return '按时间倒序排列 · 仅 4xx/5xx 异常'
  return '按时间倒序排列'
})

async function loadSched() {
  if (!isAdmin.value) return
  const mySeq = ++schedReqSeq
  schedLoading.value = true
  schedError.value = ''
  try {
    const r = await api.getSchedulerStatus()
    if (mySeq !== schedReqSeq) return
    sched.value = r.data
  } catch (e) {
    if (mySeq !== schedReqSeq) return
    schedError.value = e.message || '调度状态加载失败'
  } finally {
    if (mySeq === schedReqSeq) schedLoading.value = false
  }
}
async function loadDq() {
  const mySeq = ++dqReqSeq
  dqLoading.value = true
  dqError.value = ''
  try {
    const r = await api.getDqLatest()
    if (mySeq !== dqReqSeq) return
    dq.value = r.data
  } catch (e) {
    if (mySeq !== dqReqSeq) return
    dqError.value = e.message || '数据质量结果加载失败'
  } finally {
    if (mySeq === dqReqSeq) dqLoading.value = false
  }
}
async function loadReports() {
  const mySeq = ++reportsReqSeq
  reportsLoading.value = true
  reportsError.value = ''
  try {
    const r = await api.getReportsList()
    if (mySeq !== reportsReqSeq) return
    reports.value = r.reports || []
  } catch (e) {
    if (mySeq !== reportsReqSeq) return
    reportsError.value = e.message || '报表列表加载失败'
  } finally {
    if (mySeq === reportsReqSeq) reportsLoading.value = false
  }
}
async function loadAudit() {
  if (!isAdmin.value) return
  const mySeq = ++auditReqSeq
  auditLoading.value = true
  auditError.value = ''
  try {
    const r = await api.getAuditLogs(100)
    if (mySeq !== auditReqSeq) return
    audit.value = r.logs || []
  } catch (e) {
    if (mySeq !== auditReqSeq) return
    auditError.value = e.message || '审计日志加载失败'
  } finally {
    if (mySeq === auditReqSeq) auditLoading.value = false
  }
}

async function loadAll() {
  refreshing.value = true
  await Promise.all([loadSched(), loadDq(), loadReports(), loadAudit()])
  refreshing.value = false
}

const reportBusy = ref('')
async function runDq() {
  if (reportBusy.value === 'dq') return
  reportBusy.value = 'dq'
  notice.value = ''
  try {
    const r = await api.runDqChecks()
    // 使在途 loadDq 的旧响应失效，避免旧状态覆盖刚完成的手动校验结果
    ++dqReqSeq
    dqLoading.value = false
    dq.value = r.data
    notice.value = `校验完成：${r.data.passed}/${r.data.checked} 项通过（${r.data.check_date}）`
    showToast(notice.value, 'success')
  } catch (e) {
    showToast(e.message || '校验失败', 'error')
  } finally {
    if (reportBusy.value === 'dq') reportBusy.value = ''
  }
}

async function genReport(kind) {
  if (reportBusy.value) return
  reportBusy.value = kind
  notice.value = ''
  try {
    const r = await api.generateReport(kind)
    notice.value = `已生成 ${r.data.file}（${fmtBytes(r.data.size)}，区间 ${r.data.start} ~ ${r.data.end}）`
    showToast(notice.value, 'success')
    await loadReports()
  } catch (e) {
    showToast(e.message || '报表生成失败', 'error')
  } finally {
    reportBusy.value = ''
  }
}

const busyFiles = ref(new Set())
async function dlReport(file) {
  if (!file || busyFiles.value.has(file)) return
  const next = new Set(busyFiles.value)
  next.add(file)
  busyFiles.value = next
  try { await api.downloadReport(file) }
  catch (e) { showToast(e.message || '下载失败', 'error') }
  finally {
    const done = new Set(busyFiles.value)
    done.delete(file)
    busyFiles.value = done
  }
}

function parseLocalTs(ts) {
  if (!ts) return NaN
  const ms = Date.parse(String(ts).trim().replace(' ', 'T'))
  return Number.isFinite(ms) ? ms : NaN
}
const workerHeartbeatInfo = computed(() => {
  const s = sched.value
  if (!s) return { alive: false, stale: false, caption: '' }
  if (s.started) return { alive: true, stale: false, caption: s.started_at || '调度器运行中' }
  if (s.mode === 'web(no-scheduler)') {
    const stamps = [s.last_today, s.last_repair, s.last_daily]
      .map(o => Math.max(parseLocalTs(o?.persisted_at), parseLocalTs(o?.time)))
      .filter(v => Number.isFinite(v))
    if (!stamps.length) return { alive: false, stale: true, caption: '未检测到 Worker 心跳记录' }
    const ageMin = Math.round((Date.now() - Math.max(...stamps)) / 60000)
    if (ageMin > 90) return { alive: false, stale: true, caption: `Worker 心跳超时（距今 ${ageMin} 分钟）` }
    return { alive: true, stale: false, caption: `独立 Worker 托管（${ageMin <= 0 ? '刚刚' : `${ageMin} 分钟前`}活跃）` }
  }
  return { alive: false, stale: false, caption: '调度器未启动' }
})
const healthKpis = computed(() => {
  const checks = dq.value?.checks || []
  const passedCount = dq.value?.passed ?? checks.filter(c => c.ok).length
  const passRate = checks.length ? (passedCount / checks.length * 100) : null
  const hb = workerHeartbeatInfo.value
  const workerAlive = hb.alive
  const schedPending = sched.value === null
  const abnormal = audit.value.filter(l => Number(l.status_code) >= 400).length
  return [
    {
      label: '数据质量通过率',
      value: passRate === null ? '—' : Number(passRate.toFixed(1)),
      unit: passRate === null ? '' : '%',
      decimals: 1,
      icon: 'shield',
      badge: checks.length ? `${passedCount}/${checks.length} 项` : '暂无数据',
      badgeTone: !checks.length ? 'neutral' : (dq.value?.all_ok === false ? 'err' : 'ok'),
      caption: dq.value?.check_date ? `校验日 ${dq.value.check_date}` : '等待每日 02:00 校验'
    },
    {
      label: '后台任务状态',
      value: isAdmin.value ? (schedPending ? '—' : (workerAlive ? '在线' : '离线')) : '—',
      icon: 'server',
      pulse: isAdmin.value && !schedPending && !workerAlive,
      badge: isAdmin.value ? (schedPending ? (schedLoading.value ? '加载中' : '不可用') : (workerAlive ? '正常' : '需检查')) : '无权限',
      badgeTone: isAdmin.value ? (schedPending ? 'neutral' : (workerAlive ? 'ok' : 'err')) : 'neutral',
      caption: isAdmin.value
        ? (schedPending
          ? (schedLoading.value ? '正在读取调度状态' : '调度状态暂不可用')
          : hb.caption)
        : '仅管理员可见'
    },
    {
      label: '周报 / 月报归档',
      value: reports.value.length,
      unit: '份',
      icon: 'folder',
      caption: '周报 / 月报历史文件数',
      decimals: 0
    },
    {
      label: '近期异常审计',
      value: isAdmin.value ? abnormal : '—',
      unit: isAdmin.value ? '次' : '',
      icon: 'alert',
      danger: isAdmin.value && abnormal > 0,
      pulse: isAdmin.value && abnormal > 0,
      badge: isAdmin.value ? (abnormal > 0 ? '需排查' : '无异常') : '无权限',
      badgeTone: isAdmin.value ? (abnormal > 0 ? 'err' : 'ok') : 'neutral',
      caption: isAdmin.value ? '近 100 条审计中 4xx/5xx' : '仅管理员可见',
      decimals: 0
    }
  ]
})

const visibleAudit = computed(() => {
  if (auditFilter.value === 'write') return audit.value.filter(l => !['GET', 'HEAD', 'OPTIONS'].includes(String(l.method || '').toUpperCase()))
  if (auditFilter.value === 'error') return audit.value.filter(l => Number(l.status_code) >= 400)
  return audit.value
})

const JOB_LABELS = {
  daily_refresh: '昨日全量增量刷新',
  today_refresh: '当日高频补刷',
  recent_repair: '近 7 天回溯修复',
  weekly_report: '经营周报生成',
  monthly_report: '经营月报生成'
}
const schedTasks = computed(() => {
  const s = sched.value
  if (!s) return []
  const mk = (key, label, obj) => ({
    key,
    label,
    text: obj ? (obj.ok ? '正常' : '异常') : '未执行',
    ok: obj ? obj.ok === true : null,
    time: `${obj?.time || ''}${obj?.duration != null ? ` · ${obj.duration}s` : ''}`
  })
  return [
    mk('last_daily', '昨日增量刷新', s.last_daily),
    mk('last_today', '当日补刷', s.last_today),
    mk('last_repair', '近 7 天回溯修复', s.last_repair),
    mk('last_report', '最近报表生成', s.last_report)
  ]
})

function methodTone(m) {
  const x = String(m || '').toUpperCase()
  if (x === 'POST' || x === 'PUT' || x === 'PATCH') return 'm-post'
  if (x === 'DELETE') return 'm-delete'
  return 'm-get'
}
function statusTone(code) {
  const n = Number(code)
  if (n >= 400) return 's-err'
  if (n >= 200 && n < 300) return 's-ok'
  return 's-muted'
}
function fmtBytes(n) {
  if (!n && n !== 0) return '—'
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB'
  if (n >= 1024) return (n / 1024).toFixed(0) + ' KB'
  return n === 0 ? '0 B' : '< 1 KB'
}
function fmtVal(v) {
  if (v === null || v === undefined) return '—'
  return Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

onMounted(loadAll)
</script>

<template>
  <div class="analytics-page">
    <div v-if="notice" class="ok-banner" role="status">{{ notice }}</div>

    <div class="ops-top">
      <div class="ops-top-title"><Icon name="server" :size="16" />系统健康总览</div>
      <button type="button" class="btn-outline" :disabled="refreshing" @click="loadAll">
        <Icon name="refresh" :size="14" :class="{ 'spin-icon': refreshing }" />
        {{ refreshing ? '刷新中…' : '全局刷新' }}
      </button>
    </div>
    <div class="kpi-grid ops-health">
      <KpiCard
        v-for="(k, i) in healthKpis"
        :key="k.label"
        :label="k.label"
        :value="k.value"
        :unit="k.unit"
        :decimals="k.decimals"
        :icon="k.icon"
        :badge="k.badge"
        :badge-tone="k.badgeTone"
        :caption="k.caption"
        :danger="k.danger"
        :pulse="k.pulse"
        :stagger-index="i"
      />
    </div>

    <div class="chart-grid-2">
      <section class="card">
        <div class="chart-head">
          <div class="card-title"><Icon name="shield" :size="16" />数据质量校验</div>
          <span class="meta-right">每日 02:00 宽表刷新后自动执行</span>
        </div>
        <Transition name="panel-reveal" mode="out-in">
          <SkeletonBlock v-if="dqLoading" key="dq-skel" preset="table" :count="4" />
          <EmptyState
            v-else-if="dqError"
            key="dq-err"
            tone="error"
            title="数据质量模块加载失败"
            :description="dqError"
            retry
            @retry="loadDq"
          />
          <div v-else-if="dq && dq.checks && dq.checks.length" key="dq-data">
            <div class="dq-head">
              <span class="pill" :class="dq.all_ok ? 'ok' : 'bad'">{{ dq.all_ok ? '全部通过' : '存在差异' }}</span>
              <span class="muted mono">数据日：{{ dq.check_date }}</span>
              <button v-if="isAdmin" type="button" class="btn-outline" :disabled="reportBusy === 'dq'" @click="runDq">
                <Icon v-if="reportBusy === 'dq'" name="spin" :size="13" class="spin-icon" />
                {{ reportBusy === 'dq' ? '校验中…' : '手动校验' }}
              </button>
            </div>
            <div class="table-scroll table-sticky-first">
              <table class="data-table">
                <thead>
                  <tr><th>校验项</th><th class="num">宽表值</th><th class="num">明细值</th><th class="num">差异</th><th>结果</th><th>校验时间</th></tr>
                </thead>
                <tbody>
                  <tr v-for="c in dq.checks" :key="c.check_name">
                    <td>{{ c.check_name }}</td>
                    <td class="num">{{ fmtVal(c.wide_value) }}</td>
                    <td class="num">{{ fmtVal(c.live_value) }}</td>
                    <td class="num" :class="{ 'diff-bad': !c.ok }">{{ fmtVal(c.diff_value) }}</td>
                    <td><span class="pill" :class="c.ok ? 'ok' : 'bad'">{{ c.ok ? '通过' : '异常' }}</span></td>
                    <td class="muted mono">{{ c.checked_at || dq.check_date }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <EmptyState v-else key="dq-empty" compact title="暂无校验记录" description="每日 02:00 自动校验后展示" />
        </Transition>
      </section>

      <section class="card">
        <div class="chart-head">
          <div class="card-title"><Icon name="file" :size="16" />周报 / 月报归档</div>
          <span class="meta-right">周一 08:00 周报 · 每月 1 日 08:00 月报</span>
        </div>
        <Transition name="panel-reveal" mode="out-in">
          <SkeletonBlock v-if="reportsLoading" key="rep-skel" preset="lines" :count="5" />
          <EmptyState
            v-else-if="reportsError"
            key="rep-err"
            tone="error"
            title="报表模块加载失败"
            :description="reportsError"
            retry
            @retry="loadReports"
          />
          <div v-else key="rep-data">
            <div v-if="isOps" class="gen-row">
              <button type="button" class="btn-primary" :disabled="!!reportBusy" @click="genReport('weekly')">
                <Icon v-if="reportBusy === 'weekly'" name="spin" :size="13" class="spin-icon" />
                {{ reportBusy === 'weekly' ? '生成中…' : '生成经营周报' }}
              </button>
              <button type="button" class="btn-outline" :disabled="!!reportBusy" @click="genReport('monthly')">
                <Icon v-if="reportBusy === 'monthly'" name="spin" :size="13" class="spin-icon" />
                {{ reportBusy === 'monthly' ? '生成中…' : '生成经营月报' }}
              </button>
            </div>
            <div v-if="reports.length" class="table-scroll table-sticky-first">
              <table class="data-table">
                <thead>
                  <tr><th>文件</th><th>类型</th><th class="num">大小</th><th>生成时间</th><th class="num">操作</th></tr>
                </thead>
                <tbody>
                  <tr v-for="r in reports" :key="r.file">
                    <td class="mono ellipsis" :title="r.file">{{ r.file }}</td>
                    <td>{{ r.kind === 'monthly' ? '月报' : '周报' }}</td>
                    <td class="num">{{ fmtBytes(r.size) }}</td>
                    <td class="muted mono">{{ r.mtime }}</td>
                    <td class="num"><button type="button" class="btn-mini" :disabled="busyFiles.has(r.file)" @click="dlReport(r.file)">{{ busyFiles.has(r.file) ? '下载中…' : '下载' }}</button></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <EmptyState v-else compact title="暂无已生成的报表" />
          </div>
        </Transition>
      </section>
    </div>

    <section v-if="isAdmin" class="card">
      <div class="chart-head">
        <div class="card-title"><Icon name="refresh" :size="16" />定时调度矩阵</div>
        <span class="meta-right">调度器状态与高频任务下次执行时间</span>
      </div>
      <Transition name="panel-reveal" mode="out-in">
        <SkeletonBlock v-if="schedLoading" key="sched-skel" preset="kpi" :count="4" />
        <EmptyState
          v-else-if="schedError"
          key="sched-err"
          tone="error"
          title="调度状态加载失败"
          :description="schedError"
          retry
          @retry="loadSched"
        />
        <div v-else-if="sched" key="sched-data" class="sched-grid">
          <div class="sub-panel stat">
            <span class="stat-label">调度器</span>
            <b :class="sched.started || sched.mode === 'web(no-scheduler)' ? 'ok-text' : ''">
              {{ sched.started ? '运行中' : (sched.mode === 'web(no-scheduler)' ? '独立 Worker 托管' : '未启动') }}
            </b>
            <span class="muted mono" v-if="sched.started_at">{{ sched.started_at }}</span>
            <span class="muted mono" v-else-if="sched.mode === 'web(no-scheduler)'">Web 不内嵌调度</span>
          </div>
          <div v-for="j in sched.jobs || []" :key="j.id" class="sub-panel stat">
            <span class="stat-label" :title="j.id">{{ JOB_LABELS[j.id] || j.id }}</span>
            <b>下次执行</b>
            <span class="muted mono">{{ j.next_run_time || '—' }}</span>
          </div>
          <div v-for="job in schedTasks" :key="job.key" class="sub-panel stat">
            <span class="stat-label">{{ job.label }}</span>
            <b :class="job.ok === false ? 'bad-text' : (job.ok === true ? 'ok-text' : '')">{{ job.text }}</b>
            <span class="muted mono">{{ job.time }}</span>
          </div>
        </div>
        <EmptyState v-else key="sched-empty" compact title="调度状态不可用" />
      </Transition>
    </section>

    <section v-if="isAdmin" class="card">
      <div class="chart-head">
        <div class="card-title"><Icon name="receipt" :size="16" />操作审计日志</div>
        <button class="btn-more" type="button" @click="openAuditDrawer">查看更多 <Icon name="chevron" :size="13" /></button>
      </div>
      <div class="audit-filter-bar">
        <div class="seg-track audit-filters" role="group" aria-label="审计日志筛选">
          <button
            v-for="f in AUDIT_FILTERS"
            :key="f.key"
            type="button"
            class="seg-btn"
            :class="{ active: auditFilter === f.key }"
            :aria-pressed="auditFilter === f.key"
            @click="auditFilter = f.key"
          >{{ f.label }}</button>
        </div>
        <span class="muted audit-scope-hint">近 100 条内筛选</span>
      </div>
      <Transition name="panel-reveal" mode="out-in">
        <SkeletonBlock v-if="auditLoading" key="audit-skel" preset="table" :count="5" />
        <EmptyState
          v-else-if="auditError"
          key="audit-err"
          tone="error"
          title="审计日志加载失败"
          :description="auditError"
          retry
          @retry="loadAudit"
        />
        <EmptyState
          v-else-if="!visibleAudit.length"
          key="audit-empty"
          compact
          title="当前筛选条件下暂无审计记录"
          :retry="auditFilter !== 'all'"
          retry-text="查看全部"
          @retry="auditFilter = 'all'"
        />
        <div v-else key="audit-data" class="table-scroll table-sticky-first">
        <table class="data-table">
          <thead>
            <tr><th>时间</th><th>用户</th><th>角色</th><th>方法</th><th>路径</th><th>参数</th><th class="num">状态码</th><th>IP</th></tr>
          </thead>
          <tbody>
            <tr v-for="l in visibleAudit" :key="l.id">
              <td class="muted mono nowrap">{{ l.created_at }}</td>
              <td>{{ l.username || '—' }}</td>
              <td>{{ l.role || '—' }}</td>
              <td><span class="method-pill mono" :class="methodTone(l.method)">{{ l.method }}</span></td>
              <td class="mono ellipsis" :title="l.path">{{ l.path }}</td>
              <td class="muted mono ellipsis" :title="l.query">{{ l.query || '—' }}</td>
              <td class="num"><span class="status-pill mono" :class="statusTone(l.status_code)">{{ l.status_code }}</span></td>
              <td class="muted mono">{{ l.ip || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      </Transition>
    </section>

    <DataDrawer
      :open="auditDrawer.open"
      title="操作审计日志（全量）"
      :subtitle="auditDrawerSubtitle"
      width="980px"
      :columns="auditCols"
      :rows="auditDrawer.rows"
      :total="auditDrawer.total"
      :page="auditDrawer.page"
      :page-size="auditDrawer.pageSize"
      :loading="auditDrawer.loading"
      :error="auditDrawer.error"
      search-placeholder="搜索用户、路径或参数"
      @close="auditDrawer.open = false"
      @update:page="p => { auditDrawer.page = p; loadAuditDrawer() }"
      @update:page-size="s => { auditDrawer.pageSize = s; auditDrawer.page = 1; loadAuditDrawer() }"
      @search="kw => { auditDrawer.q = kw; auditDrawer.page = 1; loadAuditDrawer() }"
    >
      <template #tools>
        <div class="seg-track" role="group" aria-label="抽屉审计筛选">
          <button
            v-for="f in AUDIT_FILTERS"
            :key="f.key"
            type="button"
            class="seg-btn"
            :class="{ active: drawerAuditFilter === f.key }"
            :aria-pressed="drawerAuditFilter === f.key"
            @click="drawerAuditFilter = f.key; auditDrawer.page = 1; loadAuditDrawer()"
          >{{ f.label }}</button>
        </div>
      </template>
    </DataDrawer>
  </div>
</template>

<style scoped>
.ops-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.ops-top-title { display: flex; align-items: center; gap: 8px; font-size: 14px; font-weight: 600; color: var(--text-main); }
.ops-health { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.muted { color: var(--text-muted); font-size: 12px; }
.nowrap { white-space: nowrap; }
.ellipsis { max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dq-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin-bottom: 12px; }
.pill { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: var(--radius-pill); font-size: 11px; font-weight: 500; white-space: nowrap; }
.pill.ok { background: var(--status-ok-bg); color: var(--status-ok); border: 1px solid var(--status-ok-border); }
.pill.bad { background: var(--status-err-bg); color: var(--status-err-text); border: 1px solid var(--status-err-border); }
.gen-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.diff-bad { color: var(--status-err-text); font-weight: 600; }
.sched-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
.sched-grid > * { min-width: 0; }
.stat { display: flex; flex-direction: column; gap: 4px; font-size: 12px; padding: 12px 14px; }
.stat-label { color: var(--text-muted); font-size: 11px; }
.ok-text { color: var(--status-ok); }
.bad-text { color: var(--status-err-text); }
.audit-filter-bar { margin-bottom: 12px; display: flex; align-items: center; gap: var(--gap-sm); flex-wrap: wrap; }
.audit-filters { display: inline-flex; align-items: center; }
.audit-scope-hint { white-space: nowrap; }
.method-pill, .status-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.m-get { background: var(--surface-hover); color: var(--text-muted); }
.m-post { background: var(--primary-soft); color: var(--primary); }
.m-delete { background: var(--status-err-bg); color: var(--status-err-text); }
.s-ok { background: var(--status-ok-bg); color: var(--status-ok); }
.s-err { background: var(--status-err-bg); color: var(--status-err-text); }
.s-muted { background: var(--surface-hover); color: var(--text-muted); }
@media (max-width: 1024px) {
  .ops-health { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 768px) {
  .ellipsis { max-width: 160px; }
  .sched-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .dq-head .btn-outline { margin-left: auto; }
}
@media (max-width: 360px) {
  .sched-grid { grid-template-columns: 1fr; }
}
</style>
