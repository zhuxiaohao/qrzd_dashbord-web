# AGENTS.md — QRZD 运营数据中心（`qrzd_dashbord-web`）全栈研发与 AI Agent 执行规范

> **定位**：本规范为 `zhuxiaohao/qrzd_dashbord-web` 仓库的唯一权威工程宪章，适用于所有参与本项目的 AI Coding Agent（Claude Code / Cursor / Codex / Gemini CLI 等）及人类开发者。**任何改动必须先通读对应章节红线，再动代码；未通过文末验收门禁的改动严禁交付。**

---

## 1. 最高行为准则（Anti-Hallucination & Scope Discipline）

1. **先读源码再动手，严禁凭记忆猜路径或字段**：修改前必须实际读取目标文件、关联接口、CSS 变量表或 SQL 建表脚本，严禁虚构不存在的 API 路径、表字段、Store 属性或 CSS Token。
2. **最小变更原则（Surgical Edits）**：只改与当前需求直接相关的文件与代码块。严禁顺手重构无关模块、重命名既有接口/文件、格式化未改动代码，或擅自引入新框架（如 Tailwind CSS、Element Plus、Pinia、vue-router、SQLAlchemy、Redis 等）。
3. **禁止静默降级或绕过测试**：遇报错时必须定位根因并修复，严禁通过删除/跳过既有单元测试、放宽参数校验、硬编码默认值或吞掉异常（裸 `except: pass`）来“让测试通过”。
4. **改一处必须查全链路联动**：新增或修改任何字段、菜单、接口、权限、导出主题、统计口径时，必须同步检查「SQL 脚本 → 后端 Service → `server.py` 路由与参数校验 → `auth_service.py` 权限矩阵 → 前端 `api/index.js` / `store.js` / `App.vue` → 测试用例与巡检脚本」。
5. **敏感信息零入库**：严禁在代码、测试、SQL、Docker 配置或文档中硬编码真实数据库域名、密码、Token 密钥、真实商户/学生/家长敏感数据或内网地址；全部通过 `.env` 注入。

---

## 2. 项目架构与技术栈边界

### 2.1 技术栈与运行环境（锁定版本）

| 层级 | 技术选型与锁定版本 | 不可违背的边界约束 |
| :--- | :--- | :--- |
| 前端框架 | Vue `3.5.13` + Vite `6.0.5` | 无 `vue-router`（使用 `store.js` + `useRouteState.js`）、无 Pinia、无第三方 UI 组件库 |
| 前端图表 | ECharts `6.1.0` | **必须**经 `frontend/src/utils/echartsCore.js` 按需引入并通过 `<EChart>` 渲染，严禁全量 `import * as echarts from 'echarts'` |
| 前端样式 | 纯 CSS Variables（`style.css` + `analytics.css`） | 严禁引入 Tailwind/Sass/Less，严禁使用未定义的 `var(--xxx)` |
| 后端框架 | FastAPI `0.168.3` + Uvicorn `0.58.0` | **单进程运行**（`python server.py`），不可开多 worker（进程内任务锁与日志队列依赖单进程） |
| 数据与导出 | PyMySQL `1.1.2` + pandas `2.2.3` + numpy `2.2.3` + openpyxl `3.1.5` | 直连原生 SQL，不引入 ORM；导出统一防公式注入 |
| 定时调度 | APScheduler `3.11.3` | 独立容器 `qrzd-worker`（`python scheduler.py`，`QRZD_RUN_SCHEDULER=1`）；Web 容器 `qrzd-ops` 必须 `QRZD_RUN_SCHEDULER=0` |
| 数据库 | **MySQL 5.6.16（阿里云 RDS，开启 GTID）** | **最高危红线**：严禁任何 MySQL 5.7+/8.0 专属语法与 GTID 禁令语句 |
| 容器与时区 | Python `3.12` + Node `22`，非 root 用户 `appuser(1000:1000)` | 必须固定 `TZ=Asia/Shanghai`，调度与日期切分全部基于东八区 |

### 2.2 核心目录与职责边界

