"""Git builds are enabled only by the operator of the local builder."""
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field, field_validator

from app.services.releases import Application, Fields


class Source(Fields):
    slug: str = Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")
    repository: str
    branch: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,99}$")
    directory: str = Field(pattern=r"^/", max_length=4096)
    auto_build: bool
    local_only: bool

    @field_validator("branch")
    @classmethod
    def valid_branch(cls, value):
        if any(x.startswith(".") or x.endswith(".lock") or not x for x in value.split("/")):
            raise ValueError("无效分支")
        if ".." in value or value.endswith("."):
            raise ValueError("无效分支")
        return value


class BuildRequest(Fields):
    revision: int = Field(gt=0)


class Start(BuildRequest):
    app_id: int = Field(gt=0)
    git_sha: Annotated[str, Field(pattern=r"^[a-f0-9]{40}([a-f0-9]{24})?$")] | None
    queued_id: int | None
    issue: str = Field(default="", max_length=180)


def running(db, app_id):
    return db.execute("""
        SELECT * FROM release_builds WHERE app_id=%s AND status IN ('queued','running') FOR UPDATE
    """, (app_id,)).fetchone()


def configure(db, data):
    item = Source.model_validate(data)
    app = db.execute("SELECT id,repository FROM release_apps WHERE slug=%s FOR UPDATE", (item.slug,)).fetchone()
    if not app or app["repository"] != Application.repo(item.repository):
        raise ValueError("应用未登记或 Git origin 与登记仓库不一致")
    db.execute("SELECT app_id FROM release_sources WHERE app_id=%s FOR UPDATE", (app["id"],))
    if running(db, app["id"]):
        raise ValueError("请先处理队列中的构建任务")
    return db.execute("""
        INSERT INTO release_sources(app_id,branch,directory,local_only,auto_build)
        VALUES (%s,%s,%s,%s,%s) ON CONFLICT(app_id) DO UPDATE SET
        directory=excluded.directory,branch=excluded.branch,local_only=excluded.local_only,
        auto_build=excluded.auto_build,revision=release_sources.revision+1,last_check=NULL,issue=NULL
        RETURNING branch,auto_build,local_only
    """, (app["id"], item.branch, item.directory, item.local_only, item.auto_build)).fetchone()


def sources(db, slug):
    return db.execute("""
        SELECT s.app_id,s.revision,s.branch,s.directory,s.local_only,a.slug,a.repository,b.id AS queued_id
        FROM release_sources s JOIN release_apps a ON a.id=s.app_id
        LEFT JOIN release_builds b ON b.app_id=s.app_id AND b.status IN ('queued','running')
        WHERE (b.status IS NULL OR b.status='queued') AND
              (a.slug=%s OR (%s::text IS NULL AND (b.id IS NOT NULL OR s.auto_build)))
        ORDER BY b.id NULLS LAST,s.app_id
    """, (slug, slug)).fetchall()


def enqueue(db, app_id, revision, actor):
    src = db.execute("SELECT * FROM release_sources WHERE app_id=%s FOR UPDATE", (app_id,)).fetchone()
    if not src or src["revision"] != revision:
        raise HTTPException(409, "构建源尚未配置或已变化，请刷新")
    if running(db, app_id):
        raise HTTPException(409, "已有构建排队或执行中")
    return db.execute("""
        INSERT INTO release_builds(app_id,branch,requester_id,status,message)
        VALUES (%s,%s,%s,'queued','等待构建执行器') RETURNING id
    """, (app_id, src["branch"], actor)).fetchone()


def start(db, data):
    item = Start.model_validate(data)
    db.execute("SELECT pg_advisory_xact_lock(6282049)")
    src = db.execute("SELECT * FROM release_sources WHERE app_id=%s FOR UPDATE", (item.app_id,)).fetchone()
    if not src or src["revision"] != item.revision:
        raise ValueError("构建源已变化，请重新检查")
    job = running(db, item.app_id)
    if (job and (job["status"] != "queued" or job["id"] != item.queued_id)) or (not job and item.queued_id):
        return {"skip": "构建队列已变化"}
    if job and not db.execute("SELECT 1 FROM accounts WHERE id=%s AND role='admin' AND enabled",
                              (job["requester_id"],)).fetchone():
        db.execute("""UPDATE release_builds SET status='cancelled',message='申请人权限已失效',
                      updated_at=now() WHERE id=%s""", (job["id"],))
        return {"skip": "申请人权限已失效"}
    db.execute("UPDATE release_sources SET last_check=now(),issue=%s WHERE app_id=%s",
               (item.issue or None, item.app_id))
    if not item.git_sha:
        if job:
            fail(db, job["id"], item.issue, "queued")
        return {"skip": item.issue}
    if not job:
        prior = db.execute("""
            SELECT git_sha FROM release_builds WHERE app_id=%s AND git_sha IS NOT NULL
            ORDER BY id DESC LIMIT 1
        """, (item.app_id,)).fetchone()
        if prior and prior["git_sha"] == item.git_sha:
            return {"skip": "分支提交未变化"}
        job = db.execute("""
            INSERT INTO release_builds(app_id,branch,status,message) VALUES (%s,%s,'queued','检测到新提交')
            RETURNING id
        """, (item.app_id, src["branch"])).fetchone()
    return db.execute("""
        UPDATE release_builds SET status='running',git_sha=%s,message='已锁定提交，正在构建镜像',
        updated_at=now() WHERE id=%s RETURNING id
    """, (item.git_sha, job["id"])).fetchone()


def fail(db, bid, message, status="running"):
    result = db.execute("""
        UPDATE release_builds SET status='failed',message=%s,updated_at=now()
        WHERE id=%s AND status=%s RETURNING id
    """, (message[:180], bid, status)).fetchone()
    if not result:
        raise ValueError("构建任务已结束或不存在")
    return result


def complete(db, bid, item):
    job = db.execute("""
        SELECT b.*,a.repository,a.slug FROM release_builds b JOIN release_apps a ON a.id=b.app_id
        WHERE b.id=%s AND b.status='running' FOR UPDATE OF b
    """, (bid,)).fetchone()
    if (not job or item.git_sha != job["git_sha"] or item.slug != job["slug"]
            or Application.repo(item.repository) != job["repository"]):
        raise ValueError("构建任务或镜像来源与锁定提交不一致")
    artifact = db.execute("""
        INSERT INTO release_artifacts(app_id,version,git_sha,image_id) VALUES (%s,%s,%s,%s)
        ON CONFLICT(app_id,image_id) DO UPDATE SET image_id=excluded.image_id
        WHERE release_artifacts.git_sha=excluded.git_sha RETURNING id,version
    """, (job["app_id"], item.version, item.git_sha, item.image_id)).fetchone()
    if not artifact:
        raise ValueError("已有镜像的提交号不一致")
    db.execute("""
        UPDATE release_builds SET status='succeeded',message='已登记版本 ' || %s,
        artifact_id=%s,updated_at=now() WHERE id=%s
    """, (artifact["version"], artifact["id"], bid))
    return artifact
