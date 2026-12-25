<script setup>
import { ref, computed, onMounted } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import DataDrawer from '../components/DataDrawer.vue'
import { useStore } from '../store'

const { state } = useStore()
const isAdmin = computed(() => state.user?.role === 'admin')
const isOps = computed(() => ['admin', 'ops'].includes(state.user?.role))

const loading = ref(false)
const error = ref('')
const notice = ref('')

const sched = ref(null)
const dq = ref(null)
const reports = ref([])
const audit = ref([])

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
    const r = await api.getAuditLogsPage(auditDrawer.value.page, auditDrawer.value.pageSize, auditDrawer.value.q)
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

async function loadAll() {
  loading.value = true
  error.value = ''
  const jobs = [
    isAdmin.value
      ? api.getSchedulerStatus().then(r => { sched.value = r.data }).catch(() => {})
      : Promise.resolve(),
    api.getDqLatest().then(r => { dq.value = r.data }).catch(() => {}),
    api.getReportsList().then(r => { reports.value = r.reports || [] }).catch(() => {}),
    isAdmin.value
      ? api.getAuditLogs(100).then(r => { audit.value = r.logs || [] }).catch(() => {})
      : Promise.resolve()
  ]
  await Promise.all(jobs)
  loading.value = false
}

async function runDq() {
  if (reportBusy.value === 'dq') return
  reportBusy.value = 'dq'
  notice.value = ''
  error.value = ''
  try {
    const r = await api.runDqChecks()
    dq.value = r.data
    notice.value = `校验完成：${r.data.passed}/${r.data.checked} 项通过（${r.data.check_date}）`
  } catch (e) {
    error.value = e.message || '校验失败'
  } finally {
    if (reportBusy.value === 'dq') reportBusy.value = ''
  }
}

const reportBusy = ref('')
async function genReport(kind) {
  reportBusy.value = kind
  notice.value = ''
  error.value = ''
  try {
    const r = await api.generateReport(kind)
    notice.value = `已生成 ${r.data.file}（${(r.data.size / 1024).toFixed(0)} KB，区间 ${r.data.start} ~ ${r.data.end}）`
    const list = await api.getReportsList()
    reports.value = list.reports || []
  } catch (e) {
    error.value = e.message || '报表生成失败'
  } finally {
    reportBusy.value = ''
  }
}

async function dlReport(file) {
  error.value = ''
  try { await api.downloadReport(file) }
  catch (e) { error.value = e.message || '下载失败' }
}