| 路径 | 职责说明 | 改动注意事项 |
| :--- | :--- | :--- |
| `backend/server.py` | HTTP 路由、中间件链、Pydantic 参数校验、任务锁、文件下载、SPA 静态托管 | 保持中间件注册顺序；业务逻辑下沉到 `*_service.py` |
| `backend/auth_service.py` | 登录、PBKDF2 密码校验、HMAC Token 签发/续签/JTI 吊销、菜单级 RBAC (`api_allowed`) | 默认拒绝（Default-Deny）；新增 API 必配权限 |
| `backend/stats_service.py` | 运营分析查询（宽表 + 今日实时混合）、Single-Flight LRU 缓存、Worker 缓存失效探针 | 严禁破坏 `STATUS_SQL` 口径与缓存深拷贝/引用计数释放 |
| `backend/core_service.py` | DB 连接工厂、报税/对账核心逻辑、双渠道合并、单元格公式消毒 (`sanitize_spreadsheet_cell`) | 保持金额与笔数严格守恒 |
| `backend/export_service.py` | 经营/商品/用户/区域/渠道明细 Excel 内存导出（信号量并发限流） | 导出并发上限受 `_EXPORT_SEMAPHORE` 保护 |
| `backend/followup_service.py` | 运营异常跟进记录与流转留痕（含 `FOR UPDATE` 与 1213 死锁重试） | 并发写必须保留行锁与重试机制 |
| `backend/dq.py` | 数据质量巡检（单次建连 + `Decimal` 精度比对 + 分布式锁） | 严禁改回 `float` 比较金额 |
| `backend/scheduler.py` | 独立 Worker 调度、心跳文件 `/tmp/qrzd-worker.heartbeat`、MySQL `GET_LOCK` 防重入 | 抢锁失败不得伪更新状态或清缓存 |
| `backend/sql/01~30_*.sql` | 建表 DDL、历史回填、日/当日增量刷新脚本与 `backend/sql/README.md` | 新脚本从 `31_` 顺延编号并同步登记 `README.md` |
| `backend/tests/test_*.py` | `unittest` 单元与属性回归测试（当前 25 个测试文件） | 每次改动必跑全量，修 Bug 必补回归用例 |
| `frontend/src/api/index.js` | 统一 fetch 封装、Bearer Token 注入、`authEpoch` 并发续签、错误文案映射 | 禁止组件内直接裸调 `fetch` |
| `frontend/src/store.js` | 全局登录态、周期/商户状态、任务轮询、Toast 队列、权限判断 (`hasPage`) | 登出必须递增 `sessionEpoch` 并清 `analyticsCache` |
| `frontend/src/composables/useAnalytics.js` | 分析页通用组合式（60s LRU 缓存、URL query 同步、侧栏 hover 预热、导出） | 新增分析页必须复用，严禁复制样板代码 |
| `frontend/src/components/EChart.vue` | 统一图表容器（ResizeObserver、窄屏/横屏适配、骨架屏/空态、卸载 `dispose`） | 所有图表必须走此组件，禁止手写 `echarts.init` |
| `frontend/scripts/check_bundle.mjs` | 构建产物门禁（入口 JS gzip 上限 **120 kB**） | 每次改前端必跑 |
| `frontend/scripts/check_responsive.mjs` | Playwright 6 视口全路由响应式巡检脚本 | 涉及布局/样式/新增页面必跑 |

---

## 3. 数据库与 SQL 铁律（MySQL 5.6.16 + RDS GTID）

本项目的生产库为 **MySQL 5.6.16（开启 GTID）**，这是全仓库最容易踩坑、且本地新版本 MySQL 无法提前暴露的红线区域。

### 3.1 绝对禁止的 SQL 语法

| 禁止项 | 失败原因（MySQL 5.6.16 / RDS GTID） | 强制替代方案 |
| :--- | :--- | :--- |
| `JSON` 列类型 | MySQL 5.7.8 才支持，5.6 建表直接报语法错误 | 使用 `TEXT` 存储 JSON 字符串，应用层 `json.loads` / `json.dumps` 序列化（参考 `30_auth_users.sql`） |
| `WITH cte AS (...)` | MySQL 8.0 才支持 | 改用派生表子查询 `FROM (...) AS t` 或多步写入统计表 |
| `ROW_NUMBER() / RANK() / SUM() OVER (...)` | MySQL 8.0 才支持 | 改用分组聚合、派生表或 Python 侧排序计算 |
| `CREATE TABLE ... AS SELECT` | RDS 开启 GTID 模式下严格禁止 | 拆分：先 `CREATE TABLE IF NOT EXISTS`，再 `INSERT INTO ... SELECT` |
| `CREATE TEMPORARY TABLE` | GTID 事务内不允许创建/删除临时表 | 使用派生表 JOIN 或持久化中间宽表（执行大批量回填时加 `--autocommit`） |
| `utf8mb4` 下 `VARCHAR(>191)` 建索引 | MySQL 5.6 InnoDB 单索引键上限 **767 字节**（`191 * 4 = 764B`） | 索引列严格控制为 `VARCHAR(<=191)`，或建前缀索引如 `LEFT(name, 180)`（参考 `19_own_magazine_daily.sql`） |
| 多列 `TIMESTAMP` 同时使用 `CURRENT_TIMESTAMP` | 5.6 早期版本对 `TIMESTAMP` 默认值有限制 | 统一使用 `DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP` 与 `ON UPDATE CURRENT_TIMESTAMP` |

