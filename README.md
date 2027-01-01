# opscenter

运维中心提供运行概览、资产中心、SSH 终端、主机监控、服务监控、告警中心、检查记录和账号管理，支持浅色与深色主题。AI 分析接口已预留，默认关闭。

## 资产中心

登录后打开[资产中心](http://127.0.0.1:8080/#assets)。管理员可新建分组、添加和编辑服务器、批量导入。所有登录成员均可搜索资产、查看详情和最近 20 次变更。搜索支持名称、IP 地址、所属服务、负责人和操作系统，可叠加分组、环境和状态筛选。

- 每台服务器有固定资产编号。修改名称、分组或 IP 不改变编号。同一环境下资产名称不区分大小写且不能重复。IP 支持 IPv4 和 IPv6。
- 新建时可选已有分组或直接输入新分组。未填分组归入“未分组”。编辑冲突时请重新打开详情，确认最新记录后再改。
- 资产状态由管理员手工登记。退役时将其改为“已下线”即可保留记录。录入资产不会触发连接。管理员可在详情中单独配置 SSH。
- 在“批量导入”中下载 UTF-8 CSV 模板，保留全部 9 列。每次最多 500 条且文件不超过 512 KB。资产名称、IP 地址和环境必填，状态默认“使用中”。备注等字段不要填写密码、密钥或令牌。
- 选择文件后服务端会先校验，再预览前 5 条。点击确认时重新校验，发现错误或重名则整批不写入。导入只新增资产，不覆盖已有记录。

示例 CSV 使用文档示例地址，供本地测试。

```csv
资产名称,IP 地址,环境,分组,所属服务,负责人,操作系统,状态,备注
order-web-01,192.0.2.10,生产,应用服务,订单中心,运维组,Ubuntu 24.04,使用中,
cache-01,2001:db8::7,测试,数据服务,缓存服务,研发组,Debian 12,维护中,
```

## SSH 连接与 Web 终端

仅管理员可用。每台资产独立生成一对 Ed25519 登录密钥，平台用 `SSH_MASTER_KEY` 加密私钥后存入 PostgreSQL。所有平台管理员都能以配置的远端用户操作该资产，请按实际需要为该用户授予权限。

1. 从可信服务器控制台读取 `/etc/ssh/ssh_host_ed25519_key.pub` 的完整公钥。当前只支持 Ed25519 主机公钥和公钥登录。
2. 在“资产中心”打开服务器详情，进入“SSH 连接管理”。填写登录用户、端口和主机公钥，点击“保存并生成登录密钥”。不要粘贴密码、私钥或指纹。
3. 复制平台显示的**登录公钥**，由服务器管理员将其作为单独一行加入远端登录用户的 `~/.ssh/authorized_keys`。保留原有授权项。
4. 点击“测试连接”。后台从 API 容器连接资产登记的 IP，核对服务器身份并验证登录，测试过程不执行命令。成功后点击“打开终端”。如提示身份不匹配，先从可信控制台复核服务器身份和地址。

关闭窗口会结束连接。终端每 5 秒复核会话和资产状态，连续 15 分钟无输入后自动断开。停用账号、角色变更、下线资产或修改 SSH 配置会使现有连接失效。更换 IP 后需重新核对主机公钥并保存。环境变更或重新上线后需重新测试。轮换或移除配置后，请在服务器上手动撤销旧登录公钥。资产变更记录保留操作人、配置变更、测试结果和终端开关事件，不记录终端内容。

### 首次启用与迁移

新安装时初始化脚本会生成主密钥。旧版项目首次启用 SSH 且原来没有主密钥时执行以下命令。

```sh
sh scripts/init-env.sh --add-ssh-key
docker compose up -d --build --wait
```

脚本不会覆盖已有的 `SSH_MASTER_KEY` 字段。手工复制模板时，需为该字段设置 32 字节随机数的 64 位十六进制编码，可使用 `openssl rand -hex 32` 生成。未设置时仍可使用普通资产功能。

**换机时单独保管并恢复原有 `SSH_MASTER_KEY`。** 先恢复原配置和数据库，再启动 API。丢失原主密钥会导致已有登录私钥无法解密，需轮换登录密钥并重新授权。勿将 .env、密钥或数据库备份提交到 Git。

当前默认仅本机访问。如增加 HTTPS 反向代理，设置 `COOKIE_SECURE=1`，保留原始 Host（含非默认端口）和 Origin，并为 `/api/` 开启 WebSocket 升级。

## 主机监控

登录后打开[主机监控](http://127.0.0.1:8080/#hosts)，也可以从资产详情进入指定主机。页面支持最近 5 分钟、15 分钟和 1 小时。移动指针或按左右方向键，同步查看四张图的历史读数。所有登录成员均可查看。

采集器直接在运行 Compose 的宿主机上执行。它使用独立的资产凭据，每 10 秒向本机回环地址上报一次，关闭浏览器仍会采集。无需 SSH、管理员密码或额外监听端口。超过 35 秒未收到数据时，页面会标为过期。主机休眠、网络计数器重置或网卡不可用可能导致数据间断。

- CPU 展示两次采样间的整体使用率。内存使用率按总量减可用量计算。
- 磁盘占用按卷总容量减可用空间计算，包含其他共享占用。macOS 优先读取数据卷 `/System/Volumes/Data`，其他系统读取根目录。
- 网络速率按指定网卡的接收和发送字节差值计算。指标写入 PostgreSQL，查询当前绑定最近一小时的样本。每次上报会清理该资产一小时以前的样本，停采时旧样本可能仍保留在数据库中。

### 接入本机

先启动 Compose，在资产中心登记宿主机，确认资产编号。下面以资产 1、网卡 en0 为例。macOS 可以用 `route -n get default` 查看默认网卡。所有命令在项目根目录运行。

```sh
python3.13 -m venv collector/.venv
collector/.venv/bin/python -m pip install -r collector/requirements.txt
sh scripts/monitor.sh bind 1
sh scripts/monitor.sh start 1 en0
sh scripts/monitor.sh status 1
```

`start` 使用 macOS 当前用户的登录会话。退出系统或重启后需再次执行 `start`。用 `sh scripts/monitor.sh stop 1` 停止任务。状态变化记录在 `logs/collector-1.log`，201 表示上报成功。Linux 或前台调试可使用 `sh scripts/monitor.sh run 1 eth0`，请替换为实际网卡名。仅采样一次时使用 `once` 代替 `run`。同一资产只运行一个采集任务。

### 凭据与迁移

本机的 `secrets/collector-1.token` 只用于写入该资产指标。数据库仅保存令牌摘要。请单独保管凭据，不要提交 Git。执行 `sh scripts/monitor.sh revoke 1` 撤销绑定。修改资产 IP、环境或将其下线也会撤销绑定，应停止原任务并核对主机后再执行 `bind` 和 `start`。`bind` 默认复用本地已有令牌。需要更换令牌时，请先撤销授权并将旧令牌文件移出该路径。

迁移平台时请先停采。若只是恢复同一台主机的服务，恢复原数据库和对应令牌后重建 Python 环境，再启动采集。若新宿主机是另一台设备，请将它登记为新资产并独立绑定，避免把新设备指标写进原主机的记录。当前脚本仅向同一台宿主机的 Compose 服务上报。

## 告警中心

登录后打开[告警中心](http://127.0.0.1:8080/#alerts)。已绑定采集器且状态为“使用中”的主机共用一套规则。登录成员均可查看，管理员可修改规则和处理告警。站内通知每 10 秒刷新，提示未恢复、待认领和已恢复待确认的数量。当前不发送邮件、短信或群消息。

| 条件 | 默认值 | 恢复条件 |
| --- | --- | --- |
| CPU、内存、磁盘 | 任一指标连续 3 次达到或超过 90% | 该指标下一次低于生效阈值 |
| 采集中断 | 60 秒未收到数据，首次上报前从绑定时间开始计时 | 再次收到有效数据 |

- 在“告警规则”中分别配置三个百分比阈值（1–100）、共用的连续次数（1–10）和独立的断采时间（35–3600 秒）。更新规则后，尚未触发的连续次数重新累计。相邻两次上报间隔超过 35 秒也会打断累计。主机监控的“数据过期”提示固定为 35 秒，告警按配置的断采时间触发。
- 资源告警随上报判定，API 每 10 秒检查一次断采。浏览器关闭后，后端仍然工作。部署主机休眠或 API 停止时检查会暂停。迁移后请核对绑定关系和采集器状态。
- 同一资产、同一指标的未恢复告警合并显示。点击行可查看主机信息、触发时的阈值和处理时间线，并跳到对应主机趋势。认领或接手后可补充排查记录。恢复后填写说明并确认关闭。再次异常会生成新记录。
- 资产进入维护、下线、变更地址或环境，以及撤销采集凭据时，系统会关闭仍在触发的告警并记录停止监控的原因。已恢复待确认的记录仍可手动关闭。
- 告警、处理记录和规则版本保存在 PostgreSQL，随数据库备份迁移。处理记录对有查看权限的成员可见，请勿填写密码、令牌或私钥。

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
- 右上角头像菜单提供「账号与权限」和「退出登录」。管理员可以添加成员、调整其他成员的角色和启用状态、查看最近 50 条账号操作记录。查看者可以查阅资产、使用监控页面和修改个人密码。
- 密码使用 Argon2id 哈希。会话保存在 PostgreSQL，浏览器使用 HttpOnly Cookie，12 小时过期。停用账号、修改权限或修改密码会撤销该账号的已有会话。
- 登录、修改密码和初始化请求由 Nginx 限频。账号相关的写请求需要附带 `X-OpsCenter: 1` 请求头。服务健康检查、就绪检查和接口文档保留免登录访问。当前部署仅限本机，若以后启用 HTTPS，需设置 `COOKIE_SECURE=1`。
- API 启动时使用 Alembic 应用[数据库迁移](backend/migrations/README.md)。迁移到其他主机时，保留原有数据库即可保留账号及操作记录。新增服务配置和数据库备份请勿提交到仓库。

### 配置和停止服务

初始化脚本在缺少 `.env` 时生成随机数据库密码和 SSH 主密钥。已存在的文件会保留。PostgreSQL 首次初始化后，单独修改 `.env` 不会更新数据库中的密码。

```sh
docker compose logs --tail=80 api db
docker compose down
```

停止服务后，数据库仍保存在命名卷 `pgdata` 中。换机时单独迁移数据库和密钥。Git 仓库只包含源码、配置模板和文档。

## 目录

| 路径 | 用途 |
| --- | --- |
| `backend/app/main.py` | FastAPI 应用入口 |
| `backend/app/api/v1/` | 账号、资产、SSH、服务检查与 AI 接口路由 |
| `backend/app/db/` | PostgreSQL 连接与事务管理 |
| `backend/app/core/`、`models/`、`schemas/` | 会话安全、模型预留目录与请求校验 |
| `backend/app/services/`、`tasks/`、`ai/` | 资产导入逻辑及预留的异步任务和模型适配器 |
| `backend/migrations/`、`backend/tests/` | Alembic 迁移与接口测试 |
| `frontend/src/` | Vue 页面、组件和 API 客户端 |
| `deploy/nginx/` | 静态页面服务及 API 反向代理 |
| `scripts/` | 本地配置初始化与采集任务管理 |
| `collector/` | 宿主机资源采集器和测试 |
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
| `GET /api/v1/assets` | 资产列表、分组计数和分页，支持 q、group、environment、lifecycle、page |
| `GET /api/v1/assets/{id}` | 查看服务器详情与变更记录 |
| `POST /api/v1/assets`、`PUT /api/v1/assets/{id}` | 管理员添加或更新资产，更新时提交当前 version |
| `POST /api/v1/assets/groups` | 管理员创建分组 |
| `POST /api/v1/assets/import` | 管理员提交 CSV 文本 content，confirm 默认为 false，仅预览 |
| `GET /api/v1/hosts` | 登录后查看主机和最近一小时的指标，可指定 asset_id |
| `POST /api/v1/assets/{id}/metrics` | 绑定的采集器使用 Bearer 令牌上报指标 |
| `GET /api/v1/alerts` | 获取告警列表、状态计数和生效规则，支持 state、q 和 page |
| `GET /api/v1/alerts/summary` | 获取站内通知计数 |
| `GET /api/v1/alerts/{id}` | 查看告警详情和操作时间线 |
| `PUT /api/v1/alerts/rules` | 管理员提交当前 version 及新阈值 |
| `POST /api/v1/alerts/{id}/actions` | 管理员提交 version、action（claim、note 或 close）和处理说明 note |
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
