<script setup>
import { ref, computed } from 'vue'
import * as api from '../api'
import Icon from '../components/Icon.vue'
import EChart from '../components/EChart.vue'
import DataDrawer from '../components/DataDrawer.vue'
import AnalyticsRange from '../components/AnalyticsRange.vue'
import { fmtNum, fmtMoney } from '../utils/format'
import { CHART_COLORS, hbarRankOption, columnOption } from '../utils/chartTheme'
import { useAnalytics } from '../composables/useAnalytics'

const { range, data, loading, error, refresh, onRangeChange, exportExcel } = useAnalytics(
  'product',
  (days, start, end) => api.getProductAnalytics(days, 10, start, end)
)

const packsOption = computed(() => hbarRankOption(
  (data.value?.packs || []).map(x => ({ name: x.title, value: x.orders })),
  { seriesName: '订单数', valueFmt: fmtMoney }
))

const magazinesOption = computed(() => hbarRankOption(
  (data.value?.magazines || []).map(x => ({ name: x.name, value: x.quantity })),
  { seriesName: '销量(册)', valueFmt: fmtNum }
))

const publishersOption = computed(() => hbarRankOption(
  (data.value?.publishers || []).map(x => ({ name: x.press, value: x.quantity })),
  { seriesName: '销量(册)', color: CHART_COLORS.slateDark, valueFmt: fmtNum }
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
    { valueFmt: fmtMoney, barMaxWidth: 32, top: 24 }
  )
})

const DIM_META = {
  pack: { title: '套餐销量排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '套餐名称' }, { key: 'orders', label: '订单数', align: 'right', mono: true, format: fmtNum }, { key: 'gmv', label: 'GMV', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] },
  magazine: { title: '杂志销量排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '杂志名称' }, { key: 'press', label: '出版社' }, { key: 'quantity', label: '销量(册)', align: 'right', mono: true, format: fmtNum }, { key: 'orders', label: '明细行数', align: 'right', mono: true, format: fmtNum }, { key: 'gmv', label: '销售额', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] },
  publisher: { title: '出版社排行（全量）', cols: [{ key: 'rank', label: '#', align: 'right', mono: true }, { key: 'name', label: '出版社' }, { key: 'quantity', label: '销量(册)', align: 'right', mono: true, format: fmtNum }, { key: 'orders', label: '明细行数', align: 'right', mono: true, format: fmtNum }, { key: 'gmv', label: '销售额', align: 'right', mono: true, format: v => '¥' + fmtMoney(v) }] },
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
    <div v-if="error" class="error-banner">{{ error }}</div>

    <AnalyticsRange :initial-days="90" initial-key="90d" @change="onRangeChange" @refresh="refresh">
      <template #actions>
        <button class="btn-outline" @click="exportExcel">导出明细 Excel</button>
      </template>
    </AnalyticsRange>

    <template v-if="!data && loading">
      <div class="chart-grid-2 product-skeleton-grid" aria-busy="true" aria-label="商品分析数据加载中">
        <div v-for="i in 4" :key="i" class="card skeleton-card">
          <div class="skeleton-line skeleton-title"></div>
          <div class="skeleton-chart"></div>
        </div>
      </div>
      <div class="card skeleton-card" style="margin-top:16px">
        <div class="skeleton-line skeleton-title"></div>
        <div class="skeleton-chart skeleton-chart-sm"></div>
      </div>
    </template>

    <template v-if="data">
      <div class="chart-grid-2">
        <div class="card chart-card">
          <div class="card-title"><Icon name="file" />套餐销量 TOP 10<button class="btn-more" @click="openRankDrawer('pack')">查看更多 <Icon name="chevron" :size="13" /></button></div>
          <EChart :option="packsOption" height="300px" mobile-height="260px" name="商品分析-套餐" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="file" />杂志销量 TOP 10<button class="btn-more" @click="openRankDrawer('magazine')">查看更多 <Icon name="chevron" :size="13" /></button></div>
          <EChart :option="magazinesOption" height="300px" mobile-height="260px" name="商品分析-杂志" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="chart" />出版社排行 TOP 10<button class="btn-more" @click="openRankDrawer('publisher')">查看更多 <Icon name="chevron" :size="13" /></button></div>
          <EChart :option="publishersOption" height="300px" mobile-height="260px" name="商品分析-出版社" />
        </div>
        <div class="card chart-card">
          <div class="card-title"><Icon name="receipt" />退款商品 TOP 10<button class="btn-more" @click="openRankDrawer('refund')">查看更多 <Icon name="chevron" :size="13" /></button></div>
          <EChart :option="refundOption" height="300px" mobile-height="260px" name="商品分析-退款商品" />
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-title"><Icon name="chart" />年级分布（订单数）</div>
        <EChart :option="gradeOption" height="280px" mobile-height="220px" name="商品分析-年级" />
      </div>
    </template>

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
.skeleton-card { padding: 16px; }
.skeleton-line, .skeleton-chart {
  border-radius: 6px;
  background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 50%, #f1f5f9 75%);
  background-size: 200% 100%;
  animation: product-shimmer 1.4s ease-in-out infinite;
}
.skeleton-title { width: 38%; height: 18px; margin-bottom: 14px; }
.skeleton-chart { width: 100%; height: 280px; }
.skeleton-chart-sm { height: 220px; }
@media (max-width: 768px) {
  .skeleton-chart { height: 240px; }
  .skeleton-chart-sm { height: 200px; }
}
@keyframes product-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
</style>
