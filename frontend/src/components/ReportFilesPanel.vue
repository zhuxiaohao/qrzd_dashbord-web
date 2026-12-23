<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useStore } from '../store'
import Icon from './Icon.vue'
import DataDrawer from './DataDrawer.vue'

const props = defineProps({
  category: { type: String, default: 'tax' }, // 'tax' | 'detail'
  module: { type: String, default: '' } // 当前页面模块（tax/detail/finance），用于只展示本模块的任务打包
})

const { state, loadFiles, downloadFile, togglePackages } = useStore()
const loading = ref(false)
const err = ref('')
const drawerOpen = ref(false)
const drawerQuery = ref('')
const drawerPage = ref(1)
const drawerPageSize = ref(20)
const pkgBusy = ref('')

const title = computed(() => props.category === 'tax' ? '税局报送输出文件' : '对账单输出文件')
const files = computed(() => state.fileCache[props.category] || [])
const recent = computed(() => files.value.slice(0, 6))
const allPackages = computed(() => state.packageCache[props.category] || [])
const packages = computed(() =>
  props.module ? allPackages.value.filter(p => !p.module || p.module === props.module) : allPackages.value
)
const latestPkg = computed(() => packages.value[0] || null)
const packagesOpen = computed(() => !!state.packageOpen[props.category])

const filteredFiles = computed(() => {
  const kw = drawerQuery.value.trim().toLowerCase()
  return kw ? files.value.filter(f => (f.name || '').toLowerCase().includes(kw)) : files.value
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

async function refresh() {
  loading.value = true
  err.value = ''
  try {
    await loadFiles(props.category)
  } catch (e) {
    err.value = e.message || '文件列表加载失败'
  } finally {
    loading.value = false
  }
}

async function onDownload(f) {
  err.value = ''
  try {
    await downloadFile(f.category || props.category, f.rel_path)
  } catch (e) {
    err.value = e.message || '下载失败'
  }
}

async function onDownloadPackage(p) {
  if (!p || pkgBusy.value) return
  err.value = ''
  pkgBusy.value = p.rel_path
  try {
    await downloadFile(p.category || props.category, p.rel_path)
  } catch (e) {
    err.value = e.message || '打包下载失败'
  } finally {
    pkgBusy.value = ''
  }
}

function onTogglePackages() {
  togglePackages(props.category)
}

onMounted(refresh)
watch(() => props.category, refresh)
watch(() => state.running, (running, prev) => {
  if (prev && !running) refresh()
})
</script>

<template>
  <div class="card report-files-card">
    <div class="card-title">
      <Icon name="folder" :size="16" />
      <span>{{ title }}</span>
      <span class="meta mono" v-if="files.length">{{ files.length }}</span>
      <div class="report-files-actions">
        <button
          v-if="latestPkg"
          class="btn-mini pkg-btn"
          type="button"
          :disabled="!!pkgBusy"
          :title="'下载本次任务全部输出：' + latestPkg.name"
          @click="onDownloadPackage(latestPkg)"
        >
          <Icon name="box" :size="12" />{{ pkgBusy === latestPkg.rel_path ? '打包中...' : '打包下载' }}
        </button>
        <button class="btn-mini" type="button" :disabled="loading" @click="refresh">
          <Icon name="refresh" :size="12" />刷新
        </button>
        <button v-if="files.length > 6" class="btn-more" type="button" @click="drawerOpen = true; drawerPage = 1">
          查看全部 <Icon name="chevron" :size="13" />
        </button>
      </div>
    </div>

    <div v-if="err" class="error-banner" style="margin-bottom:8px">{{ err }}</div>

    <div v-if="packages.length" class="pkg-box">
      <div class="pkg-latest">
        <Icon name="box" :size="15" />
        <div class="pkg-main">
          <span class="pkg-name" :title="latestPkg.name">{{ latestPkg.name }}</span>
          <span class="pkg-meta">
            本次任务打包<span v-if="latestPkg.file_count != null"> · {{ latestPkg.file_count }} 个文件</span> · {{ fmtSize(latestPkg.size) }} · {{ latestPkg.mtime }}
          </span>
        </div>
        <a href="javascript:void(0)" class="pkg-link" @click.prevent="onDownloadPackage(latestPkg)">
          {{ pkgBusy === latestPkg.rel_path ? '下载中...' : '下载' }}
        </a>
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
      <div v-if="packagesOpen" class="pkg-history">
        <div v-for="p in packages" :key="p.rel_path" class="pkg-history-item">
          <span class="pkg-hname" :title="p.name">{{ p.name }}</span>
          <span class="pkg-hmeta">{{ p.file_count != null ? p.file_count + ' 个文件 · ' : '' }}{{ fmtSize(p.size) }} · {{ p.mtime }}</span>
          <a href="javascript:void(0)" class="pkg-link" @click.prevent="onDownloadPackage(p)">
            {{ pkgBusy === p.rel_path ? '下载中...' : '下载' }}
          </a>
        </div>
      </div>
    </div>
    <div v-if="loading && !files.length" class="file-empty">加载中...</div>
    <div v-else-if="!recent.length" class="file-empty">暂无输出文件，执行任务后将自动刷新</div>
    <div v-else class="file-list">
      <div v-for="f in recent" :key="f.category + f.rel_path" class="file-item">
        <Icon :name="(f.name || '').endsWith('.csv') ? 'file' : 'receipt'" :size="15" />
        <div class="file-main">
          <span class="fname" :title="f.name">{{ f.name }}</span>
          <span class="fmeta">{{ fmtSize(f.size) }} · {{ f.mtime }}</span>
        </div>
        <a href="javascript:void(0)" @click.prevent="onDownload(f)">下载</a>
      </div>
    </div>

    <DataDrawer
      :open="drawerOpen"
      :title="title"
      subtitle="点击任意行即可下载"
      :columns="cols"
      :rows="pagedFiles"
      :total="filteredFiles.length"
      :page="drawerPage"
      :page-size="drawerPageSize"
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
          <Icon name="box" :size="12" />{{ pkgBusy === latestPkg.rel_path ? '打包中...' : '下载最近任务打包' }}
        </button>
      </template>
    </DataDrawer>
  </div>
</template>

<style scoped>
.report-files-actions {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.report-files-actions .btn-more {
  margin-left: 0;
}
.pkg-btn {
  border-color: var(--primary);
  color: var(--primary);
}
.pkg-btn:hover {
  background: var(--primary);
  color: #FFFFFF;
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
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  padding: 4px 2px;
}
.pkg-link:hover { text-decoration: underline; }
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
.pkg-toggle svg { transition: transform 0.15s ease; }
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
  .pkg-link { min-width: 44px; min-height: 32px; display: inline-flex; align-items: center; justify-content: center; }
  .pkg-toggle { min-height: 32px; }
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
</style>
