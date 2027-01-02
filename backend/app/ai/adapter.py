"""Bounded JSON-only model requests. No tools, host identifiers or free-form user input."""
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import json
import os
import re
from time import monotonic
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

Text = Annotated[str, Field(min_length=1, max_length=360)]
MAX_BYTES = 65536
TIMEOUT = 8


class ModelOutput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class Cause(ModelOutput):
    reason: Text
    evidence: list[Text] = Field(min_length=1, max_length=5)


class Analysis(ModelOutput):
    summary: Text
    possible_causes: list[Cause] = Field(max_length=4)
    suggested_checks: list[Text] = Field(max_length=6)
    missing_information: list[Text] = Field(max_length=6)


@dataclass(frozen=True)
class Settings:
    endpoint: str
    model: str
    token: str = field(repr=False)


def settings():
    if os.getenv("AI_ENABLED") != "1":
        return None
    endpoint = os.getenv("AI_ENDPOINT", "").strip()
    model = os.getenv("AI_MODEL", "").strip()
    token = os.getenv("AI_API_KEY", "").strip()
    try:
        url = urlsplit(endpoint)
        if not url.hostname or url.username is not None or url.query or url.fragment or url.port == 0:
            return None
    except ValueError:
        return None
    if url.scheme != "https" and not (
        url.scheme == "http" and os.getenv("AI_ALLOW_HTTP") == "1" and not token
    ):
        return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,127}", model):
        return None
    if token and not re.fullmatch(r"[!-~]{1,4096}", token):
        return None
    return Settings(endpoint, model, token)


class InvalidResponse(Exception):
    pass


PROMPT = (
    "你是运维分析助手。只根据输入的脱敏事实给出中文只读排查建议。禁止输出命令、链接或执行操作。"
    "只输出一个 JSON 对象，包含 summary 字符串，possible_causes 数组，suggested_checks 和 "
    "missing_information 两个字符串数组。每条原因包含 reason 和 evidence。"
    "evidence 是输入中支持该判断的事实键名数组，例如 [\"observation\",\"cpu\"]。"
    "证据不足时 possible_causes 用空数组，不臆测进程、变更或业务。"
    "每段最多 360 字，最多 4 条原因、6 项检查、6 条缺失信息。"
)


def parse(payload, facts):
    try:
        body = json.loads(payload)
        content = body["choices"][0]["message"]["content"]
        result = Analysis.model_validate_json(content)
        for cause in result.possible_causes:
            cause.evidence = [facts[key] for key in dict.fromkeys(cause.evidence)]
        return result.model_dump()
    except (ValueError, TypeError, IndexError, KeyError, RecursionError):
        raise InvalidResponse from None


def analyze(config, facts):
    url = urlsplit(config.endpoint)
    connection = HTTPSConnection if url.scheme == "https" else HTTPConnection
    client = connection(url.hostname, url.port, timeout=TIMEOUT)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if config.token:
        headers["Authorization"] = "Bearer " + config.token
    data = json.dumps({"model": config.model, "stream": False, "messages": [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
    ]}).encode()
    deadline = monotonic() + TIMEOUT
    try:
        client.request("POST", url.path or "/", body=data, headers=headers)
        response = client.getresponse()
        if response.status != 200:
            raise InvalidResponse
        buf = bytearray()
        while len(buf) <= MAX_BYTES:
            if monotonic() >= deadline:
                raise TimeoutError
            chunk = response.read1(min(8192, MAX_BYTES+1-len(buf)))
            if not chunk:
                return parse(bytes(buf), facts)
            buf.extend(chunk)
        raise InvalidResponse
    except (HTTPException, ValueError, UnicodeError):
        raise InvalidResponse from None
    finally:
        client.close()
