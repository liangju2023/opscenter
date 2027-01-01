"""Local operator CLI for pairing an asset with a write-only metrics reporter."""
import argparse
import re
import sys

from app.core.security import digest
from app.db.connection import connect
from app.services.alerts import retire


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("bind", "revoke"))
    parser.add_argument("asset_id", type=int)
    args = parser.parse_args()
    if args.action == "bind":
        if sys.stdin.isatty():
            raise SystemExit("请从本地凭据文件重定向输入")
        token = sys.stdin.read(128).strip()
        if not re.fullmatch("[0-9a-f]{64}", token):
            raise SystemExit("采集凭据格式有误")
    with connect() as db:
        asset = db.execute("SELECT name,lifecycle FROM assets WHERE id=%s FOR UPDATE",
                           (args.asset_id,)).fetchone()
        if not asset:
            raise SystemExit("资产不存在")
        if args.action == "revoke":
            db.execute("DELETE FROM metric_sources WHERE asset_id=%s", (args.asset_id,))
            retire(db, args.asset_id, "已撤销采集凭据")
            print("已撤销采集授权", args.asset_id)
            return
        if asset["lifecycle"] == "已下线":
            raise SystemExit("已下线资产不能绑定采集器")
        existing = db.execute("SELECT asset_id,token_digest FROM metric_sources WHERE asset_id=%s OR token_digest=%s",
                              (args.asset_id, digest(token))).fetchall()
        if not existing:
            db.execute("INSERT INTO metric_sources(asset_id,token_digest) VALUES (%s,%s)",
                       (args.asset_id, digest(token)))
        elif existing != [{"asset_id": args.asset_id, "token_digest": digest(token)}]:
            raise SystemExit("采集器或资产已有其他绑定，未覆盖。请先核对资产编号和本机凭据")
        print("采集器已绑定", args.asset_id, asset["name"])


if __name__ == "__main__":
    main()
