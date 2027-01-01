from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]{2,31}$")
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize(cls, username: str) -> str:
        return username.lower()


class Setup(Credentials):
    code: SecretStr = Field(min_length=1, max_length=128)


class NewAccount(Credentials):
    role: Literal["admin", "viewer", "operator"]


class ChangeAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "viewer", "operator"]
    enabled: bool = Field(strict=True)


class ChangePassword(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    password: SecretStr = Field(min_length=12, max_length=128)
