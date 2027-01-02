"""Local executor for dedicated, preconfigured single-service Compose projects."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ENVS = ("dev", "test", "stage", "prod")
PLACEHOLDER = "opscenter-release:placeholder"


class Error(Exception):
    pass


def control(command, **data):
    proc = subprocess.run(["docker", "compose", "exec", "-T", "api", "python", "-m",
                           "app.release_cli", command], input=json.dumps(data), cwd=ROOT,
                          capture_output=True, text=True, timeout=20)
    if proc.returncode:
        raise Error(proc.stderr.strip().splitlines()[-1][:180] if proc.stderr else "控制服务不可用")
    return json.loads(proc.stdout)


def docker(args, error, env=None):
    try:
        proc = subprocess.run(["docker", *args], capture_output=True, text=True, cwd=ROOT,
                              env=env, timeout=80, check=True)
        return proc.stdout.strip()
    except subprocess.SubprocessError:
        raise Error(error) from None


def metadata(image):
    if image.startswith("-"):
        raise Error("镜像名无效")
    fields = docker(["image", "inspect", "--format", "{{json .Id}} {{json .Config.Labels}}", image],
                    "未找到本地镜像，请先构建或拉取")
    image_id, labels = fields.split(" ", 1)
    labels = json.loads(labels) or {}
    source = labels.get("org.opencontainers.image.source", "")
    sha = labels.get("org.opencontainers.image.revision", "")
    if not source or not re.fullmatch(r"[a-f0-9]{40}([a-f0-9]{24})?", sha):
        raise Error("镜像缺少 OCI 来源标签或完整提交号")
    try:
        url = urlsplit(source)
    except ValueError:
        raise Error("镜像来源标签不合法") from None
    source = url._replace(netloc=url.netloc.lower()).geturl()
    return dict(image_id=json.loads(image_id), git_sha=sha, repository=source)


class Project:
    def __init__(self, slug, environment):
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,39}", slug) or environment not in ENVS:
            raise Error("应用标识或环境无效")
        self.file = ROOT / "deploy" / "targets" / slug / (environment + ".yaml")
        self.project = "ocrel-" + slug + "-" + environment
        if not self.file.is_file():
            raise Error("请先在本机准备 " + str(self.file.relative_to(ROOT)))

    def compose(self, image, args, error):
        env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
        env["OPSCENTER_RELEASE_IMAGE"] = image
        return docker(["compose", "-p", self.project, "-f", str(self.file), *args], error, env)

    def config_hash(self, image=PLACEHOLDER):
        config = json.loads(self.compose(image, ["config", "--format", "json"], "无法读取目标 Compose 配置"))
        services = config.get("services", {})
        app = services.get("app", {})
        health = app.get("healthcheck", {})
        if (list(services) != ["app"] or app.get("image") != image or app.get("build")
                or app.get("container_name") or not health.get("test") or health.get("disable")
                or health["test"][0] == "NONE" or app.get("privileged") or app.get("profiles")
                or app.get("network_mode") == "host" or app.get("scale", 1) != 1
                or app.get("deploy", {}).get("replicas", 1) != 1):
            raise Error("请检查单服务 app 配置、镜像变量和容器健康检查")
        app["image"] = PLACEHOLDER
        return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()

    def running(self):
        cid = self.compose(PLACEHOLDER, ["ps", "-aq", "app"], "无法获取当前容器")
        if not cid:
            return None, False
        if len(cid.splitlines()) != 1:
            raise Error("目标环境必须是单实例服务")
        fmt = "{{.Image}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}"
        result = docker(["inspect", "--format", fmt, cid], "无法确认当前容器状态")
        image, state, health = result.split()
        return image, state == "running" and health == "healthy"

    def switch(self, image, config_hash):
        if self.config_hash(image) != config_hash:
            raise Error("目标配置发生变化")
        self.compose(image, ["up", "-d", "--no-build", "--pull", "never", "--no-deps",
                             "--wait", "--wait-timeout", "45", "app"], "容器未能启动或健康检查未通过")
        if self.running() != (image, True):
            raise Error("运行镜像或健康状态不符合预期")


def deploy(rid, reconcile=False):
    job = control("inspect" if reconcile else "claim", id=rid)
    if job.get("cancelled"):
        print(f"#{rid} 申请人或审批人权限已失效，发版单已取消", flush=True)
        return False
    image, previous = job["image_id"], job["previous_image"]

    def finish(outcome, message):
        control("reconcile" if reconcile else "finish", id=rid, outcome=outcome, message=message)
        print(f"#{rid} {message}", flush=True)
        return outcome == "succeeded"

    try:
        project = Project(job["slug"], job["environment"])
        actual, healthy = project.running()
        if reconcile:
            if actual == image and healthy and project.config_hash(image) == job["config_hash"]:
                return finish("succeeded", "中断核对完成，目标镜像已运行并通过健康检查")
            if actual == previous and (not previous or healthy):
                return finish("failed", "中断核对完成，目标版本未生效，原状态已确认")
            raise Error("实际状态不匹配，请先人工修复服务")
        if actual != previous:
            return finish("blocked", "当前容器与上次成功版本不符，未执行切换，请人工核对")
        if project.config_hash(image) != job["config_hash"]:
            return finish("failed", "配置与审批时不一致，未执行切换")
        for ref, sha in [(image, job["git_sha"]), (previous, job["previous_sha"])]:
            if ref:
                info = metadata(ref)
                if (info["image_id"] != ref or info["git_sha"] != sha or
                        info["repository"].rstrip("/").removesuffix(".git") != job["repository"]):
                    raise Error("镜像来源、ID 或提交号不一致")
    except Error as exc:
        if reconcile:
            raise
        return finish("failed", str(exc) + "，未切换版本")
    control("progress", id=rid, message="配置与制品核对通过，启动目标容器并等待健康检查")
    try:
        project.switch(image, job["config_hash"])
    except Error as exc:
        try:
            control("progress", id=rid, message=str(exc) + ("，正在恢复上一个版本" if previous else "，正在停止首次部署"))
        except (Error, subprocess.SubprocessError):
            pass  # An unavailable log sink must not prevent recovery.
        try:
            if previous:
                project.switch(previous, job["config_hash"])
                return finish("failed", "发布失败，已恢复上一个版本并通过健康检查")
            if project.running()[0] == image:
                project.compose(image, ["rm", "-s", "-f", "app"], "无法清理本次失败的首发容器")
            if project.running()[0]:
                raise Error("现场状态无法确认")
            return finish("failed", "首次发布失败，未保留运行容器")
        except Error:
            return finish("blocked", "未能确认恢复结果，已阻止后续发布，请人工检查")
    return finish("succeeded", "运行镜像核对一致，容器健康检查通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    bind = sub.add_parser("bind")
    bind.add_argument("slug")
    bind.add_argument("environment", choices=ENVS)
    register = sub.add_parser("import")
    register.add_argument("slug")
    register.add_argument("version")
    register.add_argument("image")
    for cmd in ("deploy", "reconcile"):
        sub.add_parser(cmd).add_argument("id", type=int)
    sub.add_parser("watch")
    args = parser.parse_args()
    if args.command == "bind":
        project = Project(args.slug, args.environment)
        result = control("bind", slug=args.slug, environment=args.environment, config_hash=project.config_hash())
        print("已绑定环境", result["id"])
    elif args.command == "import":
        result = control("import", slug=args.slug, version=args.version, **metadata(args.image))
        print("已登记制品", result["id"])
    else:
        directory = ROOT / "logs"
        directory.mkdir(mode=0o700, exist_ok=True)
        with (directory / "release.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Error("此项目已有执行器运行") from None
            if args.command == "watch":
                print("正在等待已审批的任务，按 Ctrl+C 退出", flush=True)
                while True:
                    job = control("next")
                    if job:
                        deploy(job["id"])
                    time.sleep(5)
            elif not deploy(args.id, args.command == "reconcile"):
                return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Error, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
