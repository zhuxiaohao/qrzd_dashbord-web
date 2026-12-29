<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'
import DataDrawer from './DataDrawer.vue'

const props = defineProps({
  category: { type: String, default: 'tax' }, // 'tax' | 'detail'
  module: { type: String, default: '' } // 当前页面模块（tax/detail/finance），用于只展示本模块的任务打包
})

const { state, loadFiles, downloadFile, togglePackages, showToast } = useStore()
const loading = ref(false)
const err = ref('')
const drawerOpen = ref(false)
const drawerQuery = ref('')
const drawerPage = ref(1)
const drawerPageSize = ref(20)
const pkgBusy = ref('')
const fileBusy = ref(new Set())
/** 农行、连连分渠道明细折叠态（默认折叠） */
const channelDetailsOpen = ref(false)

const isTax = computed(() => props.category === 'tax')
const title = computed(() => isTax.value ? '税局报送输出文件' : '对账单输出文件')
const files = computed(() => state.fileCache[props.category] || [])
/** 过滤税局目录中的非报表脚本与缓存文件 */
const visibleFiles = computed(() => {
  if (!isTax.value) return files.value
  return files.value.filter(f => {
    const name = (f?.name || '').toLowerCase()
    const rel = (f?.rel_path || '').toLowerCase()
    return !rel.includes('__pycache__') && !name.endsWith('.py') && !name.endsWith('.pyc')
  })
})
/** 判断是否为合并去重后的最终税局报送文件 */
function isFinalTaxFile(f) {
  const name = f?.name || ''
  return name.startsWith('《平台内的经营者和从业人员') && name.endsWith('.csv')
}
/** 税局最终报送文件（固定按身份表、收入表排序） */
const finalTaxFiles = computed(() => {
  if (!isTax.value) return []
  const rank = (name) => (name.includes('身份信息') ? 0 : name.includes('收入信息') ? 1 : 2)
  return visibleFiles.value.filter(isFinalTaxFile).sort((a, b) => rank(a.name) - rank(b.name))
})
/** 税局分渠道明细及其他非最终报送文件 */
const nonFinalTaxFiles = computed(() => (isTax.value ? visibleFiles.value.filter(f => !isFinalTaxFile(f)) : []))
/** 农行分渠道明细文件 */
const abcTaxFiles = computed(() => nonFinalTaxFiles.value.filter(f => (f.name || '').startsWith('农行')))
/** 连连分渠道明细文件 */
const llTaxFiles = computed(() => nonFinalTaxFiles.value.filter(f => (f.name || '').startsWith('连连')))
/** 税局目录下其余历史数据文件 */
const otherTaxFiles = computed(() =>
  nonFinalTaxFiles.value.filter(f => !(f.name || '').startsWith('农行') && !(f.name || '').startsWith('连连'))
)
/** 返回最终报送表的短标签 */
function taxFinalTag(name) {
  if ((name || '').includes('身份信息')) return '身份表'
  if ((name || '').includes('收入信息')) return '收入表'
  return '报送表'
}
const recent = computed(() => visibleFiles.value.slice(0, 8))
const allPackages = computed(() => state.packageCache[props.category] || [])
const packages = computed(() =>
  props.module ? allPackages.value.filter(p => !p.module || p.module === props.module) : allPackages.value
)
const latestPkg = computed(() => packages.value[0] || null)
const packagesOpen = computed(() => !!state.packageOpen[props.category])

const filteredFiles = computed(() => {
  const kw = drawerQuery.value.trim().toLowerCase()
  return kw ? visibleFiles.value.filter(f => (f.name || '').toLowerCase().includes(kw)) : visibleFiles.value
})
const pagedFiles = computed(() => {
  const start = (drawerPage.value - 1) * drawerPageSize.value
  return filteredFiles.value.slice(start, start + drawerPageSize.value)
})