function fmtBytes(n) {
  if (!n && n !== 0) return '—'
  return n >= 1024 * 1024 ? (n / 1024 / 1024).toFixed(1) + ' MB' : (n / 1024).toFixed(0) + ' KB'
}
function fmtVal(v) {
  if (v === null || v === undefined) return '—'
  return Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

onMounted(loadAll)
</script>

<template>
  <div class="analytics-page">
    <div v-if="loading" class="card" style="color:var(--text-muted)">加载中...</div>
    <template v-else>
      <div v-if="error" class="error-banner">{{ error }}</div>
      <div v-if="notice" class="ok-banner">{{ notice }}</div>

      <section class="card">
        <div class="card-title">
          <Icon name="shield" :size="16" />
          数据质量校验
          <span class="meta-right">每日 02:00 宽表刷新后自动执行</span>
        </div>
        <template v-if="dq && dq.checks && dq.checks.length">
          <div class="dq-head">
            <span class="pill" :class="dq.all_ok ? 'ok' : 'bad'">
              {{ dq.all_ok ? '全部通过' : '存在差异' }}
            </span>
            <span class="muted mono">数据日：{{ dq.check_date }}</span>
            <button v-if="isAdmin" class="btn-outline" :disabled="reportBusy === 'dq'" @click="runDq">
              {{ reportBusy === 'dq' ? '校验中...' : '手动校验' }}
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
                  <td class="num" :class="{ 'diff-bad': c.diff_value !== 0 }">{{ fmtVal(c.diff_value) }}</td>
                  <td><span class="pill" :class="c.ok ? 'ok' : 'bad'">{{ c.ok ? '通过' : '异常' }}</span></td>
                  <td class="muted mono">{{ c.checked_at || dq.check_date }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <div v-else class="hint">暂无校验记录，每日 02:00 自动校验后展示。</div>
      </section>

      <section class="card">
        <div class="card-title">
          <Icon name="file" :size="16" />
          经营报表归档
          <span class="meta-right">周一 08:00 周报 · 每月 1 日 08:00 月报</span>
        </div>
        <div v-if="isOps" class="gen-row">
          <button class="btn-primary" :disabled="reportBusy === 'weekly'" @click="genReport('weekly')">
            {{ reportBusy === 'weekly' ? '生成中...' : '生成经营周报' }}
          </button>
          <button class="btn-outline" :disabled="reportBusy === 'monthly'" @click="genReport('monthly')">
            {{ reportBusy === 'monthly' ? '生成中...' : '生成经营月报' }}
          </button>
        </div>
        <div v-if="reports.length" class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr><th>文件</th><th>类型</th><th class="num">大小</th><th>生成时间</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="r in reports" :key="r.file">
                <td class="mono ellipsis" :title="r.file">{{ r.file }}</td>
                <td>{{ r.kind === 'monthly' ? '月报' : '周报' }}</td>
                <td class="num">{{ fmtBytes(r.size) }}</td>
                <td class="muted mono">{{ r.mtime }}</td>
                <td style="text-align:right"><button class="btn-mini" @click="dlReport(r.file)">下载</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="hint">暂无已生成的报表。</div>
      </section>

      <section v-if="isAdmin" class="card">
        <div class="card-title">
          <Icon name="refresh" :size="16" />
          定时任务调度
        </div>
        <div v-if="sched" class="sched-grid">
          <div class="sub-panel stat">
            <span class="stat-label">调度器</span>
            <b :class="sched.started || sched.mode === 'web(no-scheduler)' ? 'ok-text' : ''">
              {{ sched.started ? '运行中' : (sched.mode === 'web(no-scheduler)' ? '独立 Worker 托管' : '未启动') }}
            </b>
            <span class="muted mono" v-if="sched.started_at">{{ sched.started_at }}</span>
            <span class="muted mono" v-else-if="sched.mode === 'web(no-scheduler)'">Web 不内嵌调度</span>
          </div>
          <div v-for="j in sched.jobs || []" :key="j.id" class="sub-panel stat">
            <span class="stat-label mono">{{ j.id }}</span>
            <b>下次执行</b>
            <span class="muted mono">{{ j.next_run_time || '—' }}</span>
          </div>
          <div class="sub-panel stat">
            <span class="stat-label">昨日增量刷新</span>
            <b :class="sched.last_daily?.ok === false ? 'bad-text' : 'ok-text'">
              {{ sched.last_daily ? (sched.last_daily.ok ? '正常' : '异常') : '未执行' }}
            </b>
            <span class="muted mono">{{ sched.last_daily?.time || '' }}{{ sched.last_daily?.duration != null ? ` · ${sched.last_daily.duration}s` : '' }}</span>
          </div>
          <div class="sub-panel stat">
            <span class="stat-label">当日补刷</span>
            <b :class="sched.last_today?.ok === false ? 'bad-text' : 'ok-text'">
              {{ sched.last_today ? (sched.last_today.ok ? '正常' : '异常') : '未执行' }}
            </b>
            <span class="muted mono">{{ sched.last_today?.time || '' }}{{ sched.last_today?.duration != null ? ` · ${sched.last_today.duration}s` : '' }}</span>
          </div>
          <div class="sub-panel stat">
            <span class="stat-label">近 7 天回溯修复</span>
            <b :class="sched.last_repair?.ok === false ? 'bad-text' : 'ok-text'">
              {{ sched.last_repair ? (sched.last_repair.ok ? '正常' : '异常') : '未执行' }}
            </b>
            <span class="muted mono">{{ sched.last_repair?.time || '' }}{{ sched.last_repair?.duration != null ? ` · ${sched.last_repair.duration}s` : '' }}</span>
          </div>
          <div class="sub-panel stat">
            <span class="stat-label">最近报表生成</span>
            <b :class="sched.last_report?.ok === false ? 'bad-text' : 'ok-text'">
              {{ sched.last_report ? (sched.last_report.ok ? '正常' : '异常') : '未执行' }}
            </b>
            <span class="muted mono">{{ sched.last_report?.time || '' }}</span>
          </div>
        </div>
        <div v-else class="hint">调度状态不可用。</div>
      </section>

      <section v-if="isAdmin" class="card">
        <div class="card-title">
          <Icon name="receipt" :size="16" />
          操作审计日志
          <span class="meta">导出、名单查询、校验及报表生成记录</span>
          <button class="btn-more" @click="auditDrawer.open = true; auditDrawer.page = 1; loadAuditDrawer()">查看更多 <Icon name="chevron" :size="13" /></button>
        </div>
        <div v-if="audit.length" class="table-scroll table-sticky-first">
          <table class="data-table">
            <thead>
              <tr><th>时间</th><th>用户</th><th>角色</th><th>方法</th><th>路径</th><th>参数</th><th class="num">状态码</th><th>IP</th></tr>
            </thead>
            <tbody>
              <tr v-for="l in audit" :key="l.id">
                <td class="muted mono nowrap">{{ l.created_at }}</td>
                <td>{{ l.username || '—' }}</td>
                <td>{{ l.role || '—' }}</td>
                <td class="mono">{{ l.method }}</td>
                <td class="mono ellipsis" :title="l.path">{{ l.path }}</td>
                <td class="muted mono ellipsis" :title="l.query">{{ l.query || '—' }}</td>
                <td class="num">{{ l.status_code }}</td>
                <td class="muted mono">{{ l.ip || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="hint">暂无审计记录。</div>
      </section>
    </template>

    <DataDrawer
      :open="auditDrawer.open"
      title="操作审计日志（全量）"
      subtitle="按时间倒序排列"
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
    />
  </div>
</template>

<style scoped>
.hint { color: var(--text-muted); font-size: 12px; padding: 8px 0; }
.muted { color: var(--text-muted); font-size: 12px; }
.nowrap { white-space: nowrap; }
.ellipsis { max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dq-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin-bottom: 12px; }
.pill { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: var(--radius-badge); font-size: 11px; font-weight: 500; }
.pill.ok { background: var(--status-ok-bg); color: var(--status-ok); border: 1px solid var(--status-ok-border); }
.pill.bad { background: var(--status-err-bg); color: var(--status-err); border: 1px solid var(--status-err-border); }
.gen-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.diff-bad { color: var(--status-err); font-weight: 600; }
.sched-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
.sched-grid > * { min-width: 0; }
.stat { display: flex; flex-direction: column; gap: 4px; font-size: 12px; padding: 12px 14px; }
.stat-label { color: var(--text-muted); font-size: 11px; }
.ok-text { color: var(--status-ok); }
.bad-text { color: var(--status-err); }
@media (max-width: 768px) {
  .ellipsis { max-width: 160px; }
  .sched-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .dq-head .btn-outline { margin-left: auto; }
}
@media (max-width: 360px) {
  .sched-grid { grid-template-columns: 1fr; }
}
</style>