### 3.2 统计口径与数值计算铁律

1. **有效订单统一口径**：所有交易类统计必须严格遵循 `status = 0 AND trade_status IN (2,3,4,5,9,14)`（即 `stats_service.STATUS_SQL`），严禁在某个接口中私自增删状态码导致“大盘与子页数据打架”。
2. **金额精度使用 `Decimal`**：对账、退款、DQ 核验等涉及金额加减/比对的逻辑，必须使用 `decimal.Decimal`（严禁 `float` 直接相减判等）。
3. **零订单防虚假比率**：当 `orders == 0` 且 `refund_orders > 0`（跨日退款场景）时，退款率与客单价必须安全兜底为 `0` 或 `None`，**严禁**产出 `300%` 退款率或除零异常（见 `PT-R19`）。
4. **刷新脚本跨零点防漂移**：当日/昨日增量刷新 SQL（如 `05_refresh_today.sql`、`12_refresh_new_today.sql`）必须在脚本开头固化会话日期变量（如 `SET @d = CURDATE();`），避免执行跨零点时前后语句日期不一致。
5. **全参数化查询**：所有用户输入、筛选词、ID、日期必须通过 PyMySQL `%s` 参数绑定传入；**绝对禁止** f-string 或 `%` 拼接用户参数到 SQL 中。若动态排序字段确需拼入 SQL，必须经过严格的白名单字典映射（`ORDER_BY_MAP.get(sort_by)`）。

---

## 4. 后端研发与安全红线

### 4.1 中间件顺序与请求生命周期（不可打乱）

`backend/server.py` 中间件执行顺序决定 CORS、鉴权与审计是否生效，**严禁随意调整注册位置**：
1. `GZipMiddleware`（压缩 `>= 1000` 字节响应）
2. `no_cache_html`（安全响应头 `X-Content-Type-Options`、`X-Frame-Options: DENY`、HTML 禁缓存与 CSP、API `Cache-Control: no-store`）
3. `auth_guard`（Bearer Token 验签、`api_allowed` 权限拦截、滑动续签 `X-New-Token`）
4. `audit_guard`（敏感写操作与下载审计留痕）
5. **`CORSMiddleware` 必须最后注册（成为最外层）**，确保 401/403/500 响应也携带 CORS 头，且 `expose_headers` 必须保留 `["X-New-Token", "Content-Disposition"]`。

### 4.2 鉴权、RBAC 与账号安全铁律

1. **Default-Deny 菜单级权限**：`_PUBLIC_API` 仅允许 `{"/api/health", "/api/auth/login", "/api/auth/refresh"}`。任何新增 `/api/*` 路由都**必须**在 `auth_service.api_allowed(user, method, path)` 中显式声明归属的菜单权限键或超管限制，未登记的接口默认返回 `403`。
2. **DB 瞬断返回 503，绝不返回 401**：`auth_guard` 与 `/api/auth/refresh` 遇到数据库不可用时，必须捕获 `auth_service.AuthUnavailableError` 返回 **503**，绝不能当作未登录返回 401 误踢在线用户（见 `PT-R10`）。
3. **非阻塞事件循环**：`auth_guard` 的验签、`audit_guard` 的写库等同步 DB 操作必须通过 `run_in_threadpool` 执行。
4. **防 PBKDF2 DoS**：登录与改密接口必须**先校验**密码长度 `8 <= len(pw) <= 64`，超长密码直接拒绝，绝不允许进入 PBKDF2 哈希计算（见 `PT-R09`）。
5. **内置超管保护与并发锁行**：
   - 内置 `admin` 账号即使在存在其他超管时也**不可降级、改名或删除**（见 `PT-R06`）。
   - `update_user`、`reset_password`、`delete_user` 事务首读必须带 `FOR UPDATE` 锁定目标行，防止并发覆盖提权（见 `PT-R07`）。
   - 用户自改登录名必须按「查库解包 → 签发新 Token → 吊销旧 Token JTI」顺序执行，避免把自己踢下线（见 `PT-R01`）。
   - `_REVOKED_JTIS` 内存缓存必须严格有界 LRU 淘汰，防止内存泄漏（见 `PT-R08`）。
