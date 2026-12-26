# QRZD 全 19 页视觉与动效精修 · 执行状态回填

- **方案文档**：`issue/待开发需求/qrzd_full_19pages_ui_master_agent_plan.md`
- **视觉原型**：`issue/待开发需求/qrzd_19_1_1_1.html`（与用户 Downloads 副本 SHA256 一致：`2dd796f79790d28726e7ea51633b1927b63e0e9835bb7d1ff7a30e47f74ae86d`）
- **代码提交**：`3817ef1` — `feat(ui): 全站 19 页大厂级视觉与动效精修（Wave 1-5）`（已推送 `origin/main`，非强推）
- **基准提交**：`add54d1`
- **验证策略**：按 CI 全套（前端 `npm run build`、`npm run check:bundle`、第六章 4 项静态扫描、`npm run test:responsive`；后端 pytest 由 CI 验证并跟踪）

## 验证汇总

| 验证项 | 命令 | 结果 |
| --- | --- | --- |
| 前端生产构建 | `cd frontend && npm run build` | ✅ 通过（683 modules transformed，0 报错） |
| 入口包体积预算 | `cd frontend && npm run check:bundle` | ✅ 通过（入口 JS gzip `23.65 kB / 120 kB`） |
| 静态清零 1：纯文本加载占位 | `grep -rn "加载中\.\.\." frontend/src/views/ frontend/src/components/` | ✅ 0 命中 |
| 静态清零 2：未定义死类 `.span2` | `grep -rn 'class="[^"]*span2' frontend/src/views/ \| grep -v 's-span2'` | ✅ 0 命中 |
| 静态清零 3：重复 `.fu-badge` | `grep -rn "\.fu-badge" frontend/src/` | ✅ 仅 `analytics.css:429` 一处 |
| 静态清零 4：死组件 `BottomBar` | `grep -rn "BottomBar" frontend/src/` | ✅ 0 命中 |
| 19 路由 × 6 视口响应式巡检 | `BASE_URL=http://127.0.0.1:4173 npm run test:responsive` | ✅ 114/114 PASS（`360×812` / `390×844` / `667×375` / `768×1024` / `1280×720` / `2560×1440`） |
| 后端 pytest | `pytest -q backend/tests` | ⏳ 由 CI `backend-pytest` 作业验证并跟踪；本机基线缺 `pandas` 依赖，未改后端或测试 |
| 两段式生产部署 | `python scripts/pipeline_deploy.py` | ✅ 完成（镜像 `sha256:e43a51733642eb7361d84572d51f44b12981469e602fed30e127ca531c6ea355`；`qrzd-ops` / `qrzd-worker` running (healthy)；公网 `/` 与 `/api/health` 均 200；新入口资源 `index-CFvf2asV.js` / `index-BWOETcy6.css` 均 200；线上运行镜像与打包机镜像一致） |

> 说明：Windows 本地 `npx.cmd` 无法被旧巡检脚本的 `spawn` 直接拉起（CI 为 Ubuntu 无此问题）。巡检通过脚本自带的 `BASE_URL` 覆盖指向本地 `vite preview` 服务执行，未修改测试脚本、未放宽任何断言。

## 一、全局基础设施（Wave 1）

| 项目 | 状态 | commit | 验证结果 |
| --- | --- | --- | --- |
| 2.1 设计令牌与动效原语（`style.css` / `analytics.css`） | 已完成 | `3817ef1` | build + check:bundle 通过；静态扫描 3 通过 |
| 2.2 `useCountUp.js` 数字滚动 | 已完成 | `3817ef1` | build 通过；KPI 卡片与 ScreenView 接入 |
| 2.3 `KpiCard.vue` 统一旗舰 KPI 卡 | 已完成 | `3817ef1` | build 通过；19 页响应式巡检通过 |
| 2.4 `ToastHost.vue` + `store.js` 全局通知 | 已完成 | `3817ef1` | build 通过；`BottomBar` 引用清零 |
| 2.5 `chartTheme.js` / `EChart.vue` 视觉引擎 | 已完成 | `3817ef1` | build 通过；沿用仓库现有 ECharts 6，未改依赖 |
| `SkeletonBlock.vue` / `EmptyState.vue` | 已完成 | `3817ef1` | build 通过；纯文本加载占位清零 |