const cols = [
  { key: 'name', label: '文件名', mono: true },
  { key: 'size', label: '大小', align: 'right', mono: true, format: v => fmtSize(v) },
  { key: 'mtime', label: '生成时间', mono: true }
]

function fmtSize(n) {
  if (!n && n !== 0) return '—'
  if (n < 1024) return n + ' B'
  if (n < 1048576) return (n / 1024).toFixed(1) + ' KB'
  return (n / 1048576).toFixed(1) + ' MB'
}

let refreshReqSeq = 0
let unmounted = false
async function refresh() {
  const mySeq = ++refreshReqSeq
  loading.value = true
  err.value = ''
  try {
    const res = await loadFiles(props.category)
    if (unmounted || mySeq !== refreshReqSeq) return
    if (res && res.error) err.value = res.error
  } catch (e) {
    if (unmounted || mySeq !== refreshReqSeq) return
    err.value = e.message || '文件列表加载失败'
  } finally {
    if (!unmounted && mySeq === refreshReqSeq) loading.value = false
  }
}

async function onDownload(f) {
  if (!f) return
  const key = `${f.category || props.category}:${f.rel_path}`
  if (fileBusy.value.has(key)) return
  const next = new Set(fileBusy.value)
  next.add(key)
  fileBusy.value = next
  try {
    await downloadFile(f.category || props.category, f.rel_path)
    if (unmounted) return
    showToast('已开始下载文件', 'info')
  } catch (e) {
    if (unmounted) return
    showToast(e.message || '下载失败', 'error')
  } finally {
    if (!unmounted) {
      const done = new Set(fileBusy.value)
      done.delete(key)
      fileBusy.value = done
    }
  }
}

async function onDownloadPackage(p) {
  if (!p || pkgBusy.value) return
  pkgBusy.value = p.rel_path
  try {
    await downloadFile(p.category || props.category, p.rel_path)
    if (unmounted) return
    showToast('已开始下载压缩包', 'info')
  } catch (e) {
    if (unmounted) return
    showToast(e.message || '打包下载失败', 'error')
  } finally {
    if (!unmounted) pkgBusy.value = ''
  }
}

function onTogglePackages() {
  togglePackages(props.category)
}

onMounted(refresh)
onUnmounted(() => {
  unmounted = true
  refreshReqSeq += 1
})
watch(() => props.category, () => {
  channelDetailsOpen.value = false
  drawerOpen.value = false
  drawerPage.value = 1
  drawerQuery.value = ''
  refresh()
})
watch(() => state.running, (running, prev) => {
  if (prev && !running && state.user) refresh()
})
</script>

