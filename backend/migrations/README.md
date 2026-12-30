# 数据库迁移

Alembic 沿用后端使用的 PGHOST、PGPORT、PGUSER、PGDATABASE 和 PGPASSWORD。Compose 在每次启动 API 前执行 `alembic upgrade head`，迁移失败时不会启动 API。首次升级会增加账号、登录会话、初始化码和账号操作记录表，不创建默认用户。

在 backend 目录激活 Python 环境后，使用 `alembic revision -m "变更描述"` 新建版本，编写并检查迁移脚本。先在空库和上个版本的测试库验证升级，再备份实际数据库并发布。使用 `docker compose exec api alembic current` 查看部署版本。降级可能删除数据，请先评估影响。
