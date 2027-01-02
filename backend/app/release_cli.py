"""Control-plane operations available to the local Compose operator, never over HTTP."""
import json
import sys

from pydantic import Field

from app.db.connection import connect
from app.services import builds
from app.services.releases import Application, Environment, Fields, OPEN, log


class AppKey(Fields):
    slug: str = Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")


class Bind(AppKey):
    docker_context: str = Field(default="", pattern=r"^([a-zA-Z0-9][a-zA-Z0-9_.-]{0,63})?$")
    environment: Environment
    config_hash: str = Field(pattern="^[a-f0-9]{64}$")


class Artifact(AppKey):
    version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    image_id: str = Field(pattern="^sha256:[a-f0-9]{64}$")
    git_sha: str = Field(pattern=r"^[a-f0-9]{40}([a-f0-9]{24})?$")
    repository: str


def register(db, command, data):
    item = (Bind if command == "bind" else Artifact).model_validate(data)
    app = db.execute("SELECT * FROM release_apps WHERE slug=%s FOR UPDATE", (item.slug,)).fetchone()
    if not app:
        raise ValueError("请在发版中心先登记应用")
    if command == "bind":
        prior = db.execute("SELECT * FROM release_targets WHERE app_id=%s AND environment=%s FOR UPDATE",
                           (app["id"], item.environment)).fetchone()
        if prior and db.execute("SELECT 1 FROM releases WHERE target_id=%s AND status=ANY(%s)",
                                (prior["id"], list(OPEN))).fetchone():
            raise ValueError("此环境有未完成的发版单，不能修改配置")
        return db.execute("""
            INSERT INTO release_targets(app_id,environment,config_hash,docker_context) VALUES (%s,%s,%s,%s)
            ON CONFLICT(app_id,environment) DO UPDATE SET config_hash=excluded.config_hash,
            docker_context=excluded.docker_context,updated_at=now()
            RETURNING id
        """, (app["id"], item.environment, item.config_hash, item.docker_context)).fetchone()
    if Application.repo(item.repository) != app["repository"]:
        raise ValueError("镜像来源与应用仓库不一致")
    result = db.execute("""
        INSERT INTO release_artifacts(app_id,version,git_sha,image_id) VALUES (%s,%s,%s,%s)
        ON CONFLICT DO NOTHING RETURNING id
    """, (app["id"], item.version, item.git_sha, item.image_id)).fetchone()
    if not result:
        raise ValueError("版本号或镜像 ID 已登记，不能覆盖")
    return result


def dispatch(db, command, data):
    if command in ("bind", "import"):
        return register(db, command, data)
    if command == "source":
        return builds.configure(db, data)
    if command == "sources":
        return builds.sources(db, data.get("slug"))
    if command == "build-start":
        return builds.start(db, data)
    if command == "build-fail":
        return builds.fail(db, int(data["id"]), data["message"])
    if command == "build-complete":
        return builds.complete(db, int(data["id"]), Artifact.model_validate(data["artifact"]))
    if command == "next":
        return db.execute("SELECT id FROM releases WHERE status='approved' ORDER BY id LIMIT 1").fetchone()
    rid = int(data["id"])
    if command == "claim":
        # Serialize the final permissions check with account role changes.
        db.execute("SELECT pg_advisory_xact_lock(6282049)")
    job = db.execute("""
        SELECT r.*,t.current_id,t.config_hash AS active_hash,t.docker_context AS active_context FROM release_overview r
        JOIN release_targets t ON t.id=r.target_id WHERE r.id=%s
    """, (rid,)).fetchone()
    if not job:
        raise ValueError("发版单不存在")
    db.execute("SELECT id FROM release_targets WHERE id=%s FOR UPDATE", (job["target_id"],))
    row = db.execute("SELECT status FROM releases WHERE id=%s FOR UPDATE", (rid,)).fetchone()
    status = row["status"]
    if command in ("claim", "inspect"):
        if command == "claim":
            if status != "approved":
                raise ValueError("只能执行审批通过且未执行的发版单")
            users = db.execute("""
                SELECT count(*) AS n FROM accounts WHERE id=ANY(%s) AND role='admin' AND enabled
            """, (list({job["requester_id"], job["reviewer_id"]}),)).fetchone()["n"]
            if not job["reviewer_id"] or users != len({job["requester_id"], job["reviewer_id"]}):
                db.execute("UPDATE releases SET status='cancelled',updated_at=now() WHERE id=%s", (rid,))
                log(db, rid, "申请人或审批人权限已失效，自动取消申请")
                return {"cancelled": True}
            if (job["current_id"] != job["previous_id"] or job["active_hash"] != job["config_hash"]
                    or job["active_context"] != job["docker_context"]):
                raise ValueError("环境已变化，请重新审批")
            db.execute("UPDATE releases SET status='running',updated_at=now() WHERE id=%s", (rid,))
            log(db, rid, "执行器已接单，开始核对配置与镜像")
        elif status not in ("running", "blocked"):
            raise ValueError("仅可核对执行中或需要人工检查的发版单")
        return {k: job[k] for k in ("slug", "environment", "config_hash", "docker_context", "repository", "git_sha",
                                     "image_id", "previous_image", "previous_sha")}
    if status != "running" and not (command == "reconcile" and status == "blocked"):
        raise ValueError("发版单状态已变化")
    if command not in ("progress", "finish", "reconcile"):
        raise ValueError("未知操作")
    if command != "progress":
        outcome = data["outcome"]
        if outcome not in ("succeeded", "failed", "blocked"):
            raise ValueError("无效结果")
        if outcome == "succeeded":
            db.execute("UPDATE release_targets SET current_id=%s,updated_at=now() WHERE id=%s",
                       (rid, job["target_id"]))
        db.execute("UPDATE releases SET status=%s,updated_at=now() WHERE id=%s", (outcome, rid))
    log(db, rid, data["message"][:240])
    return {"ok": True}


if __name__ == "__main__":
    try:
        with connect() as db:
            result = dispatch(db, sys.argv[1], json.load(sys.stdin))
        print(json.dumps(result))
    except ValueError as exc:
        raise SystemExit(str(exc) if type(exc) is ValueError else "参数校验失败，请核对应用、版本和镜像标签") from None