<template>
  <div class="card report-files-card">
    <div class="chart-head report-files-head">
      <div class="card-title">
        <Icon name="folder" :size="16" />
        <span>{{ title }}</span>
        <span class="meta mono" v-if="visibleFiles.length">{{ visibleFiles.length }}</span>
      </div>
      <div class="report-files-actions">
        <button
          v-if="!isTax && latestPkg"
          class="btn-mini pkg-btn"
          type="button"
          :disabled="!!pkgBusy"
          :title="'下载本次任务全部输出：' + latestPkg.name"
          @click="onDownloadPackage(latestPkg)"
        >
          <Icon name="box" :size="12" />{{ pkgBusy === latestPkg.rel_path ? '打包中…' : '打包下载' }}
        </button>
        <button class="btn-mini" type="button" :disabled="loading" @click="refresh">
          <Icon name="refresh" :size="12" :class="{ 'spin-icon': loading }" />刷新
        </button>
        <button v-if="visibleFiles.length > (isTax ? 0 : 8)" class="btn-more" type="button" @click="drawerOpen = true; drawerPage = 1">
          查看全部 <Icon name="chevron" :size="13" />
        </button>
      </div>
    </div>

    <div v-if="err" class="error-banner files-err-banner" role="alert">
      <span>{{ err }}</span>
      <button class="btn-mini" type="button" @click="refresh">重试</button>
    </div>

    <template v-if="isTax">
      <div class="tax-top-zone">
        <div class="files-subhead">
          <span>最终报送文件</span>
          <span class="files-subhead-hint">合并去重后的税局标准导入表</span>
        </div>
        <Transition name="panel-reveal" mode="out-in">
          <div v-if="loading && !visibleFiles.length" key="tax-skel" class="panel-skeleton" aria-hidden="true">
            <div class="skeleton-shimmer sk-bar"></div>
            <div class="skeleton-shimmer sk-bar"></div>
          </div>
          <div v-else-if="!err && !finalTaxFiles.length" key="tax-empty" class="file-empty compact-empty">暂无最终报送文件，点击左侧生成按钮后将自动展示</div>
          <div v-else key="tax-list" class="final-file-list">
            <div v-for="f in finalTaxFiles" :key="f.category + f.rel_path" class="final-file-item">
              <Icon name="file" :size="16" />
              <div class="file-main">
                <div class="final-name-row">
                  <span class="final-tag">{{ taxFinalTag(f.name) }}</span>
                  <span class="fname" :title="f.name">{{ f.name }}</span>
                </div>
                <span class="fmeta">{{ fmtSize(f.size) }} · {{ f.mtime }}</span>
              </div>
              <button type="button" class="final-dl-btn" :disabled="fileBusy.has(`${f.category || category}:${f.rel_path}`)" @click="onDownload(f)">
                <Icon name="download" :size="12" />{{ fileBusy.has(`${f.category || category}:${f.rel_path}`) ? '下载中…' : '下载' }}
              </button>
            </div>
          </div>
        </Transition>

        <div v-if="packages.length" class="pkg-box tax-pkg-box">
          <div class="pkg-latest">
            <Icon name="box" :size="15" />
            <div class="pkg-main">
              <span class="pkg-name" :title="latestPkg.name">{{ latestPkg.name }}</span>
              <span class="pkg-meta">
                本次任务打包<span v-if="latestPkg.file_count != null"> · {{ latestPkg.file_count }} 个文件</span> · {{ fmtSize(latestPkg.size) }} · {{ latestPkg.mtime }}
              </span>
            </div>
            <button
              class="btn-mini pkg-btn"
              type="button"
              :disabled="!!pkgBusy"
              @click="onDownloadPackage(latestPkg)"
            >
              <Icon name="download" :size="12" />{{ pkgBusy === latestPkg.rel_path ? '打包中…' : '打包下载' }}
            </button>
            <button
              v-if="packages.length > 1"
              class="pkg-toggle"
              type="button"
              :aria-expanded="packagesOpen"
              @click="onTogglePackages"
            >
              历史 {{ packages.length }} 个 <Icon name="chevron" :size="12" :class="{ rotated: packagesOpen }" />
            </button>
          </div>
          <div class="grid-collapse" :class="{ open: packagesOpen }" :aria-hidden="!packagesOpen" :inert="!packagesOpen || undefined">
            <div class="grid-collapse-inner">
              <div class="pkg-history">
                <div v-for="p in packages" :key="p.rel_path" class="pkg-history-item">
                  <span class="pkg-hname" :title="p.name">{{ p.name }}</span>
                  <span class="pkg-hmeta">{{ p.file_count != null ? p.file_count + ' 个文件 · ' : '' }}{{ fmtSize(p.size) }} · {{ p.mtime }}</span>
                  <button type="button" class="pkg-link" :disabled="!!pkgBusy" @click="onDownloadPackage(p)">
                    {{ pkgBusy === p.rel_path ? '下载中…' : '下载' }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div v-else class="pkg-box tax-pkg-box pkg-placeholder">
          <div class="pkg-latest">
            <Icon name="box" :size="15" />
            <div class="pkg-main">
              <span class="pkg-name">打包下载</span>
              <span class="pkg-meta">执行生成任务后自动生成 ZIP 压缩包，支持一次下载全部文件</span>
            </div>
          </div>
        </div>
      </div>

      <div class="channel-collapse">
        <button
          type="button"
          class="channel-collapse-head"
          :aria-expanded="channelDetailsOpen"
          @click="channelDetailsOpen = !channelDetailsOpen"
        >
          <Icon name="chevron" :size="13" class="collapse-chevron" :class="{ rotated: channelDetailsOpen }" />
          <span class="channel-collapse-title">农行、连连明细</span>
          <span class="channel-collapse-meta mono">
            农行 {{ abcTaxFiles.length }} · 连连 {{ llTaxFiles.length }}<template v-if="otherTaxFiles.length"> · 其他 {{ otherTaxFiles.length }}</template>
          </span>
          <span class="channel-collapse-cue">{{ channelDetailsOpen ? '收起' : '展开' }}</span>
        </button>
        <div class="grid-collapse" :class="{ open: channelDetailsOpen }" :aria-hidden="!channelDetailsOpen" :inert="!channelDetailsOpen || undefined">
          <div class="grid-collapse-inner">
            <div class="channel-collapse-body">
              <div v-if="!nonFinalTaxFiles.length" class="file-empty compact-empty">暂无农行、连连分渠道明细文件</div>
              <template v-else>
                <div v-if="abcTaxFiles.length" class="channel-group">
                  <div class="channel-group-title">农行明细（{{ abcTaxFiles.length }}）</div>
                  <div v-for="f in abcTaxFiles" :key="f.category + f.rel_path" class="file-item compact-file-item">
                    <Icon name="file" :size="14" />
                    <div class="file-main">
                      <span class="fname" :title="f.name">{{ f.name }}</span>
                      <span class="fmeta">{{ fmtSize(f.size) }} · {{ f.mtime }}</span>
                    </div>
                    <button type="button" class="file-dl-link" :disabled="fileBusy.has(`${f.category || category}:${f.rel_path}`)" @click="onDownload(f)">
            <Icon v-if="fileBusy.has(`${f.category || category}:${f.rel_path}`)" name="spin" :size="12" class="spin-icon" />{{ fileBusy.has(`${f.category || category}:${f.rel_path}`) ? '下载中' : '下载' }}
          </button>
                  </div>
                </div>
                <div v-if="llTaxFiles.length" class="channel-group">
                  <div class="channel-group-title">连连明细（{{ llTaxFiles.length }}）</div>
                  <div v-for="f in llTaxFiles" :key="f.category + f.rel_path" class="file-item compact-file-item">
                    <Icon name="file" :size="14" />
                    <div class="file-main">
                      <span class="fname" :title="f.name">{{ f.name }}</span>
                      <span class="fmeta">{{ fmtSize(f.size) }} · {{ f.mtime }}</span>
                    </div>
                    <button type="button" class="file-dl-link" :disabled="fileBusy.has(`${f.category || category}:${f.rel_path}`)" @click="onDownload(f)">
            <Icon v-if="fileBusy.has(`${f.category || category}:${f.rel_path}`)" name="spin" :size="12" class="spin-icon" />{{ fileBusy.has(`${f.category || category}:${f.rel_path}`) ? '下载中' : '下载' }}
          </button>
                  </div>
                </div>
                <div v-if="otherTaxFiles.length" class="channel-group">
                  <div class="channel-group-title">其他历史文件（{{ otherTaxFiles.length }}）</div>
                  <div v-for="f in otherTaxFiles" :key="f.category + f.rel_path" class="file-item compact-file-item">
                    <Icon name="file" :size="14" />
                    <div class="file-main">
                      <span class="fname" :title="f.name">{{ f.name }}</span>
                      <span class="fmeta">{{ fmtSize(f.size) }} · {{ f.mtime }}</span>
                    </div>
                    <button type="button" class="file-dl-link" :disabled="fileBusy.has(`${f.category || category}:${f.rel_path}`)" @click="onDownload(f)">
            <Icon v-if="fileBusy.has(`${f.category || category}:${f.rel_path}`)" name="spin" :size="12" class="spin-icon" />{{ fileBusy.has(`${f.category || category}:${f.rel_path}`) ? '下载中' : '下载' }}
          </button>
                  </div>
                </div>
              </template>
            </div>
          </div>
        </div>
      </div>
    </template>

    <template v-else>
      <div v-if="packages.length" class="pkg-box">
        <div class="pkg-latest">
          <Icon name="box" :size="15" />
          <div class="pkg-main">
            <span class="pkg-name" :title="latestPkg.name">{{ latestPkg.name }}</span>
            <span class="pkg-meta">
              本次任务打包<span v-if="latestPkg.file_count != null"> · {{ latestPkg.file_count }} 个文件</span> · {{ fmtSize(latestPkg.size) }} · {{ latestPkg.mtime }}
            </span>
          </div>
          <button type="button" class="pkg-link" :disabled="!!pkgBusy" @click="onDownloadPackage(latestPkg)">
            <Icon v-if="pkgBusy === latestPkg.rel_path" name="spin" :size="12" class="spin-icon" />{{ pkgBusy === latestPkg.rel_path ? '打包中…' : '下载' }}
          </button>
          <button
            v-if="packages.length > 1"
            class="pkg-toggle"
            type="button"
            :aria-expanded="packagesOpen"
            @click="onTogglePackages"
          >
            历史 {{ packages.length }} 个 <Icon name="chevron" :size="12" :class="{ rotated: packagesOpen }" />
          </button>
        </div>
        <div class="grid-collapse" :class="{ open: packagesOpen }" :aria-hidden="!packagesOpen" :inert="!packagesOpen || undefined">
          <div class="grid-collapse-inner">
            <div class="pkg-history">
              <div v-for="p in packages" :key="p.rel_path" class="pkg-history-item">
                <span class="pkg-hname" :title="p.name">{{ p.name }}</span>
                <span class="pkg-hmeta">{{ p.file_count != null ? p.file_count + ' 个文件 · ' : '' }}{{ fmtSize(p.size) }} · {{ p.mtime }}</span>
                <button type="button" class="pkg-link" :disabled="!!pkgBusy" @click="onDownloadPackage(p)">
                  <Icon v-if="pkgBusy === p.rel_path" name="spin" :size="12" class="spin-icon" />{{ pkgBusy === p.rel_path ? '下载中…' : '下载' }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div v-if="loading && !visibleFiles.length" class="panel-skeleton" aria-hidden="true">
        <div class="skeleton-shimmer sk-bar"></div>
        <div class="skeleton-shimmer sk-bar"></div>
        <div class="skeleton-shimmer sk-bar"></div>
      </div>
      <div v-else-if="!err && !recent.length" class="file-empty">暂无输出文件，执行任务后将自动刷新</div>
      <div v-else class="file-list detail-file-list">
        <div v-for="f in recent" :key="f.category + f.rel_path" class="file-item">
          <Icon :name="(f.name || '').endsWith('.csv') ? 'file' : 'receipt'" :size="15" />
          <div class="file-main">
            <span class="fname" :title="f.name">{{ f.name }}</span>
            <span class="fmeta">{{ fmtSize(f.size) }} · {{ f.mtime }}</span>
          </div>
          <button type="button" class="file-dl-link" :disabled="fileBusy.has(`${f.category || category}:${f.rel_path}`)" @click="onDownload(f)">
            <Icon v-if="fileBusy.has(`${f.category || category}:${f.rel_path}`)" name="spin" :size="12" class="spin-icon" />{{ fileBusy.has(`${f.category || category}:${f.rel_path}`) ? '下载中' : '下载' }}
          </button>
        </div>
      </div>
    </template>

    <DataDrawer
      :open="drawerOpen"
      :title="title"
      subtitle="点击任意行即可下载"
      :columns="cols"
      :rows="pagedFiles"
      :total="filteredFiles.length"
      :page="drawerPage"
      :page-size="drawerPageSize"
      :loading="loading"
      :error="err"
      search-placeholder="搜索文件名"
      row-clickable
      @close="drawerOpen = false"
      @row-click="onDownload"
      @update:page="p => drawerPage = p"
      @update:page-size="s => { drawerPageSize = s; drawerPage = 1 }"
      @search="kw => { drawerQuery = kw; drawerPage = 1 }"
    >
      <template #tools>
        <button
          v-if="latestPkg"
          class="btn-mini"
          type="button"
          :disabled="!!pkgBusy"
          @click="onDownloadPackage(latestPkg)"
        >
          <Icon name="box" :size="12" />{{ pkgBusy === latestPkg.rel_path ? '打包中…' : '下载最近任务打包' }}
        </button>
      </template>
    </DataDrawer>
  </div>
</template>

<style scoped>
.report-files-head { margin-bottom: 12px; }
.report-files-actions {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.report-files-actions .btn-more {
  margin-left: 0;
}
.grid-collapse {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  transition: grid-template-rows 220ms var(--ease-out-expo), opacity 180ms var(--ease-out-expo);
}
.grid-collapse.open {
  grid-template-rows: 1fr;
  opacity: 1;
}
.grid-collapse-inner {
  overflow: hidden;
  min-height: 0;
}
@media (max-width: 768px) {
  .report-files-head { flex-wrap: wrap; gap: 8px; }
  .report-files-actions { margin-left: 0; width: 100%; }
}
.pkg-btn {
  border-color: var(--primary);
  color: var(--primary);
}
.pkg-btn:hover {
  background: var(--primary);
  color: var(--text-on-primary);
}
.pkg-box {
  margin-bottom: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--surface-subtle);
}
.pkg-latest {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 10px;
}
.pkg-latest > svg {
  width: 16px;
  height: 16px;
  color: var(--primary);
  flex-shrink: 0;
}
.pkg-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.pkg-name {
  font-size: 13px;
  color: var(--text-main);
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pkg-meta {
  font-size: 11px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pkg-link {
  border: 0;
  background: transparent;
  font: inherit;
  cursor: pointer;
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  padding: 4px 2px;
}
.pkg-link:hover { text-decoration: underline; }
.file-dl-link {
  border: 0;
  background: transparent;
  font: inherit;
  cursor: pointer;
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  padding: 4px 2px;
}
.file-dl-link:hover { text-decoration: underline; }
.pkg-toggle {
  border: none;
  background: transparent;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  white-space: nowrap;
  padding: 4px 2px;
}
.pkg-toggle svg { transition: transform 0.15s var(--ease-out-expo); }
.pkg-toggle svg.rotated { transform: rotate(90deg); }
.pkg-history {
  border-top: 1px solid var(--border-subtle);
  max-height: 180px;
  overflow-y: auto;
  padding: 4px 10px;
}
.pkg-history-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 0;
  border-bottom: 1px solid var(--border-subtle);
}
.pkg-history-item:last-child { border-bottom: none; }
.pkg-hname {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  color: var(--text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pkg-hmeta {
  font-size: 11px;
  color: var(--text-muted);
  font-family: var(--font-mono);
  white-space: nowrap;
}
@media (max-width: 768px) {
  .pkg-latest { flex-wrap: wrap; gap: 6px 8px; }
  .pkg-main { flex: 1 1 160px; }
  .pkg-meta { white-space: normal; }
  .pkg-link { min-width: 44px; min-height: 34px; display: inline-flex; align-items: center; justify-content: center; }
  .pkg-toggle { min-height: 34px; }
  .pkg-history-item {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-rows: auto auto;
    gap: 2px 10px;
    align-items: center;
  }
  .pkg-hname {
    grid-column: 1;
    grid-row: 1;
    white-space: normal;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    word-break: break-all;
  }
  .pkg-hmeta {
    grid-column: 1;
    grid-row: 2;
    white-space: normal;
  }
  .pkg-history-item .pkg-link {
    grid-column: 2;
    grid-row: 1 / span 2;
    align-self: center;
  }
  .report-files-card .file-main .fname {
    white-space: normal;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    word-break: break-all;
  }
  .file-dl-link {
    min-width: 44px;
    min-height: 34px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .final-file-item {
    flex-wrap: wrap;
    align-items: flex-start;
    gap: 8px;
  }
  .final-file-item .file-main {
    flex: 1 1 calc(100% - 30px);
  }
  .final-name-row {
    flex-wrap: wrap;
  }
  .final-name-row .fname {
    white-space: normal;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
  }
  .final-dl-btn {
    margin-left: auto;
    min-height: 34px;
  }
}
.file-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.file-main .fname {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.file-main .fmeta {
  font-size: 11px;
}
.tax-top-zone {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.files-subhead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-sub);
}
.files-subhead-hint {
  font-size: 11px;
  font-weight: 400;
  color: var(--text-muted);
}
.final-file-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.final-file-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-control);
  background: var(--primary-soft);
}
.final-file-item > svg {
  color: var(--primary);
  flex-shrink: 0;
}
.final-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.final-name-row .fname {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.final-tag {
  font-size: 11px;
  font-weight: 500;
  color: var(--primary);
  background: var(--card-bg);
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-badge);
  padding: 0 6px;
  line-height: 18px;
  flex-shrink: 0;
}
.final-dl-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  border: 1px solid var(--primary);
  border-radius: var(--radius-control);
  background: var(--card-bg);
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background 0.15s var(--ease-out-expo), color 0.15s var(--ease-out-expo);
}
.final-dl-btn:hover {
  background: var(--primary);
  color: var(--text-on-primary);
}
.tax-pkg-box {
  margin-bottom: 0;
}
.pkg-placeholder .pkg-latest > svg {
  color: var(--text-muted);
}
.pkg-placeholder .pkg-name {
  color: var(--text-sub);
}
.channel-collapse {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--surface-subtle);
  overflow: hidden;
}
.channel-collapse-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border: none;
  background: transparent;
  color: var(--text-sub);
  font-size: 13px;
  cursor: pointer;
  text-align: left;
  transition: background 0.14s var(--ease-out-expo), color 0.14s var(--ease-out-expo);
}
.channel-collapse-head:hover {
  background: var(--border-subtle);
  color: var(--text-main);
}
.collapse-chevron {
  flex-shrink: 0;
  color: var(--text-muted);
  transition: transform 0.15s var(--ease-out-expo);
}
.collapse-chevron.rotated {
  transform: rotate(90deg);
}
.channel-collapse-title {
  font-weight: 500;
  color: var(--text-main);
  white-space: nowrap;
}
.channel-collapse-meta {
  font-size: 11px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.channel-collapse-cue {
  margin-left: auto;
  font-size: 12px;
  color: var(--primary);
  white-space: nowrap;
  flex-shrink: 0;
}
.channel-collapse-body {
  border-top: 1px solid var(--border);
  background: var(--card-bg);
  max-height: 260px;
  overflow-y: auto;
  padding: 6px 10px;
}
.channel-group + .channel-group {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--border-subtle);
}
.channel-group-title {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  padding: 2px 6px 4px;
}
.compact-file-item {
  padding: 7px 6px;
}
.compact-empty {
  padding: 14px 0;
}
.detail-file-list {
  flex: 1;
  min-height: 180px;
  max-height: calc(100dvh - 330px);
  overflow-y: auto;
}
.report-files-card {
  padding: 16px 18px;
}
.report-files-card .file-item {
  padding: 6px 8px;
}
.files-err-banner {
  margin-bottom: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.panel-skeleton { display: flex; flex-direction: column; gap: 8px; padding: 8px 0; }
.sk-bar { height: 28px; width: 100%; }
</style>