6. **生产密钥强校验**：`QRZD_ENV=prod` 时 `QRZD_TOKEN_SECRET` 必须为长度 `>= 32` 的非默认随机串，否则拒绝启动。

### 4.3 参数校验、文件安全与导出防注入

1. **日期范围强校验**：
   - 分析与导出接口统一使用 `_validated_range(start, end)`，任务接口使用 `_validate_task_dates(start_date, end_date)`。
   - 半开区间（只传 `start` 或只传 `end`）、倒序（`start > end`）、非法日历日期（如 `2026-02-30`）、空字符串月份（`month=""`）一律抛出 `ValueError` 并映射为 **400**，绝不静默截断或放行全量（见 `PT-R03`）。
2. **枚举与边界强校验**：
   - 未知 `channel`、`level`、`kind`、`topic` 等枚举值一律拒绝（400/422），绝不静默退化为查询全量（见 `PT-R04`）。
   - 搜索词 `q` 在 FastAPI `Query` 层硬限制 `max_length=100`（见 `PT-R05`）。
   - 目标数值（`TargetRequest`）必须拒绝 `NaN`、`Inf`、`bool`（Python 中 `isinstance(True, int)` 为 True！）、负数及溢出值，且接口层与 Service 层双重校验。
3. **电子表格公式注入防护**：所有写入 Excel（`openpyxl`）或 CSV 的单元格（含表头）必须经过 `core_service.sanitize_spreadsheet_cell()`：先剥离前导零宽字符、BOM 与控制字符，再对 `= + - @ \t \r` 开头文本加前导单引号，同时保留纯数值类型负数原样输出（见 `PT-R12`）。
4. **文件路径与下载安全**：
   - 任何文件列表/下载接口必须先经 `_ensure_report_category_allowed()`（Fail-Closed，未知 `category` 一律 403，见 `PT-R11`），再经 `_safe_resolve_file()` 阻断 `..` 路径穿越与符号链接越界。
   - 下载响应头统一使用 `_content_disposition(filename)` 生成 RFC 6266 兼容的 `filename*` 头。
5. **异常脱敏**：`global_exception_handler` 与后台任务 `_log_task_exception` 对外仅返回脱敏中文提示，严禁把 Python 堆栈、SQL 语句、数据库连接串或绝对路径返回给前端。

### 4.4 缓存、并发锁与调度铁律

1. **进程内缓存规范（`stats_service._cache`）**：
   - 必须走 Single-Flight + 有界 LRU（`CACHE_MAX_SIZE = 256`）+ `copy.deepcopy`（防调用方原地修改污染缓存）。
   - 异常降级返回的空结果/空映射必须设置动态 `ttl=0`，严禁把错误空态缓存 600 秒（见 `PT-R14`）。
   - `_inflight_locks` 必须保留引用计数并在 `finally` 中回收，防止字典无限增长。
   - Worker 刷新宽表后更新 `qrzd_stats_job_state.updated_at`，Web 进程通过 `_maybe_invalidate_for_worker()` 每 30s 探针自动失效缓存，新增定时刷新任务必须同步写 `qrzd_stats_job_state`。
2. **分布式锁与繁忙隔离**：
   - `scheduler.py`、`dq.py`、`report_service.py` 执行前必须获取 MySQL `GET_LOCK`；抢锁失败（`got_db_lock=False`）直接退出，**严禁**伪刷新 DB 状态或清空缓存（见 `PT-R18`）；HTTP 手动触发遇锁繁忙统一返回 **429**。
   - `export_service` 通过 `_EXPORT_SEMAPHORE` 限流，繁忙抛出专用 `ExportBusyError`（映射 429），不得与真实运行时异常混淆。
   - `_start_task()` 若后台线程启动失败，必须在异常分支释放任务锁，避免永久卡死。
   - `followup_service` 写操作保留 `FOR UPDATE` 与 MySQL `1213`（死锁）最多 3 次自动重试（见 `PT-R17`）。

