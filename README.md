# QRZD 运营数据中心（dashbord-web）

面向运营数据分析的 Web 看板，前端为 Vue 3 + Vite + ECharts，后端为 FastAPI + MySQL，支持 Docker Compose 一键部署（Web + Worker 双服务）。

> 本仓库仅包含源码与通用配置模板；数据库密码、密钥、真实业务数据与内网部署配置均不包含在内。

## 目录结构

```
backend/            FastAPI 后端、统计 SQL、单元测试
frontend/           Vue 3 前端（src/、public/）
backend/sql/        统计宽表建表与刷新 SQL
backend/tests/      unittest 用例
Dockerfile          镜像构建
docker-compose.yml  Web + Worker 编排
.env.example        环境变量模板
```

## 本地启动

1. 复制 `.env.example` 为 `.env`，填写数据库地址、账号与密码，并设置一个随机长串作为 `QRZD_TOKEN_SECRET`。
2. 后端：`pip install -r backend/requirements.txt`，然后 `cd backend && python server.py --host 127.0.0.1 --port 8000`。
3. 前端：`cd frontend && npm install && npm run dev`（`/api` 代理到 `127.0.0.1:8000`）。
4. 运行测试：`cd backend && python -m unittest discover -s tests`。

## Docker 部署

```bash
cp .env.example .env      # 填写真实数据库凭据与随机 QRZD_TOKEN_SECRET
docker compose up -d --build
```

默认只监听 `127.0.0.1:8000`，生产环境请用 Nginx 反代并配置 HTTPS。

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `QRZD_DB_HOST` / `QRZD_DB_PORT` | MySQL 地址与端口 |
| `QRZD_DB_USER` / `QRZD_DB_PASSWORD` / `QRZD_DB_NAME` | 数据库账号、密码、库名（密码不要提交到仓库） |
| `QRZD_TOKEN_SECRET` | 登录 token HMAC 签名密钥，生产必须替换为随机长串 |
| `QRZD_SHIRO_SALT` | 征订系统 Shiro MD5 密码盐，生产必须覆盖 |
| `QRZD_CORS_ORIGINS` | 允许跨域的来源，多个用逗号分隔 |
| `QRZD_LOCAL_AUTH` | 是否启用本地固定账号兜底（1 启用 / 0 关闭） |
| `QRZD_RUN_SCHEDULER` | 是否在本进程内启动定时任务 |
| `QRZD_BIND` / `QRZD_HOST_PORT` | 宿主机绑定地址与端口 |
| `QRZD_DOMAIN` | 站点域名（仅脚本与文档使用） |
