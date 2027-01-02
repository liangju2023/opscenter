from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import Admin, DB, User
from app.core.security import require_write_header
from app.services.builds import BuildRequest, enqueue
from app.services.releases import (
    Application, Decision, Environment, OPEN, Submission, check_submission, decision, log, target,
)

router = APIRouter(prefix="/releases", tags=["发版中心"], dependencies=[Depends(require_write_header)])


@router.post("/apps", status_code=201)
def create_app(data: Application, db: DB, admin: Admin):
    app = db.execute("""
        INSERT INTO release_apps(slug,name,repository,creator_id)
        VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id
    """, (data.slug, data.name, data.repository, admin["id"])).fetchone()
    if not app:
        raise HTTPException(409, "应用标识已存在")
    return app


@router.post("/apps/{app_id}/builds", status_code=201)
def queue_build(app_id: int, data: BuildRequest, db: DB, admin: Admin):
    return enqueue(db, app_id, data.revision, admin["id"])


@router.post("/builds/{build_id}/cancel")
def cancel_build(build_id: int, db: DB, admin: Admin):
    row = db.execute("""
        UPDATE release_builds SET status='cancelled',message=%s,updated_at=now()
        WHERE id=%s AND status='queued' RETURNING id
    """, ("已由 " + admin["username"] + " 取消", build_id)).fetchone()
    if not row:
        raise HTTPException(409, "只能取消仍在排队的任务")
    return row


@router.get("")
def dashboard(db: DB, user: User, app_id: int | None = Query(None, gt=0),
              environment: Environment | None = None, page: int = Query(1, ge=1, le=1000000)):
    apps = db.execute("SELECT id,slug,name,repository FROM release_apps ORDER BY id DESC").fetchall()
    if not apps:
        return {"apps": [], "targets": [], "source": None, "builds": [], "artifacts": [], "items": [], "pages": 1, "page": 1, "total": 0}
    if app_id is None:
        app_id = apps[0]["id"]
    if not any(a["id"] == app_id for a in apps):
        raise HTTPException(404, "应用不存在")
    source = db.execute("""
        SELECT branch,local_only,auto_build,last_check,issue,revision FROM release_sources WHERE app_id=%s
    """, (app_id,)).fetchone()
    builds = db.execute("""
        SELECT b.id,b.branch,b.status,b.git_sha,b.message,b.created_at,b.updated_at,u.username AS requester,
               f.version FROM release_builds b LEFT JOIN accounts u ON u.id=b.requester_id
        LEFT JOIN release_artifacts f ON f.id=b.artifact_id WHERE b.app_id=%s ORDER BY b.id DESC LIMIT 10
    """, (app_id,)).fetchall()
    targets = db.execute("""
        SELECT t.id,t.environment,t.config_hash,t.docker_context,t.current_id,r.artifact_id,b.version,b.git_sha,
               p.artifact_id AS rollback_id,previous.version AS rollback_version,
               o.id AS open_id,o.status AS open_status
        FROM release_targets t LEFT JOIN releases r ON r.id=t.current_id
        LEFT JOIN release_artifacts b ON b.id=r.artifact_id
        LEFT JOIN releases p ON p.id=r.previous_id
        LEFT JOIN release_artifacts previous ON previous.id=p.artifact_id
        LEFT JOIN releases o ON o.target_id=t.id AND o.status=ANY(%s)
        WHERE t.app_id=%s ORDER BY t.id
    """, (list(OPEN), app_id)).fetchall()
    artifacts = db.execute("""
        SELECT id,version,git_sha,image_id,created_at FROM release_artifacts
        WHERE app_id=%s ORDER BY id DESC
    """, (app_id,)).fetchall()
    where = " WHERE app_id=%s"
    params = [app_id]
    if environment:
        where += " AND environment=%s"
        params.append(environment)
    total = db.execute("SELECT count(*) AS n FROM release_overview"+where, params).fetchone()["n"]
    pages = max(1, (total+11)//12)
    page = min(page, pages)
    items = db.execute("SELECT * FROM release_overview"+where+" ORDER BY id DESC LIMIT 12 OFFSET %s",
                       [*params, (page-1)*12]).fetchall()
    return dict(apps=apps, targets=targets, artifacts=artifacts, source=source, builds=builds,
                items=items, page=page, pages=pages, total=total)


def get_details(db, release_id):
    row = db.execute("SELECT * FROM release_overview WHERE id=%s", (release_id,)).fetchone()
    if not row:
        raise HTTPException(404, "发版单不存在")
    row["logs"] = db.execute("""
        SELECT l.id,l.created_at,l.message,u.username AS actor FROM release_logs l
        LEFT JOIN accounts u ON l.actor_id=u.id WHERE release_id=%s ORDER BY l.id
    """, (release_id,)).fetchall()
    return row


@router.get("/{release_id}")
def detail(release_id: int, db: DB, user: User):
    return get_details(db, release_id)


@router.post("", status_code=201)
def submit(data: Submission, db: DB, admin: Admin):
    row = target(db, data.target_id)
    check_submission(row, data)
    if not db.execute("SELECT 1 FROM release_artifacts WHERE id=%s AND app_id=%s",
                      (data.artifact_id, row["app_id"])).fetchone():
        raise HTTPException(409, "未找到这个应用的制品")
    created = db.execute("""
        INSERT INTO releases(target_id,artifact_id,previous_id,config_hash,rollback,status,requester_id,note,docker_context)
        VALUES (%s,%s,%s,%s,%s,'pending',%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id
    """, (row["id"], data.artifact_id, row["current_id"], row["config_hash"], data.rollback,
          admin["id"], data.note, row["docker_context"])).fetchone()
    if not created:
        raise HTTPException(409, "此环境已有未完成的发版单")
    log(db, created["id"], "提交回滚申请" if data.rollback else "提交发布申请", admin["id"])
    return get_details(db, created["id"])


@router.post("/{release_id}/review")
def review(release_id: int, data: Decision, db: DB, admin: Admin):
    row = db.execute("""
        SELECT r.*,t.environment FROM releases r JOIN release_targets t ON t.id=r.target_id
        WHERE r.id=%s FOR UPDATE OF r
    """, (release_id,)).fetchone()
    if not row:
        raise HTTPException(404, "发版单不存在")
    status, message = decision(row, data, admin["id"])
    reviewer = row["reviewer_id"] if status == "cancelled" else admin["id"]
    db.execute("UPDATE releases SET status=%s,reviewer_id=%s,updated_at=now() WHERE id=%s",
               (status, reviewer, release_id))
    log(db, release_id, message + (" · " + data.note if data.note else ""), admin["id"])
    return get_details(db, release_id)