---

## 5. 前端研发与视觉设计红线

### 5.1 设计 Token、样式与动效规范

1. **100% Token 化，零未定义 CSS 变量**：
   - 所有颜色、表面层级、阴影、圆角、控件高度、z-index 必须引用 `frontend/src/style.css` `:root` 中已定义的变量，严禁在 `.vue` 组件里散写魔法色值或随意发明未在 `:root` 注册的 `var(--xxx)`。
   - 核心已定 Token 速查：
     - 品牌色：`--primary: #2563EB`、`--primary-hover: #1D4ED8`、`--primary-soft: #EFF6FF`、`--primary-border: #BFDBFE`
     - 三层表面：`--page-bg: #F3F5F9`、`--card-bg: #FFFFFF`、`--surface-subtle: #F8FAFC`、`--border: #E2E8F0`
     - 文本阶梯：`--text-main: #0F172A`、`--text-sub: #334155`、`--text-muted: #475569`、`--text-faint: #5B6B82`
     - 语义状态：`--status-ok: #047857`、`--status-warn: #B45309`、`--status-orange: #C2410C`、`--status-err: #DC2626`
     - 同心圆角：`--radius-badge: 4px`、`--radius-inner: 5px`、`--radius-control: 8px`、`--radius-card: 12px`、`--radius-modal: 16px`、`--radius-pill: 9999px`
     - 控件高度：`--control-h-sm: 30px`、`--control-h-md: 36px`、`--control-h-lg: 42px`
     - z-index 阶梯：`--z-topbar: 20` < `--z-sidebar: 30` < `--z-sidebar-mask: 60` < `--z-sidebar-mobile: 70` < `--z-screen: 100` < `--z-tooltip: 110` < `--z-pop-mask: 119` < `--z-popover: 120` < `--z-drawer: 1000` < `--z-modal: 1100` < `--z-toast: 1300`
2. **动效规范（历史踩坑红线）**：
   - 过渡曲线统一使用 `--ease-out-expo: cubic-bezier(0.22, 1, 0.36, 1)`。
   - **严禁添加全局 `@media (prefers-reduced-motion: reduce)` 一刀切关闭项目动画**（此前曾导致所有过渡与数字动效失效，已被明确禁止）。
3. **数据排版规范**：所有 KPI 数值、表格数字、百分比、金额、时间戳必须加 `.num` 或 `.mono` 类（启用 `var(--font-mono)` 与 `font-variant-numeric: tabular-nums`），金额与计数列右对齐。

### 5.2 状态、鉴权与防竞态铁律

1. **所有 HTTP 请求统一走 `frontend/src/api/index.js`**：
   - 严禁在组件中裸写 `fetch()`，避免绕过 Bearer Token 注入、401 并发合并续签（`refreshPromise`）和统一错误文案映射。
   - **严禁破坏会话代际防串号机制**：`api/index.js` 的 `authEpoch`、`store.js` 的 `sessionEpoch`、`useAnalytics.js` 的 `cacheEpoch` 用于丢弃登出后才返回的在途响应。登出时必须同步执行 `clearAnalyticsCache()`，防止切换账号后看到上一个账号的缓存数据。
   - `bootstrap()` 启动检查时，**仅当 `e.status === 401`** 才清除本地 Token；遇到网络抖动、502 或 503 不得误踢用户。
2. **分析页统一复用 `useAnalytics.js`**：禁止在单个 View 中重复实现时间范围解析、URL query 同步、加载态/错误态与 60s 缓存逻辑。
3. **轮询节流**：任务轮询遵循运行态 `1000ms` / 空闲态 `5000ms` 且页面隐藏（`document.hidden`）时暂停，新增后台轮询功能必须同样监听 `visibilitychange` 与 `onUnmounted` 清理定时器。

### 5.3 ECharts 封装、响应式与打包预算铁律

