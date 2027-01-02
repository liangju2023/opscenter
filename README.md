# opscenter

运维中心提供运行概览、资产中心、SSH 终端、主机监控、服务监控、告警中心、发版中心、安全中心、检查记录和账号管理，支持浅色与深色主题。AI 分析接口已预留，默认关闭。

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

仅管理员可以配置 SSH、测试连接及管理密钥。获得临时授权的运维员可使用指定主机的终端。每台资产独立生成一对 Ed25519 登录密钥，平台用 `SSH_MASTER_KEY` 加密私钥后存入 PostgreSQL。所有平台管理员都能以配置的远端用户操作该资产，请按实际需要为该用户授予权限。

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

## 安全中心

管理员可从顶部盾牌图标或头像菜单打开[安全中心](http://127.0.0.1:8080/#security)。安全概览每 30 秒刷新，展示已启用管理员数、有效登录会话数、近 24 小时登录失败次数和有效终端授权数。一个成员可能有多个有效会话。

- **登录提醒**　同一账号在 15 分钟内登录失败至少 3 次时，管理员会收到站内提示。未识别账号合并计数。提醒不会自动锁定账号。登录审计从本次升级开始记录，只有通过参数校验、实际进入登录处理的请求会被统计，网关限频等情况不计入。
- **操作审计**　可按时间、类型、操作人、操作或目标查询登录与退出、账号管理、资产变更、SSH、授权和告警处理记录。授权历史包含发起人、用途、范围、远端用户和原定到期时间。资产操作关联固定编号，旧记录中的名称按当前资产名称显示。登录事件不保存口令或无法匹配的用户名，平台不录制终端内容。审计记录随 PostgreSQL 迁移。
- **终端授权**　仅对已启用的运维员开放。管理员拥有原有管理权限，查看者不能打开终端。运维员保留查看者的资产及监控查看权限，默认没有终端授权。

### 临时开放单台主机终端

1. 在“账号与权限”创建或选择运维员。由管理员在资产详情中完成 SSH 配置和测试。仅“使用中”且验证通过的主机会出现在授权列表。
2. 在“安全中心 → 终端授权 → 临时授权”选择运维员，再按环境和分组选择单台主机。核对远端登录用户后，选择 15 分钟、1 小时、4 小时或 8 小时，填写用途，勿输入敏感信息。授权不扩展至同组其他主机。
3. 运维员重新打开资产详情，点击“打开临时终端”。授权允许使用该远端用户具备的权限，请为主机配置合适的远端账号。运维员不能读取或修改平台 SSH 配置，也不能发起登录测试。
4. 可在“终端授权”页提前撤销授权。剩余时间不超过 15 分钟时，安全中心会提示即将到期。终端每 5 秒复核一次权限，过期、撤销、成员权限变更或账号停用后会断开。资产地址、环境、分组、状态、SSH 配置变更或验证失败也会撤销相关授权，改回原值后需重新授权。关闭终端不会撤销已经在远端执行的操作。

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

## 发版中心

登录后打开[发版中心](http://127.0.0.1:8080/#releases)。所有成员可查看应用、版本、发版单和步骤日志。管理员负责登记、申请、审批和取消。开发、测试环境允许申请人自己审批，预发、生产环境需要另一名管理员审批，回滚遵循同样的规则。发版前会再次核查两人的权限。每个应用的每个环境同时只允许一张未完成的单据。

支持在 macOS 或 Linux 宿主机上运行执行器，部署本机或远程服务器上的单实例、无状态 Docker Compose 服务。切换容器会有短暂中断。每个环境使用独立项目名 `ocrel-应用标识-环境`，请预留独立的端口与项目名。宿主机使用 Python 3.9+ 和支持 `up --wait` 的 Docker Compose。执行器需要本机 Docker 权限，网页及 API 容器没有挂载 Docker 套接字。

### 用已有镜像接入本机应用

1. 在页面登记应用，例如标识 `order-api` 和不含账号、密码或令牌的 HTTPS Git 仓库地址。标识和仓库固定。可直接登记本地镜像，也可按下方说明启用 Git 自动构建。
2. 在应用源码的干净工作区构建镜像。将下方地址换为登记的仓库。也可以由 CI 写入这两个 OCI 标签并事先将镜像拉取到部署主机。标签是构建方声明的信息，平台仅校对仓库、完整提交号和镜像 ID。

```sh
docker build --label org.opencontainers.image.source=https://example.com/team/order-api \
  --label org.opencontainers.image.revision="$(git rev-parse HEAD)" \
  -t order-api:v1.0.0 .
```

3. 回到运维中心项目根目录，准备环境配置。文件名可选 `dev.yaml`、`test.yaml`、`stage.yaml` 或 `prod.yaml`。本机配置目录已被 Git 忽略。

```sh
mkdir -p deploy/targets/order-api
cp -n deploy/releases/target.example.yaml deploy/targets/order-api/test.yaml
```

4. 编辑目标配置，保留唯一的 `app` 服务与镜像变量。按应用实际情况调整端口和容器内健康检查。模板要求镜像内有 wget，应用在 8080 端口提供 /health。仅使用可信配置，避免挂载 Docker 套接字或宿主机敏感目录。配置变更后，先处理完此环境的发版单，再重新绑定。

```sh
python3 scripts/release.py bind order-api test
python3 scripts/release.py import order-api v1.0.0 order-api:v1.0.0
```

5. 页面刷新后选择环境、版本，填写说明并提交。审批通过后，在宿主机执行对应发版单。下面的 42 需要替换为页面上的实际编号。

```sh
python3 scripts/release.py deploy 42
```

如需连续处理所有已审批的发版单，单独在前台运行 `python3 scripts/release.py watch`，默认不开启。使用同一工作目录时只允许一个发版执行器运行。请等当前部署完成后再退出。发版详情每 2 秒刷新进行中的操作，展示步骤和结果。安全中心可按“应用发版”查询审计记录。避免将凭据填入发布说明和审批意见。

### 从 Git 自动构建

先在页面登记应用。在部署运维中心的宿主机上准备一个可信的独立 Git 工作区，`origin` 使用与登记仓库一致、不含凭据的 HTTPS 地址。私有仓库在宿主机配置只读凭据。仅绑定受信任的分支，提交者可以修改 Dockerfile，构建过程会执行其中的指令。当前支持仓库根目录的 Dockerfile，构建上下文由 `git archive` 生成，未提交文件、子模块内容和 Git 历史不会进入构建。

在运维中心根目录运行以下命令，将示例路径换成实际路径。

```sh
python3 scripts/release.py source order-api /srv/git/order-api --branch main --auto
python3 scripts/release.py watch-builds
```

- `watch-builds` 在前台运行，每轮处理完构建队列后等待 30 秒。启用 `--auto` 时，首次检查及分支最新提交变化后会自动构建。执行器把指定分支取到 `refs/opscenter/` 下的独立引用，锁定完整提交号后构建，无需切换当前工作区。网络受限时可加 `--local` 只读本地已提交的分支。
- 若只需要手动申请，重新绑定时省略 `--auto`。管理员点击“发起构建”后，执行器处理排队任务。可以取消排队中的手动任务。每个应用同时只允许一个任务。页面显示最近 10 次构建和上次检查时间，详细 Docker 输出留在执行器终端。
- 没有常驻执行器时，运行 `python3 scripts/release.py build order-api` 可处理一次排队任务，或检查并构建新提交。同一提交自动构建失败后可在页面手动重试。构建异常中断后，先确认执行器已经退出，再用 `python3 scripts/release.py fail-build 12` 结束对应的构建任务，12 替换为构建编号。
- 构建成功后自动登记版本、镜像 ID 和 Git 提交号。相同镜像复用已登记版本。构建不会触发发布，仍需单独申请、审批和执行。构建与发版各有独立的进程锁，可以同时运行。

### 通过 SSH 部署到其他服务器

在宿主机准备专用的 SSH 账号和 Docker Context。先通过可信渠道核对并保存主机公钥，配置非交互式密钥认证，确保该账号能访问目标 Docker。私钥和主机公钥记录由宿主机的 SSH 客户端管理，与资产中心的终端密钥分开。示例中的 `deploy@server.example.com` 和 `order-test` 需要替换为真实账号、主机与连接名称。

```sh
docker context create order-test --docker host=ssh://deploy@server.example.com
docker --context order-test info
python3 scripts/release.py bind order-api test --context order-test
```

- 每个环境绑定一个目标。省略 `--context` 时使用运行运维中心的本机 Docker。远程绑定时会把连接名称、SSH 地址和目标 Docker 的身份纳入配置摘要。审批前请在详情中确认部署目标。变更连接或重装目标 Docker 后，需要重新绑定并申请。
- Compose 配置由执行器本地读取。使用远程部署时，配置里的端口属于目标服务器，挂载路径也必须在目标机上可用。推荐无状态服务使用独立端口并避免宿主机目录挂载。
- 发布前会检查远端平台。若运维中心在 Apple Silicon 上运行且目标为 x86_64 Linux，请先在 CI 构建匹配目标架构的单平台镜像，导入本机后再登记。远端缺少候选镜像时，执行器按镜像 ID 将 `docker image save` 的输出经 SSH 传给远端 `docker image load`，随后复核镜像和提交号。远端已有该镜像时跳过传输。请保留可用于回滚的历史镜像。
- 迁移平台时，应在新宿主机恢复 Git 工作区和只读凭据、SSH 配置及 Docker Context。若路径或连接变动，先完成在途任务，再按新路径执行 `source` 和 `bind`。新宿主机上的执行器默认不会自行启动。

### 失败恢复与换机

- 已登记的版本号和镜像 ID 不能覆盖。部署前会核对配置摘要、实际容器和镜像标签。发版执行器按镜像 ID 切换，不从外部仓库拉取镜像。保留历史镜像，确保回滚时可用。
- 新容器需要通过 Compose 健康检查，最长等待 45 秒。首次发布失败时尝试清理本次失败容器。已有成功版本时尝试恢复上次镜像并重新检查。页面上的“回滚”会申请恢复上一次成功的镜像，继续使用当前绑定的配置。数据库、文件和外部状态需另行备份和恢复。
- 如果状态为“待核查”或执行器意外中断，先确认没有其他执行器正在工作，再检查目标容器与配置。执行 `python3 scripts/release.py reconcile 42` 可据实际状态补记结果。该命令不启动或替换容器。无法确认结果时保持阻塞，需人工修复。
- 换机前暂停发版并等待所有在途任务结束。除平台数据库和密钥外，单独迁移 `deploy/targets/`、各应用所需的环境文件和镜像，可通过 `docker image save` 与 `docker image load` 保持镜像 ID。先按原项目名、服务名和镜像 ID 恢复已部署的应用并核对健康状态，再按需重新绑定配置，最后启用执行器。若目标 CPU 架构不兼容，需提前准备对应镜像，并按新环境接入。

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
| `backend/app/api/v1/` | 账号、权限、资产、SSH、监控、告警、发版、安全与 AI 接口路由 |
| `backend/app/db/` | PostgreSQL 连接与事务管理 |
| `backend/app/core/`、`models/`、`schemas/` | 会话安全、模型预留目录与请求校验 |
| `backend/app/services/`、`tasks/`、`ai/` | 资产导入逻辑及预留的异步任务和模型适配器 |
| `backend/migrations/`、`backend/tests/` | Alembic 迁移与接口测试 |
| `frontend/src/` | Vue 页面、组件和 API 客户端 |
| `deploy/nginx/` | 静态页面服务及 API 反向代理 |
| `deploy/releases/` | 发版目标 Compose 配置模板 |
| `scripts/` | 本地配置初始化、采集任务管理与发版执行器 |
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
| `GET /api/v1/security/summary` | 管理员查看登录风险及终端授权统计 |
| `GET /api/v1/security/events` | 管理员查询操作审计，支持 category、q、days 和 page |
| `GET /api/v1/security/grants` | 管理员查看有效授权、可授权主机和运维员 |
| `POST /api/v1/security/grants`、`DELETE /api/v1/security/grants/{id}` | 管理员签发或撤销单台主机的临时终端授权 |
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
| `GET /api/v1/releases` | 应用、构建状态、部署环境、版本和发版记录，支持 app_id、environment 和 page |
| `GET /api/v1/releases/{id}` | 申请、审批、版本信息与部署日志 |
| `POST /api/v1/releases/apps` | 管理员登记应用与 Git 仓库 |
| `POST /api/v1/releases/apps/{app_id}/builds` | 管理员提交构建源 revision，排队构建指定分支 |
| `POST /api/v1/releases/builds/{build_id}/cancel` | 管理员取消排队中的构建 |
| `POST /api/v1/releases` | 管理员申请发布或回滚 |
| `POST /api/v1/releases/{id}/review` | 管理员批准、驳回或取消发版单 |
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
