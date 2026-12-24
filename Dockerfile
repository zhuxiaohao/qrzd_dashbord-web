# =============================================================================
# QRZD 运营数据中心（dashbord-web）—— 一体化镜像
#   阶段 1（frontend-build）：Node 22 构建 Vue3 前端 frontend/dist
#   阶段 2（runtime）     ：Python 3.12 运行时（FastAPI + uvicorn + APScheduler
#                           + pandas/openpyxl），同时托管后端 API 与前端静态资源
#
# 启动方式（同一镜像两个服务，见 docker-compose.yml）：
#   qrzd-ops   : python server.py --host 0.0.0.0 --port 8000
#                （QRZD_RUN_SCHEDULER=0，只跑 Web；必须走 __main__ 入口）
#   qrzd-worker: python scheduler.py
#                （独立 APScheduler 调度进程：02:00 刷新 / 30 分钟补刷 / 周报月报）
#   worker 无 HTTP 端口，通过 /tmp/qrzd-worker.heartbeat 心跳文件做健康检查。
#
# 国内构建加速（可在 docker-compose.yml 的 build.args 或 .env 覆盖）：
#   NPM_REGISTRY / PIP_INDEX_URL / APT_MIRROR
# =============================================================================

# ---------- 阶段 1：构建前端 ----------
FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend

ARG NPM_REGISTRY=https://registry.npmmirror.com

COPY frontend/package.json frontend/package-lock.json ./
# 使用 npm ci 保证可复现构建（BE-18：移除静默回退 npm install）
RUN npm ci --no-audit --no-fund --registry="${NPM_REGISTRY}"

COPY frontend/ ./
RUN npm run build

# ---------- 阶段 2：Python 运行时 ----------
FROM python:3.12-slim-bookworm AS runtime

ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple
ARG APT_MIRROR=mirrors.aliyun.com

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    LANG=C.UTF-8 \
    TZ=Asia/Shanghai

# 时区必须为东八区：APScheduler 的 02:00 刷新、周一 08:00 周报、每月 1 日 08:00 月报
RUN sed -i "s|deb.debian.org|${APT_MIRROR}|g; s|security.debian.org|${APT_MIRROR}|g" \
      /etc/apt/sources.list.d/debian.sources 2>/dev/null || true \
 && DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates tzdata \
 && ln -snf "/usr/share/zoneinfo/${TZ}" /etc/localtime \
 && echo "${TZ}" > /etc/timezone \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 仅先拷贝依赖清单，利用 Docker 层缓存（改业务代码不必重装 pandas/numpy）
COPY backend/requirements.txt /app/backend/requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
 && python -m pip install --no-cache-dir -i "${PIP_INDEX_URL}" -r /app/backend/requirements.txt

# 后端业务代码（template/sql 等随镜像打包；输出目录由体积挂载持久化）
COPY backend /app/backend

# 前端构建产物（server.py 从 /app/frontend/dist 托管静态页面）
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist

# 数据输出目录与固定 UID/GID 非 root 运行用户（V2-BE-02）
ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd -g "${APP_GID}" appgroup \
 && useradd -u "${APP_UID}" -g appgroup -d /app -s /sbin/nologin appuser \
 && mkdir -p "/app/backend/报税报表" /app/backend/output /app/backend/reports \
 && chown -R appuser:appgroup /app

USER appuser
WORKDIR /app/backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8000"]
