<script setup>
import { ref, computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import KpiCard from '../components/KpiCard.vue'
import SkeletonBlock from '../components/SkeletonBlock.vue'
import EmptyState from '../components/EmptyState.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney, fmtCompactNum } from '../utils/format'
import { CHART_COLORS, hbarRankOption, columnOption } from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { range, data, loading, exporting, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'product',
  (days, start, end, signal) => api.getProductAnalytics(days, 10, start, end, signal)
)

const summary = computed(() => {
  const d = data.value
  if (!d) return null
  const sum = (arr, key) => (arr || []).reduce((s, x) => s + Number(x[key] || 0), 0)
  return {
    packOrders: sum(d.packs, 'orders'),
    magazineQty: sum(d.magazines, 'quantity'),
    publisherCount: d.total_publishers ?? (d.publishers || []).length,
    hasTotalPublishers: d.total_publishers != null,
    refundAmount: sum(d.refund_top, 'refund_amount')
  }
})

const packsOption = computed(() => hbarRankOption(
  (data.value?.packs || []).map(x => ({ name: x.title, value: x.orders })),
  { seriesName: '订单数', valueFmt: fmtCompactNum }
))

const magazinesOption = computed(() => hbarRankOption(
  (data.value?.magazines || []).map(x => ({ name: x.name, value: x.quantity })),
  { seriesName: '销量（册）', valueFmt: fmtNum }
))

const publishersOption = computed(() => hbarRankOption(
  (data.value?.publishers || []).map(x => ({ name: x.press, value: x.quantity })),
  { seriesName: '销量（册）', color: CHART_COLORS.slateDark, valueFmt: fmtNum }
))

const refundOption = computed(() => hbarRankOption(
  (data.value?.refund_top || []).map(x => ({ name: x.name, value: x.refund_amount })),
  { seriesName: '退款金额', color: CHART_COLORS.danger, valueFmt: v => '¥' + fmtMoney(v) }
))

const gradeOption = computed(() => {
  const g = data.value?.grades || []
  return columnOption(
    g.map(x => x.grade_name),
    g.map(x => x.orders),
    { valueFmt: fmtCompactNum, barMaxWidth: 32, top: 24 }
  )
})

const DIM_META = {
  pack: { title: '套餐销量排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '套餐名称' }, { key: 'orders', label: '订单数', align: 'right', mono: true, format: fmtNum }, { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] },
  magazine: { title: '杂志销量排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '杂志名称' }, { key: 'press', label: '出版社' }, { key: 'quantity', label: '销量（册）', align: 'right', mono: true, format: fmtNum }, { key: 'orders', label: '明细行数', align: 'right', mono: true, format: fmtNum }, { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] },
  publisher: { title: '出版社排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '出版社' }, { key: 'quantity', label: '销量（册）', align: 'right', mono: true, format: fmtNum }, { key: 'orders', label: '明细行数', align: 'right', mono: true, format: fmtNum }, { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] },
  refund: { title: '退款商品排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '商品名称' }, { key: 'refund_orders', label: '退款订单', align: 'right', mono: true, format: fmtNum }, { key: 'refund_amount', label: '退款金额', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] }
}
const drawer = ref({ open: false, dim: 'pack', loading: false, error: '', rows: [], total: 0, page: 1, pageSize: 20, q: '' })
let drawerReqSeq = 0
const drawerMeta = computed(() => DIM_META[drawer.value.dim] || DIM_META.pack)
async function loadRankDrawer() {
  const mySeq = ++drawerReqSeq
  drawer.value.loading = true
  drawer.value.error = ''
  try {
    const r = await api.getProductRankPage(drawer.value.dim, range.value.days, range.value.start, range.value.end, drawer.value.page, drawer.value.pageSize, drawer.value.q)
    if (mySeq !== drawerReqSeq) return
    drawer.value.rows = r.data.rows || []
    drawer.value.total = r.data.total || 0
  } catch (e) {
    if (mySeq !== drawerReqSeq) return
    drawer.value.rows = []
    drawer.value.total = 0
    drawer.value.error = e.message || '加载失败'
  } finally {
    if (mySeq === drawerReqSeq) drawer.value.loading = false
  }
}
function openRankDrawer(dim) {
  drawer.value.dim = dim
  drawer.value.q = ''
  drawer.value.page = 1
  drawer.value.open = true
  loadRankDrawer()
}
</script>

<template>
  <div class="analytics-page">
    <div v-if="error" class="error-banner dash-error-banner" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="btn-mini" @click="refresh">重试</button>
    </div>

    <AnalyticsRange :initial-days="90" initial-key="90d" :loading="loading" :data-as-of="data?.data_as_of || ''" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button type="button" class="btn-outline" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出商品汇总 Excel' }}</button>
      </template>
    </AnalyticsRange>

    <Transition name="panel-reveal" mode="out-in">
      <div v-if="loading && !data" key="prod-skel" class="page-stack">
        <SkeletonBlock preset="kpi" :count="4" />
        <SkeletonBlock preset="charts2" height="300px" />
        <SkeletonBlock preset="chart" height="280px" />
      </div>
      <div v-else-if="data" key="prod-body" class="analytics-body" :class="{ 'is-refetching': loading }">
      <div v-if="summary" class="kpi-grid">
        <KpiCard label="TOP 10 套餐订单" icon="box" badge="TOP 10" :value="summary.packOrders" unit="笔" caption="套餐排行 TOP 10 订单汇总" :stagger-index="0" />
        <KpiCard label="TOP 10 杂志册数" icon="book" badge="TOP 10" :value="summary.magazineQty" unit="册" caption="杂志排行 TOP 10 销量汇总" :stagger-index="1" />
        <KpiCard :label="summary.hasTotalPublishers ? '活跃出版社' : '上榜出版社'" icon="layers" :badge="summary.hasTotalPublishers ? '全量' : 'TOP 10'" :value="summary.publisherCount" unit="家" :caption="summary.hasTotalPublishers ? '区间内有销量的出版社（TOP 10 榜单展示）' : '排行 TOP 10 出版社数量（上限 10 家）'" :stagger-index="2" />
        <KpiCard label="TOP 10 退款额" icon="receipt" badge="警示" :badge-tone="summary.refundAmount > 0 ? 'err' : 'neutral'" :value="summary.refundAmount" prefix="¥" caption="退款商品 TOP 10 金额汇总" :stagger-index="3" />
      </div>
      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="file" :size="16" />套餐销量 TOP 10</div>
            <button class="btn-more" type="button" @click="openRankDrawer('pack')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <EChart :option="packsOption" :empty="!(data.packs || []).length" height="300px" mobile-height="260px" name="商品分析-套餐" />
        </div>
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="file" :size="16" />杂志销量 TOP 10</div>
            <button class="btn-more" type="button" @click="openRankDrawer('magazine')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <EChart :option="magazinesOption" :empty="!(data.magazines || []).length" height="300px" mobile-height="260px" name="商品分析-杂志" />
        </div>
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="chart" :size="16" />出版社排行 TOP 10</div>
            <button class="btn-more" type="button" @click="openRankDrawer('publisher')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <EChart :option="publishersOption" :empty="!(data.publishers || []).length" height="300px" mobile-height="260px" name="商品分析-出版社" />
        </div>
        <div class="card chart-card">
          <div class="chart-head">
            <div class="card-title"><Icon name="receipt" :size="16" />退款商品 TOP 10</div>
            <button class="btn-more" type="button" @click="openRankDrawer('refund')">查看更多 <Icon name="chevron" :size="13" /></button>
          </div>
          <EChart :option="refundOption" :empty="!(data.refund_top || []).length" height="300px" mobile-height="260px" name="商品分析-退款商品" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="chart-head"><div class="card-title"><Icon name="chart" :size="16" />年级分布（订单数）</div></div>
        <EChart :option="gradeOption" :empty="!(data.grades || []).length" height="280px" mobile-height="220px" name="商品分析-年级" />
      </div>
    </div>
      <EmptyState v-else key="prod-empty" tone="error" title="商品分析数据加载失败" :description="error || '请检查网络后重试'" retry @retry="refresh" />
    </Transition>

    <DataDrawer
      :open="drawer.open"
      :title="drawerMeta.title"
      :columns="drawerMeta.cols"
      :rows="drawer.rows"
      :total="drawer.total"
      :page="drawer.page"
      :page-size="drawer.pageSize"
      :loading="drawer.loading"
      :error="drawer.error"
      search-placeholder="搜索名称或出版社"
      @close="drawer.open = false"
      @update:page="p => { drawer.page = p; loadRankDrawer() }"
      @update:page-size="s => { drawer.pageSize = s; drawer.page = 1; loadRankDrawer() }"
      @search="kw => { drawer.q = kw; drawer.page = 1; loadRankDrawer() }"
    />
  </div>
</template>

<style scoped>
.btn-more :deep(svg) { transition: transform 180ms var(--ease-out-expo); }
.btn-more:hover :deep(svg) { transform: translateX(2px); }
</style>
