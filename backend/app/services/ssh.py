"""Single-asset SSH operations. No destination or login key comes from the socket."""
import asyncio
import base64
import os
from ipaddress import ip_address

import asyncssh
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException


def vault() -> Fernet:
    try:
        raw = bytes.fromhex(os.environ.get("SSH_MASTER_KEY", ""))
        return Fernet(base64.urlsafe_b64encode(raw))
    except ValueError:
        raise HTTPException(503, "SSH 主密钥未配置或格式有误，请检查部署配置") from None


def create_identity(asset_id: int):
    key = asyncssh.generate_private_key("ssh-ed25519")
    private = key.export_private_key("openssh")
    public = key.export_public_key().decode().strip() + f" opscenter-{asset_id}"
    return public, vault().encrypt(str(asset_id).encode() + b":" + private)


def login_key(profile):
    try:
        raw = vault().decrypt(profile["sealed_key"])
        binding, private = raw.split(b":", 1)
        if binding != str(profile["asset_id"]).encode():
            raise InvalidToken
        return asyncssh.import_private_key(private)
    except (InvalidToken, ValueError, asyncssh.KeyImportError):
        raise HTTPException(503, "无法解密登录密钥，请确认已恢复原 SSH 主密钥") from None


def server_key(value: str):
    try:
        if not value.startswith("ssh-ed25519 ") or "\n" in value or "\r" in value:
            raise ValueError
        key = asyncssh.import_public_key(value)
        if key.get_algorithm() != "ssh-ed25519":
            raise ValueError
        key.set_comment(None)
        return key
    except (ValueError, asyncssh.KeyImportError):
        raise HTTPException(422, "请粘贴服务器的单行 Ed25519 主机公钥，不能使用私钥或指纹") from None


def check_target(asset):
    if asset["lifecycle"] == "已下线":
        raise HTTPException(409, "已下线资产不可连接")
    ip = ip_address(asset["ip"])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_multicast or ip.is_link_local or ip.is_unspecified or ip.is_reserved:
        raise HTTPException(400, "该地址不支持远程连接")


def connection(profile):
    check_target(profile)
    if str(profile["ip"]) != str(profile["address"]):
        raise HTTPException(409, "资产地址已变更，请重新核对主机公钥并保存配置")
    trusted = server_key(profile["host_key"])
    return asyncssh.connect(
        str(profile["ip"]), port=profile["port"], username=profile["username"],
        config=None, known_hosts=([trusted], [], []), server_host_key_algs=["ssh-ed25519"],
        client_keys=[login_key(profile)], agent_path=None, preferred_auth="publickey",
        password_auth=False, kbdint_auth=False, agent_forwarding=False, x11_forwarding=False,
        connect_timeout=8, login_timeout=8, keepalive_interval=20, keepalive_count_max=2,
    )


def failure(exc):
    if isinstance(exc, HTTPException):
        return exc.detail
    if isinstance(exc, asyncssh.HostKeyNotVerifiable):
        return "服务器身份不匹配，已阻止连接。请通过可信控制台核对主机公钥"
    if isinstance(exc, asyncssh.PermissionDenied):
        return "服务器拒绝登录，请核对用户名和公钥授权"
    if isinstance(exc, asyncio.TimeoutError):
        return "连接超时，请检查网络与端口"
    if isinstance(exc, asyncssh.ChannelOpenError):
        return "远端未允许打开终端"
    return "SSH 连接失败，请检查服务、端口与主机密钥类型"