1. **强制按需引入**：所有图表组件必须使用 `<EChart>`（内部引用 `src/utils/echartsCore.js`）。如需新增 ECharts 图表类型或组件（如 Scatter、Radar、DataZoom），必须在 `echartsCore.js` 中按需注册，**严禁**全量 `import * as echarts from 'echarts'`。
2. **生命周期与窄屏适配**：`<EChart>` 已统一处理 `ResizeObserver`、窄屏（`< 520px`）字体/图例/地图 `visualMap` 压缩、横屏限高、`tooltip.confine: true`、`replaceMerge` 与 `onUnmounted` 销毁；禁止在业务页绕过 `<EChart>` 手写 `echarts.init` 或 `window.addEventListener('resize')`。
3. **首屏包体积门禁（`<= 120 kB` gzip）**：
   - `App.vue` 中所有业务视图必须通过 `asyncView(() => import('./views/XxxView.vue'))` 懒加载。
   - `vite.config.js` 保持 `vendor-vue` 与 `vendor-echarts` 独立分包。
   - 任何前端改动后必须通过 `npm run check:bundle`，入口 JS gzip 一旦超过 `120 kB` 立即回查是否引入了重依赖或同步 import。
4. **新增页面四处同步清单**：每新增一个一级页面，必须同步更新：
   - `frontend/src/App.vue`：`ALL_NAV_GROUPS` 菜单配置 + `asyncView` 异步加载映射
   - `backend/auth_service.py`：菜单权限键白名单 + `api_allowed` 路由授权 + 角色预设（如适用）
   - `frontend/scripts/check_responsive.mjs`：`AUTH_ROUTES` 路由列表
   - `frontend/scripts/mock_fixtures.mjs`：对应新接口的 Mock 响应数据

---

## 6. 高频历史踩坑防复发清单（Regression Guardrails）

以下 15 条均来自本项目已发生过的真实 Bug，且已在 `backend/tests/` 中固化为自动化回归断言。**任何改动触及下表场景时，必须逐条核对：**

| 编号 | 历史踩坑场景 | 禁止做法（❌） | 正确做法（✅） | 守护测试 |
| :--- | :--- | :--- | :--- | :--- |
| G-01 | 用户修改自己的登录名 | 先吊销旧 Token 再签发新 Token | 先查库解包并签发新 Token，最后吊销旧 JTI | `test_bug_regression_properties.py` (`PT-R01`) |
| G-02 | 导出主题别名不一致 | 只认下划线或只认连字符 | 统一归一化，连字符与下划线别名严格等价 | `test_bug_regression_properties.py` (`PT-R02`) |
| G-03 | 日期参数边界漏洞 | 仅校验非空或截断前 7 位当月份 | 严格拒绝半开、倒序、非法日历、空串与垃圾后缀（400） | `PT-R03`, `test_deep_polish_cceb00d6.py` |
| G-04 | 未知枚举静默查全量 | `if channel in MAP:` 否则不加 WHERE | 未知 `channel`/`level`/`kind` 一律抛 `ValueError` (400) | `PT-R04`, `test_polish_5349359.py` |
| G-05 | 并发修改用户提权 | 先普通 SELECT 再 UPDATE 权限 | `update_user`/`reset_password`/`delete_user` 首读必须 `FOR UPDATE` | `PT-R07`, `test_polish_0f3b959.py` |
| G-06 | 超长密码打爆 CPU | 直接把任意长度密码丢进 PBKDF2 | 进入哈希前先校验 `8 <= len(pw) <= 64` | `PT-R09` |
| G-07 | DB 抖动误踢全部在线用户 | 验签遇 DB 异常返回 401 | 抛出 `AuthUnavailableError` 返回 503；前端仅 401 清 Token | `PT-R10`, `test_polish_0f3b959.py` |
| G-08 | 报表目录权限越界 | 未知 `category` 放行或默认回退 `tax` | Fail-Closed，未知或无权 `category` 一律 403 | `PT-R11` |
| G-09 | Excel 零宽字符绕过公式过滤 | 仅判断 `str.startswith(('=','+','-','@'))` | 剥离零宽/BOM/控制字符后再中和，且保留纯数值负数 | `PT-R12`, `test_polish_5349359.py` |
| G-10 | 异常空结果被长期缓存 10 分钟 | 所有查询固定写死 `ttl=600` | 使用动态 `ttl=lambda v: 0 if not v else 600` 防止缓存空映射 | `PT-R14` |
| G-11 | 双渠道合并金额/笔数漂移 | 合并后丢弃空税表侧或重复累加 | 列式 `merge_income_df` 保证随机输入下金额与笔数严格守恒 | `PT-R15`, `test_polish_0f3b959.py` |
| G-12 | Scheduler 抢锁失败伪更新状态 | `got_db_lock=False` 仍写状态表或清缓存 | 抢锁失败直接跳过，绝不更新 `qrzd_stats_job_state` 或清缓存 | `PT-R18` |
| G-13 | 0 订单跨日退款产生虚假 300% 退款率 | `refund_orders / max(orders, 1)` | `orders == 0` 时退款率与客单价严格置 0 / `None` | `PT-R19` |
| G-14 | `bool` 混入整数校验与 `NaN`/`Inf` 溢出 | 仅用 `isinstance(v, (int, float))` | 显式排除 `isinstance(v, bool)`、`math.isnan`/`isinf` 与超限值 | `test_deep_polish_cceb00d6.py` |
| G-15 | 后台任务或线程启动失败死锁 | 异常时未释放 `_task_lock` 或泄漏堆栈 | 线程启动失败立即释放锁；任务内部异常经脱敏后记录日志 | `test_polish_4afd473.py`, `test_polish_5349359.py` |

