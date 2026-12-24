// 分析页通用组合式：统一管理「时间范围 + 数据/加载/错误状态 + 加载 + 导出」。
// 8 个分析页原本各自复制了 ~25 行同样的样板代码，这里收敛为一处。
import { ref, onMounted } from 'vue'
import * as api from '../api'

/**
 * @param {string} topic 导出主题（与后端 /api/export/{topic} 对应）
 * @param {(days:number, start:?string, end:?string) => Promise<any>} fetcher 拉数函数
 * @param {object} [options]
 * @param {number} [options.days=90] 默认时间跨度
 * @param {boolean} [options.autoLoad=true] 挂载后是否自动加载（页面有前置异步逻辑时设 false）
 * @param {(data:any)=>Promise<void>|void} [options.onLoaded] 数据就绪后的页面特有处理
 * @returns {{range, data, loading, error, load, onRangeChange, exportExcel}}
 */
export function useAnalytics(topic, fetcher, options = {}) {
  const { days = 90, autoLoad = true, onLoaded = null } = options

  const range = ref({ days, start: null, end: null })
  const data = ref(null)
  const loading = ref(false)
  const error = ref('')

  let reqSeq = 0
  async function load() {
    const mySeq = ++reqSeq
    loading.value = true
    error.value = ''
    try {
      const res = await fetcher(range.value.days, range.value.start, range.value.end)
      if (mySeq !== reqSeq) return
      data.value = res.data
      if (onLoaded) await onLoaded(res.data)
    } catch (e) {
      if (mySeq !== reqSeq) return
      error.value = e.message || '加载失败'
    } finally {
      if (mySeq === reqSeq) loading.value = false
    }
  }

  function onRangeChange(r) {
    range.value = r
    load()
  }

  async function exportExcel() {
    try {
      await api.downloadExport(topic, range.value.days, range.value.start, range.value.end)
    } catch (e) {
      error.value = e.message || '导出失败'
    }
  }

  if (autoLoad) onMounted(load)

  return { range, data, loading, error, load, onRangeChange, exportExcel }
}