## 二、壳层与公共组件（Wave 2）

| 项目 | 状态 | commit | 验证结果 |
| --- | --- | --- | --- |
| `App.vue` 壳层（ToastHost、启动屏、面包屑、视图过渡、预取） | 已完成 | `3817ef1` | build + 响应式巡检通过 |
| 删除死组件 `BottomBar.vue` | 已完成 | `3817ef1` | 静态扫描 4 = 0 命中 |
| `Login.vue` 登录页 | 已完成 | `3817ef1` | 6 视口登录巡检通过（`.g-submit` 保留） |
| `AnalyticsRange.vue` 时间范围控件 | 已完成 | `3817ef1` | build + 响应式巡检通过 |
| `DataDrawer.vue` 明细抽屉 + `useScrollLock.js` | 已完成 | `3817ef1` | build + 响应式巡检通过 |
| `FollowupModal.vue` 跟进弹窗 | 已完成 | `3817ef1` | build + 响应式巡检通过 |
| `SearchSelect.vue` 商户搜索选择器 | 已完成 | `3817ef1` | build + 响应式巡检通过 |
| `LogConsole.vue` 暗色终端日志 | 已完成 | `3817ef1` | build + 响应式巡检通过 |
| `StatusPanel.vue` 流光进度条 / `ReportFilesPanel.vue` 骨架屏 | 已完成 | `3817ef1` | build + 响应式巡检通过 |

## 三、全 19 页逐页精修（Wave 3–5）

| 页 | 页面 / 文件 | 状态 | commit | 关键修复与验证 |
| --- | --- | --- | --- | --- |
| 1 | 登录页 `Login.vue` | 已完成 | `3817ef1` | 去冗余徽章/雷达动画、提交 spinner、减弱动效；6 视口巡检通过 |
| 2 | 运营概览 `Dashboard.vue` | 已完成 | `3817ef1` | 4 KPI 卡、Bento 栅格、趋势竞态守卫与错误提示、中心总计、峰值高亮；巡检通过 |
| 3 | 经营分析 `BusinessView.vue` | 已完成 | `3817ef1` | 退款率 `invertDelta` 极性反转、热力图图例与浮窗、修正硬编码天数；巡检通过 |
| 4 | 年度对比 `AnnualView.vue` | 已完成 | `3817ef1` | 刷新旋转、系列聚焦、`y=0` 基准与正绿负红、当年行高亮；巡检通过 |
| 5 | 商品分析 `ProductView.vue` | 已完成 | `3817ef1` | 顶部 4 汇总 KPI、统一骨架屏、5 图空态守卫、`查看更多` 归位；巡检通过 |
| 6 | 自研杂志 `OwnMagazinesView.vue` | 已完成 | `3817ef1` | 动态 `group_count`、`SERIES_PALETTE`、中心总计、占比微条与整行抽屉；巡检通过 |
| 7 | 用户分析 `UserView.vue` | 已完成 | `3817ef1` | 删 `.span2`、独立骨架屏、RFM 错误重试可见、分层点与行动胶囊；巡检通过 |
| 8 | 区域分析 `RegionView.vue` | 已完成 | `3817ef1` | 4 KPI、地图 `selectedMode: 'single'` 与排行联动、`/china.json` 失败重试、下钻错误提示与面包屑过渡；巡检通过 |
| 9 | 渠道与质量 `ChannelView.vue` | 已完成 | `3817ef1` | 删 `.span2`、6 KPI 与退款警戒、修正 `fmtMoney` 误用、渠道色点与阈值告警；巡检通过 |
| 10 | 订阅续订 `SubscriptionView.vue` | 已完成 | `3817ef1` | import 置顶、清 8 处内联与重复 `.fu-*`、未成熟批次浅色与琥珀提示、跟进筛选胶囊与可见错误；巡检通过 |
| 11 | 支付转化 `PayView.vue` | 已完成 | `3817ef1` | import 置顶、**修复 Y 轴写死 `min: 80` 裁切**、95% 达标虚线、转化率进度条、状态筛选与骨架屏；巡检通过 |
| 12 | 学校分析 `SchoolView.vue` | 已完成 | `3817ef1` | `detailReqSeq` 防竞态、5+7 联动与选中蓝条、TOP20 空态行、`panel-reveal` + `scrollIntoView`；巡检通过 |
| 13 | 沉默商户预警 `SilentMerchantsView.vue` | 已完成 | `3817ef1` | 删 `levelText`、修 `onPageSize` 漏调 `syncQuery()`、4 张可点分诊卡、高风险红边、导出范围提示；巡检通过 |
| 14 | 目标与预警 `TargetsAlertsView.vue` | 已完成 | `3817ef1` | 修 `target.gmv?.updated_by` 可选链、0→当前% 填充动画、调整目标弹窗 + `type="month"` 正数校验、严重度筛选、预测 `markArea`；巡检通过 |
| 15 | 调度与审计 `OpsPlatformView.vue` | 已完成 | `3817ef1` | 移除全页 loading 与 4 处静默吞错、4 项健康总览、独立骨架屏与重试、Method/状态码胶囊与筛选；巡检通过 |
| 16 | 监控大屏 `ScreenView.vue` | 已完成 | `3817ef1` | 曜石极光 + 点阵 + 角标卡、5 张渐变滚动 KPI、60s 倒计时线、全屏/刷新/Esc、轮询告警胶囊、暗色骨架屏与高对比电光青图表；巡检通过 |
| 17 | 税局报送 `TaxReport.vue` | 已完成 | `3817ef1` | 3 步流水线状态卡、合并前二次确认、按钮 spinner 与完成 Toast；巡检通过 |
| 18 | 商户明细对账 `MerchantDetail.vue` | 已完成 | `3817ef1` | 暗色等宽核对公式徽章、双区表单、单渠道智能禁用双渠道合并及原因、刷新禁用与旋转、主按钮 spinner；巡检通过 |
| 19 | 财务账单导出 `FinanceExport.vue` | 已完成 | `3817ef1` | 固定商户卡片芯片（农行蓝点/连连青点）联动导出范围、按钮 spinner 与完成 Toast；巡检通过 |

