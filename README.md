# opscenter

运维中心提供运行概览、服务监控、检查记录和账号管理，支持浅色与深色主题。资产、告警处理和模型调用仍处于规划阶段。

## 服务检查

- **运行概览**检查首页、FastAPI 存活接口和 PostgreSQL 就绪接口。点击服务卡片可查看检查路径、HTTP 状态码和异常排查提示。无法联系后端时，数据库状态显示为未知。
- **服务监控**展示各项检查的耗时，包含浏览器与服务之间的网络往返。趋势图按采样顺序展示最近 24 次结果，可用指针或左右方向键查看读数。
- **检查记录**可按服务和状态筛选，并导出符合条件的 CSV。每个浏览器按账号分别保留最近 720 轮检查，不写入 PostgreSQL。登录功能上线前的匿名记录不会导入个人账号。浏览器本地存储可由该设备的使用者查看。

进入页面时检查一次。默认每 30 秒检查一次，也可选择 10 秒、60 秒或关闭自动检查。切到后台或关闭页面会停止定时采样。需要持续监控时，请使用独立的服务端采集器。

## 本地启动

在包含 `compose.yaml` 的仓库根目录执行。需要已启动的 Docker 引擎、Compose v2 和 OpenSSL，首次构建需联网下载镜像和依赖。

```sh
sh scripts/init-env.sh
docker compose up -d --build --wait
docker compose ps
```

打开 [运维中心](http://127.0.0.1:8080/) 或 [接口文档](http://127.0.0.1:8080/api/docs)。默认只向本机开放 Web 端口，后端和数据库运行在 Compose 内部网络。需要换端口时修改 `.env` 中的 `WEB_PORT`，再运行 `docker compose up -d`。

### 首次设置

系统没有默认账号。仅第一次使用时，在部署主机的项目根目录执行以下命令。

```sh
docker compose exec api python -m app.bootstrap
```

在网页填入初始化码、自选用户名和密码。初始化码 10 分钟有效，再次生成会替换旧码。创建首位管理员后系统即关闭初始化入口。请单独保管密码，当前版本没有邮件找回功能。

- 用户名由 3 至 32 位字母、数字、下划线、短横线和点组成，以字母、数字或下划线开头，统一按小写保存。密码为 12 至 128 个字符。
- 右上角头像菜单提供「账号与权限」和「退出登录」。管理员可以添加成员、调整其他成员的角色和启用状态、查看最近 50 条账号操作记录。查看者可以使用监控页面和修改个人密码。
- 密码使用 Argon2id 哈希。会话保存在 PostgreSQL，浏览器使用 HttpOnly Cookie，12 小时过期。停用账号、修改权限或修改密码会撤销该账号的已有会话。
- 登录、修改密码和初始化请求由 Nginx 限频。账号相关的写请求需要附带 `X-OpsCenter: 1` 请求头。服务健康检查、就绪检查和接口文档保留免登录访问。当前部署仅限本机，若以后启用 HTTPS，需设置 `COOKIE_SECURE=1`。
- API 启动时使用 Alembic 应用[数据库迁移](backend/migrations/README.md)。迁移到其他主机时，保留原有数据库即可保留账号及操作记录。新增服务配置和数据库备份请勿提交到仓库。

### 配置和停止服务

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
| `backend/app/db/` | PostgreSQL 连接与事务管理 |
| `backend/app/core/`、`models/`、`schemas/` | 会话安全、模型预留目录与请求校验 |
| `backend/app/services/`、`tasks/`、`ai/` | 预留业务逻辑、异步任务和模型适配器 |
| `backend/migrations/`、`backend/tests/` | Alembic 迁移与接口测试 |
| `frontend/src/` | Vue 页面、组件和 API 客户端 |
| `deploy/nginx/` | 静态页面服务及 API 反向代理 |
| `scripts/` | 本地配置初始化 |
| `docs/` | [运维中心规划](./docs/运维中心规划.md) 与 [AI 接口设计](./docs/ai-ops.openapi.json) |

## 可用接口

| 请求 | 行为 |
| --- | --- |
| `GET /api/v1/health` | 检查 API 进程，正常返回 200 |
| `GET /api/v1/ready` | 在 PostgreSQL 执行 `SELECT 1`，数据库未配置或不可用时返回 503 |
| `GET /api/v1/auth/session` | 返回当前登录状态及是否需要首次初始化 |
| `POST /api/v1/auth/setup`、`login`、`logout`、`password` | 初始化、登录、退出、修改密码 |
| `GET /api/v1/accounts`、`POST /api/v1/accounts` | 管理员查看或添加成员 |
| `PATCH /api/v1/accounts/{id}` | 管理员调整其他成员的角色和启用状态 |
| `GET /api/v1/account-events` | 管理员查看账号操作记录 |
| `POST /api/v1/ai/analyze` | 预留接口，固定返回 503 和 `AI_DISABLED`，不会发送数据或执行操作 |

## 分别开发前后端

后端使用 Python 3.13。在仓库根目录执行以下命令。测试使用模拟数据库连接，无需启动 PostgreSQL。

```sh
cd backend
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
# 以下两步需要先配置开发用 PostgreSQL 的 PG* 环境变量
.venv/bin/alembic upgrade head
.venv/bin/python -m uvicorn app.main:app --reload
```

单独启动后端时，按需在进程环境中设置 `PGHOST`、`PGPORT`、`PGUSER`、`PGDATABASE` 和 `PGPASSWORD`。首次初始化使用 `.venv/bin/python -m app.bootstrap`。没有数据库时无法登录。

前端使用 Node.js 24 和 npm。另开终端，在仓库根目录执行以下命令。Vite 将 `/api` 请求转发到本机 8000 端口。

```sh
cd frontend
npm ci
npm run build
npm run dev
```
