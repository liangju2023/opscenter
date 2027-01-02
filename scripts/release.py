"""Build and release trusted Git revisions to local or remote Compose projects."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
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


def metadata(image, flags=()):
    if image.startswith("-"):
        raise Error("镜像名无效")
    fields = docker([*flags, "image", "inspect", "--format", "{{json .Id}} {{json .Config.Labels}}", image],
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


def verify_image(info, image, sha, repository):
    if (info["image_id"] != image or info["git_sha"] != sha
            or info["repository"].rstrip("/").removesuffix(".git") != repository):
        raise Error("镜像来源、ID 或提交号不一致")


def platform(value):
    os_name, _, arch = value.partition("/")
    arch = {"aarch64": "arm64", "x86_64": "amd64", "armv7l": "arm", "armv6l": "arm"}.get(arch, arch)
    if not os_name or not arch:
        raise Error("无法确认目标平台")
    return os_name, arch


def check_platform(image, flags, *, local):
    host = docker([*flags, "info", "--format", "{{.OSType}}/{{.Architecture}}"], "无法读取远程平台")
    target = [] if local else flags
    artifact = docker([*target, "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", image],
                      "无法读取镜像平台")
    if platform(host) != platform(artifact):
        raise Error("镜像与远程主机的系统或 CPU 架构不匹配")


def transfer_image(image, flags):
    # Stream by immutable ID. Nothing is copied to a remote shell or registry.
    try:
        with subprocess.Popen(["docker", "image", "save", image], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, cwd=ROOT) as source:
            try:
                subprocess.run(["docker", *flags, "image", "load", "--quiet"], stdin=source.stdout,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               cwd=ROOT, timeout=900, check=True)
                if source.wait(timeout=15):
                    raise Error("导出本机镜像失败")
            finally:
                if source.poll() is None:
                    source.kill()
    except (OSError, subprocess.SubprocessError):
        raise Error("镜像传输失败，请检查连接、空间和目标平台") from None


class Project:
    def __init__(self, slug, environment, context=""):
        self.context = context
        self.flags = ["--context", context] if context else []
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,39}", slug) or environment not in ENVS:
            raise Error("应用标识或环境无效")
        self.file = ROOT / "deploy" / "targets" / slug / (environment + ".yaml")
        self.project = "ocrel-" + slug + "-" + environment
        if not self.file.is_file():
            raise Error("请先在本机准备 " + str(self.file.relative_to(ROOT)))

    def destination(self):
        if not self.context:
            return None
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", self.context):
            raise Error("远程 Docker Context 名称不合法")
        endpoint = docker(["context", "inspect", self.context, "--format", "{{.Endpoints.docker.Host}}"],
                          "未找到远程 Docker Context")
        url = urlsplit(endpoint)
        if url.scheme != "ssh" or not url.hostname or url.password is not None or url.query or url.fragment:
            raise Error("远程环境仅支持不含密码的 SSH Context")
        identity = docker([*self.flags, "info", "--format", "{{.ID}}"], "无法连接远程 Docker，请检查 SSH 连接")
        if not identity:
            raise Error("无法确认远端 Docker 身份")
        return [self.context, endpoint, identity]

    def prepare_image(self, image, sha, repository, transfer):
        if not self.context:
            info = metadata(image)
        else:
            try:
                info = metadata(image, self.flags)
            except Error:
                if not transfer:
                    raise Error("远程缺少可恢复的上一版本镜像") from None
                verify_image(metadata(image), image, sha, repository)
                check_platform(image, self.flags, local=True)
                transfer_image(image, self.flags)
                info = metadata(image, self.flags)
            else:
                if transfer:
                    check_platform(image, self.flags, local=False)
        verify_image(info, image, sha, repository)

    def compose(self, image, args, error):
        env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
        env["OPSCENTER_RELEASE_IMAGE"] = image
        return docker([*self.flags, "compose", "-p", self.project, "-f", str(self.file), *args], error, env)

    def config_hash(self, image=PLACEHOLDER):
        destination = self.destination()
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
        if destination:
            config["opscenter_destination"] = destination
        app["image"] = PLACEHOLDER
        return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()

    def running(self):
        cid = self.compose(PLACEHOLDER, ["ps", "-aq", "app"], "无法获取当前容器")
        if not cid:
            return None, False
        if len(cid.splitlines()) != 1:
            raise Error("目标环境必须是单实例服务")
        fmt = "{{.Image}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}"
        result = docker([*self.flags, "inspect", "--format", fmt, cid], "无法确认当前容器状态")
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
        context = job.get("docker_context", "")
        project = Project(job["slug"], job["environment"], context)
        if (context or reconcile) and project.config_hash(image) != job["config_hash"]:
            raise Error("部署目标或配置已变化，请核对环境绑定")
        actual, healthy = project.running()
        if reconcile:
            if actual == image and healthy and project.config_hash(image) == job["config_hash"]:
                return finish("succeeded", "中断核对完成，目标镜像已运行并通过健康检查")
            if actual == previous and (not previous or healthy):
                return finish("failed", "中断核对完成，目标版本未生效，原状态已确认")
            raise Error("实际状态不匹配，请先人工修复服务")
        if actual != previous:
            return finish("blocked", "当前容器与上次成功版本不符，未执行切换，请人工核对")
        if not context and project.config_hash(image) != job["config_hash"]:
            return finish("failed", "配置与审批时不一致，未执行切换")
        if previous:
            project.prepare_image(previous, job["previous_sha"], job["repository"], False)
        if context:
            control("progress", id=rid, message="已确认远程目标 " + context + "，检查并按需传输镜像")
        project.prepare_image(image, job["git_sha"], job["repository"], True)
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
            if context and project.config_hash(image) != job["config_hash"]:
                raise Error("部署目标已变化")
            if project.running()[0] == image:
                project.compose(image, ["rm", "-s", "-f", "app"], "无法清理本次失败的首发容器")
            if project.running()[0]:
                raise Error("现场状态无法确认")
            return finish("failed", "首次发布失败，未保留运行容器")
        except Error:
            return finish("blocked", "未能确认恢复结果，已阻止后续发布，请人工检查")
    return finish("succeeded", "运行镜像核对一致，容器健康检查通过")


def git(directory, *args, stdout=subprocess.PIPE):
    try:
        proc = subprocess.run(["git", "-C", str(directory), *args],
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, stdin=subprocess.DEVNULL,
                              stdout=stdout, stderr=subprocess.DEVNULL, timeout=180, check=True)
        return proc.stdout.decode().strip() if proc.stdout else ""
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise Error("Git 操作失败，请检查仓库、分支和只读凭据") from None


def origin(directory):
    value = git(directory, "remote", "get-url", "origin")
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+/[a-zA-Z0-9_./-]+", value):
        raise Error("构建仓库需要不含凭据的 HTTPS origin")
    url = urlsplit(value)
    return "https://" + url.netloc.lower() + url.path.rstrip("/").removesuffix(".git")


def revision(source):
    directory, branch = source["directory"], source["branch"]
    if origin(directory) != source["repository"]:
        raise Error("本机仓库来源已变更，未执行构建")
    ref = "refs/heads/" + branch
    git(directory, "check-ref-format", ref)
    if not source["local_only"]:
        target = "refs/opscenter/" + source["slug"] + "/" + branch
        git(directory, "fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
            "origin", "+" + ref + ":" + target)
        ref = target
    sha = git(directory, "rev-parse", "--verify", ref + "^{commit}")
    if not re.fullmatch(r"[a-f0-9]{40}([a-f0-9]{24})?", sha):
        raise Error("无法锁定 Git 提交")
    return sha


def build_image(source, sha, bid):
    version = f"git-{sha[:12]}-{bid}"
    tag = "ocbuild-" + source["slug"] + ":" + version
    with tempfile.TemporaryFile() as archive:
        git(source["directory"], "archive", "--format=tar", sha, stdout=archive)
        archive.seek(0)
        try:
            subprocess.run(["docker", "build", "--load", "--label",
                            "org.opencontainers.image.source=" + source["repository"], "--label",
                            "org.opencontainers.image.revision=" + sha, "-t", tag, "-"],
                           stdin=archive, cwd=ROOT, check=True, timeout=1800)
        except (OSError, subprocess.SubprocessError):
            raise Error("Docker 构建失败或超时，请检查执行器终端和根目录 Dockerfile") from None
    info = metadata(tag)
    verify_image(info, info["image_id"], sha, source["repository"])
    return dict(slug=source["slug"], version=version, **info)


def build(source):
    params = {k: source[k] for k in ("app_id", "revision", "queued_id")}
    try:
        sha = revision(source)
    except Error as exc:
        control("build-start", **params, git_sha=None, issue=str(exc))
        raise
    job = control("build-start", **params, git_sha=sha)
    if "skip" in job:
        if source["queued_id"]:
            raise Error(job["skip"])
        return None
    bid = job["id"]
    print(f"构建 #{bid} {source['slug']} {sha}", flush=True)
    try:
        item = build_image(source, sha, bid)
    except (Error, OSError) as exc:
        control("build-fail", id=bid, message=str(exc) if isinstance(exc, Error) else "本地构建文件不可用")
        raise
    try:
        result = control("build-complete", id=bid, artifact=item)
    except Error:
        control("build-fail", id=bid, message="镜像登记失败，请核对版本与来源")
        raise
    print(f"构建 #{bid} 已登记版本 {result['version']}", flush=True)
    return result


def build_loop(slug):
    while True:
        sources = control("sources", slug=slug)
        if slug and not sources:
            raise Error("应用未绑定构建源或已有运行中的任务")
        for source in sources:
            try:
                result = build(source)
                if slug and not result:
                    print("分支提交未变化，跳过重复构建。可在页面手动申请重建。")
            except (Error, OSError, subprocess.SubprocessError) as exc:
                if slug:
                    raise
                print(source["slug"], str(exc), file=sys.stderr, flush=True)
        if slug:
            return
        time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    source = sub.add_parser("source", help="绑定受信任 Git 工作区")
    source.add_argument("slug")
    source.add_argument("directory", type=Path)
    source.add_argument("--branch", default="main")
    source.add_argument("--auto", action="store_true", help="允许自动构建新提交")
    source.add_argument("--local", action="store_true", help="只读取本地分支，不执行 fetch")
    sub.add_parser("build", help="检查指定分支一次并处理构建").add_argument("slug")
    sub.add_parser("watch-builds", help="持续处理队列，检查已开启自动构建的分支")
    sub.add_parser("fail-build", help="结束已中断的构建任务").add_argument("id", type=int)
    bind = sub.add_parser("bind")
    bind.add_argument("slug")
    bind.add_argument("environment", choices=ENVS)
    bind.add_argument("--context", default="", help="本机已配置的 SSH Docker Context")
    register = sub.add_parser("import")
    register.add_argument("slug")
    register.add_argument("version")
    register.add_argument("image")
    for cmd in ("deploy", "reconcile"):
        sub.add_parser(cmd).add_argument("id", type=int)
    sub.add_parser("watch")
    args = parser.parse_args()
    if args.command == "source":
        directory = git(args.directory.resolve(), "rev-parse", "--show-toplevel")
        git(directory, "check-ref-format", "refs/heads/" + args.branch)
        control("source", slug=args.slug, branch=args.branch, directory=directory,
                repository=origin(directory), local_only=args.local, auto_build=args.auto)
        print("已绑定分支", args.branch, "自动构建" if args.auto else "手动构建")
    elif args.command == "bind":
        project = Project(args.slug, args.environment, args.context)
        result = control("bind", slug=args.slug, environment=args.environment,
                         docker_context=args.context, config_hash=project.config_hash())
        print("已绑定环境", result["id"])
    elif args.command == "import":
        result = control("import", slug=args.slug, version=args.version, **metadata(args.image))
        print("已登记制品", result["id"])
    else:
        directory = ROOT / "logs"
        directory.mkdir(mode=0o700, exist_ok=True)
        building = args.command in ("build", "watch-builds", "fail-build")
        with (directory / ("build.lock" if building else "release.lock")).open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Error("此项目已有执行器运行") from None
            if args.command == "fail-build":
                control("build-fail", id=args.id, message="执行器已中断，由宿主机管理员结束任务")
            elif building:
                build_loop(getattr(args, "slug", None))
            elif args.command == "watch":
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
