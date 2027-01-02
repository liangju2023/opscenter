from typing import Literal
from urllib.parse import urlsplit
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

Environment = Literal["dev", "test", "stage", "prod"]
OPEN = ("pending", "approved", "running", "blocked")


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    @field_validator("*")
    @classmethod
    def clean(cls, value):
        if isinstance(value, str) and any(ord(ch) < 32 and ch not in "\r\n" for ch in value):
            raise ValueError("无效字符")
        return value


class Application(Fields):
    name: str = Field(min_length=1, max_length=80)
    slug: str = Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")
    repository: str = Field(max_length=300)

    @field_validator("repository")
    @classmethod
    def repo(cls, value):
        # Only a public identifier. No credentials, query strings or refspecs.
        url = urlsplit(value)
        if (url.scheme != "https" or not re.fullmatch(r"[a-zA-Z0-9.-]+", url.netloc)
                or not re.fullmatch(r"/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)+/?", url.path)
                or any(s in (".", "..", ".git") for s in url.path.split("/"))
                or url.query or url.fragment or any(c.isspace() for c in value)):
            raise ValueError("请输入不含凭据的 HTTPS 仓库地址")
        return "https://" + url.netloc.lower() + url.path.rstrip("/").removesuffix(".git")


class Submission(Fields):
    target_id: int = Field(gt=0)
    current_id: int | None
    config_hash: str = Field(pattern="^[a-f0-9]{64}$")
    artifact_id: int = Field(gt=0)
    rollback: bool = False
    note: str = Field(min_length=1, max_length=500)


class Decision(Fields):
    action: Literal["approve", "reject", "cancel"]
    note: str = Field(default="", max_length=300)


def log(db, release_id, message, actor=None):
    db.execute("INSERT INTO release_logs(release_id,message,actor_id) VALUES (%s,%s,%s)",
               (release_id, message, actor))


def target(db, target_id):
    return db.execute("""
        SELECT t.*,r.artifact_id,p.artifact_id AS rollback_id
        FROM release_targets t LEFT JOIN releases r ON r.id=t.current_id
        LEFT JOIN releases p ON p.id=r.previous_id
        WHERE t.id=%s FOR UPDATE OF t
    """, (target_id,)).fetchone()


def check_submission(row, data):
    if not row or row["config_hash"] != data.config_hash or row["current_id"] != data.current_id:
        raise HTTPException(409, "环境或当前版本已变化，请刷新后再提交")
    if data.rollback and data.artifact_id != row["rollback_id"]:
        raise HTTPException(409, "只能回滚到此环境的上一个成功版本")
    if data.artifact_id == row["artifact_id"]:
        raise HTTPException(409, "该版本已经在此环境运行")


def decision(row, data, actor):
    if data.action == "cancel":
        if row["status"] not in ("pending", "approved"):
            raise HTTPException(409, "只能取消尚未执行的申请")
        return "cancelled", "取消申请"
    if row["status"] != "pending":
        raise HTTPException(409, "申请已处理，请刷新详情")
    if row["environment"] in ("stage", "prod") and row["requester_id"] == actor:
        raise HTTPException(403, "预发和生产环境须由另一名管理员审批")
    if data.action == "reject":
        if not data.note:
            raise HTTPException(422, "请填写驳回原因")
        return "rejected", "驳回申请"
    return "approved", "审批通过，等待执行器"