## 四、偏差与待用户处理项

1. **ECharts 版本**：方案文字写 ECharts 5，仓库实际为 `^6.1.0`。遵守“零重型依赖 / 不改依赖”红线，沿用 ECharts 6，未升级或降级。
2. **OpsPlatform「缓存命中率」指标**：后端未提供缓存命中率统计接口。为避免编造指标，第 3 张健康卡采用真实可查的「经营报表归档数」，其余 3 张为 DQ 通过率 / Worker 心跳 / 24h 异常审计。如需真实缓存命中率，需后端新增指标接口。
3. **后端 pytest**：本机环境缺 `pandas` 导致 collection error，按用户确认的策略由 CI `backend-pytest` 作业验证并跟踪；本次未修改后端代码与测试。
4. **生产证书提醒**：`.deploy.json` 备注中标注 `/opt/alicert/51weixiao.com.pem` 已于 2025-08-08 过期，属既有生产环境事项，需运维续期。
5. **公网登录接口**：部署验证中 `POST /api/auth/login` 使用配置里的 `admin/admin123` 返回 `401 账号或密码错误`（无 5xx），属既有凭据配置，本次未修改后端或账号。

## 五、生产部署记录

- **执行时间**：2026-12-26 19:57–19:59（北京时间）
- **链路**：本机跳板 → 打包机 `10.1.7.65`（136 个源码文件同步 + `docker build`）→ 线上 `120.27.157.65`（镜像传输 + 源码同步 + `qrzd-ops` / `qrzd-worker` 切换）
- **镜像 ID**：`sha256:e43a51733642eb7361d84572d51f44b12981469e602fed30e127ca531c6ea355`（线上运行镜像与打包机镜像一致）
- **健康检查**：`qrzd-ops` running (healthy)、`qrzd-worker` running (healthy)、`/api/health` `{"ok":true}`
- **公网验证**：`https://data.51weixiao.com/` `/` → 200，`/api/health` → 200，`/assets/index-CFvf2asV.js` → 200，`/assets/index-BWOETcy6.css` → 200
- **状态回填**：本文件通过 `git add -f` 纳入跟踪（仓库 `.gitignore` 默认忽略 `issue/`），回填后追加一次提交推送。
