from ipaddress import ip_address
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Environment = Literal["生产", "预发", "测试", "开发", "其他"]
Lifecycle = Literal["使用中", "维护中", "已下线"]
GroupName = Annotated[str, Field(min_length=1, max_length=48)]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def valid_text(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("包含无效字符")
        return value


class Group(Fields):
    group_name: GroupName

    @field_validator("group_name")
    @classmethod
    def valid_group(cls, value):
        if value == "全部资产":
            raise ValueError("分组名称不可用")
        return value


class Asset(Group):
    group_name: GroupName = "未分组"
    name: str = Field(min_length=1, max_length=96)
    ip: str = Field(max_length=45)
    environment: Environment
    lifecycle: Lifecycle = "使用中"
    service: str = Field(default="", max_length=96)
    owner: str = Field(default="", max_length=64)
    os: str = Field(default="", max_length=96)
    notes: str = Field(default="", max_length=500)

    @field_validator("ip")
    @classmethod
    def normalize_ip(cls, value):
        if "%" in value:
            raise ValueError("请填写 IPv4 或 IPv6 地址")
        return str(ip_address(value))


class EditAsset(Asset):
    version: int = Field(ge=1, le=2147483647)


class ImportFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=524288)
    confirm: bool = Field(default=False, strict=True)