---

## 7. AI Agent 标准作业流程（SOP）与强制验收门禁

### 7.1 改动前自检（4 步）

1. **界定影响面**：列出本次需求涉及的精确文件清单（前端 / 后端 / SQL / 测试），明确不改哪些文件。
2. **对照红线**：核查是否触及 MySQL 5.6.16 语法、有效订单口径 `STATUS_SQL`、RBAC 权限表、CSS Token、包体积上限或第 6 节防复发清单。
3. **检查联动项**：若新增接口、菜单、表结构或环境变量，提前同步规划 `auth_service.py`、`App.vue`、`backend/sql/README.md`、`.env.example` 与 `mock_fixtures.mjs`。
4. **先写/同步测试**：修复 Bug 时优先编写能稳定复现该 Bug 的 `unittest` 用例，再改业务代码。

### 7.2 改动后强制验收门禁（Definition of Done）

每次代码修改完成后，Agent **必须实际运行**以下适用命令并确认全部通过，严禁仅靠肉眼审查宣称“已修复”：

1. **后端全量单元测试（改后端/SQL 必跑）**：
   ```bash
   cd backend && python -m unittest discover -s tests
   ```
   - 通过标准：全部用例 `OK`，0 失败、0 错误，且新增逻辑/修复缺陷均有对应断言覆盖。

2. **前端生产构建与包体积门禁（改前端必跑）**：
   ```bash
   cd frontend && npm run build && npm run check:bundle
   ```
   - 通过标准：Vite 构建零报错，`[check:bundle] 通过`（入口 JS gzip `<= 120 kB`）。

3. **CSS 变量零未定义检查（改样式/Vue 模板必跑）**：
   ```bash
   python3 -c '
   import glob, re
   css = open("frontend/src/style.css", encoding="utf-8").read()
   defined = set(re.findall(r"(--[a-zA-Z0-9-]+)\s*:", css))
   used = {}
   for p in glob.glob("frontend/src/**/*.*", recursive=True):
       if not p.endswith((".css", ".vue")): continue
       txt = open(p, encoding="utf-8").read()
       local_def = set(re.findall(r"(--[a-zA-Z0-9-]+)\s*:", txt))
       for v in re.findall(r"var\((--[a-zA-Z0-9-]+)", txt):
           if v not in defined and v not in local_def:
               used.setdefault(v, []).append(p)
   assert not used, f"Undefined CSS vars: {used}"
   print("CSS var check OK")
   '
   ```
   - 通过标准：输出 `CSS var check OK`（0 个未定义变量）。

4. **多视口响应式巡检（涉及布局、组件样式或新增页面必跑）**：
   ```bash
   cd frontend && npm run test:responsive
   ```
   - 通过标准：6 组视口（`360x812`、`390x844`、`667x375`、`768x1024`、`1280x720`、`2560x1440`）全路由零横向溢出、零控制台报错、零关键元素遮挡。

### 7.3 交付汇报最小规范

每次任务结束时，Agent 必须向用户简明汇报：
- **改动文件清单**（精确到文件路径与核心变更点）
- **实测验证结果**（附上上述门禁命令的真实执行结果，如测试通过条数、入口 JS gzip 实际大小）
- **上线前置动作**（明确是否需要执行新增 `backend/sql/3x_*.sql`、是否需要新增 `.env` 变量、是否需要重启 `qrzd-worker`；若无则明确说明“无需迁移或配置变更”）
