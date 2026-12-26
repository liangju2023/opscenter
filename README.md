# opscenter

运维中心的首个可运行框架。首页展示 Vue 页面、FastAPI 接口和 PostgreSQL 的连接状态，可手动重新检查。资产、告警处理、账号权限和模型调用仍处于规划阶段。

## 本地启动

在包含 `compose.yaml` 的仓库根目录执行。需要已启动的 Docker 引擎、Compose v2 和 OpenSSL，首次构建需联网下载镜像和依赖。

```sh
sh scripts/init-env.sh
docker compose up -d --build --wait
docker compose ps
```

打开 [服务状态](http://127.0.0.1:8080/) 或 [接口文档](http://127.0.0.1:8080/api/docs)。默认只向本机开放 Web 端口，后端和数据库运行在 Compose 内部网络。需要换端口时修改 `.env` 中的 `WEB_PORT`，再运行 `docker compose up -d`。

初始化脚本仅在缺少 `.env` 时生成随机数据库密码。已存在的文件会保留。PostgreSQL 首次初始化后，单独修改 `.env` 不会更新数据库中的密码。

```sh
docker compose logs --tail=80 api db
docker compose down
```

停止服务后，数据库仍保存在命名卷 `pgdata` 中。换机时单独迁移数据库和密钥。Git 仓库只包含源码、配置模板和文档。

## 目录

| 路径 | 用途 |
| --- | --- |
| `backend/app/main.py` | FastAPI 应用入口 |
| `backend/app/api/v1/` | 服务检查与 AI 接口路由 |
| `backend/app/db/` | PostgreSQL 连接检查 |
| `backend/app/core/`、`models/`、`schemas/` | 预留配置、数据模型与请求响应定义 |
| `backend/app/services/`、`tasks/`、`ai/` | 预留业务逻辑、异步任务和模型适配器 |
| `backend/migrations/`、`backend/tests/` | 数据库迁移说明和接口测试 |
| `frontend/src/` | Vue 页面、组件和 API 客户端 |
| `deploy/nginx/` | 静态页面服务及 API 反向代理 |
| `scripts/` | 本地配置初始化 |
| `docs/` | [运维中心规划](./docs/运维中心规划.md) 与 [AI 接口设计](./docs/ai-ops.openapi.json) |

## 可用接口

| 请求 | 行为 |
| --- | --- |
| `GET /api/v1/health` | 检查 API 进程，正常返回 200 |
| `GET /api/v1/ready` | 在 PostgreSQL 执行 `SELECT 1`，数据库未配置或不可用时返回 503 |
| `POST /api/v1/ai/analyze` | 预留接口，固定返回 503 和 `AI_DISABLED`，不会发送数据或执行操作 |

## 分别开发前后端

后端使用 Python 3.13。在仓库根目录执行以下命令。测试使用模拟数据库连接，无需启动 PostgreSQL。

```sh
cd backend
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m uvicorn app.main:app --reload
```

单独启动后端时，按需在进程环境中设置 `PGHOST`、`PGPORT`、`PGUSER`、`PGDATABASE` 和 `PGPASSWORD`。未配置数据库时，首页会显示数据库未就绪。

前端使用 Node.js 24 和 npm。另开终端，在仓库根目录执行以下命令。Vite 将 `/api` 请求转发到本机 8000 端口。

```sh
cd frontend
npm ci
npm run build
npm run dev
```
