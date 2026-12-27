import { createApp } from 'vue'
import App from './App.vue'
import { showToast } from './store'
import './style.css'
import './analytics.css'

const app = createApp(App)

app.config.errorHandler = (err, _instance, info) => {
  console.error('[qrzd] 未捕获异常:', err, info)
  try {
    showToast('页面出现异常，请刷新或重试', 'error')
  } catch (_) {
    // 忽略提示组件自身异常，避免错误处理递归
  }
}

app.mount('#app')
