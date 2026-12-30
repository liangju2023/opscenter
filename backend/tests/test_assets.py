import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.assets import import_assets
from app.core.security import COOKIE
from app.db.connection import transaction
from app.main import app
from app.schemas.assets import Asset, ImportFile
from app.services.inventory import parse_csv


HEADER = "资产名称,IP 地址,环境,分组,所属服务,负责人,操作系统,状态,备注\r\n"
ROW = 'web-01,2001:db8::001,测试,,订单中心,运维组,,,"北区,机柜 3"\r\n'


class InventoryTests(unittest.TestCase):
    def test_csv_normalization_and_defaults(self):
        rows, errors = parse_csv("\ufeff" + HEADER + ROW)
        self.assertEqual(errors, [])
        line, asset = rows[0]
        self.assertEqual(line, 2)
        self.assertEqual(asset.ip, "2001:db8::1")
        self.assertEqual(asset.notes, "北区,机柜 3")
        self.assertEqual(asset.group_name, "未分组")
        self.assertEqual(asset.lifecycle, "使用中")

    def test_duplicates_within_environment_only(self):
        rows, errors = parse_csv(HEADER + ROW + ROW.upper() + ROW.replace("测试", "生产"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(errors), 1)
        self.assertIn("第 3 行", errors[0])

    def test_invalid_headers_empty_file_and_size_limits(self):
        for content in ("", HEADER, "资产名称,密码\nsample,value", HEADER + ROW * 501, "a"*524289):
            with self.subTest(size=len(content)), self.assertRaises(HTTPException):
                parse_csv(content)

    def test_schema_rejects_non_ip_addresses_and_unknown_fields(self):
        base = {"name": "web-01", "ip": "192.0.2.2", "environment": "生产"}
        for change in ({"ip":"host.local"}, {"password":"no"}, {"environment":"invalid"},
                       {"name":"   "}, {"group_name":"全部资产"}, {"ip":"192.0.2.2/24"}):
            with self.assertRaises(ValidationError):
                Asset.model_validate({**base, **change})

    @patch("app.api.v1.assets.add_asset")
    def test_preview_and_validation_never_insert(self, insert):
        db = MagicMock()
        fetch = db.execute.return_value.fetchall
        fetch.return_value = []
        admin = {"id": 1}
        preview = import_assets(ImportFile(content=HEADER + ROW), db, admin)
        self.assertEqual(preview["count"], 1)
        self.assertFalse(preview["imported"])
        invalid = ImportFile(content=HEADER + ROW + "bad,invalid,生产,,,,,,", confirm=True)
        res = import_assets(invalid, db, admin)
        self.assertIn("第 3 行", res["errors"][0])
        fetch.return_value = [{"key": "web-01", "environment": "测试"}]
        conflict = import_assets(ImportFile(content=HEADER + ROW, confirm=True), db, admin)
        self.assertFalse(conflict["imported"])
        insert.assert_not_called()


class InventoryAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_anonymous_and_read_only(self):
        db = MagicMock()
        app.dependency_overrides[transaction] = lambda: db
        self.addCleanup(app.dependency_overrides.pop, transaction)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/v1/") as client:
            self.assertEqual((await client.get("assets")).status_code, 401)
            client.cookies.set(COOKIE, "test")
            db.execute.return_value.fetchone.return_value = {"id": 1, "role": "viewer"}
            entry = {"name": "web-01", "ip": "192.0.2.1", "environment": "生产"}
            for method, url, payload in [
                ("POST", "assets", entry),
                ("PUT", "assets/1", {**entry, "version": 1}),
                ("POST", "assets/groups", {"group_name": "核心"}),
                ("POST", "assets/import", {"content": HEADER + ROW, "confirm": True}),
            ]:
                response = await client.request(method, url, json=payload, headers={"X-OpsCenter":"1"})
                self.assertEqual(response.status_code, 403)
