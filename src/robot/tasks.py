"""Proposed scheduler contract. Only simulated receipts are issued."""
from datetime import datetime, timezone
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime
from src.settings import CATALOG

class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol: Literal["1.0"] = "1.0"
    request_id: UUID
    tour_id: str = Field(min_length=1,max_length=64)
    issued_at: AwareDatetime
    ttl_ms: int = Field(ge=100,le=30000,strict=True)
    map_version: str = Field(max_length=80)
    intent: Literal["navigate","start","pause","resume","end","narrate","action","stop"]
    target: str | None = Field(default=None,max_length=80)

def check(task, role):
    if role not in {"operator","admin"}:
        raise PermissionError("OPERATOR_REQUIRED")
    age = (datetime.now(timezone.utc)-task.issued_at).total_seconds()*1000
    if age < -1000 or age >= task.ttl_ms:
        raise TimeoutError("EXPIRED")
    if task.map_version != CATALOG["map_version"]:
        raise ValueError("STALE_MAP")
    allowed = {"navigate":CATALOG["points"].values(),"action":CATALOG["actions"].values(),
               "narrate":CATALOG["narrations"].keys()}
    if task.intent in allowed and task.target not in allowed[task.intent]:
        raise ValueError("UNKNOWN_TARGET")
    if task.intent not in allowed and task.target is not None:
        raise ValueError("UNEXPECTED_TARGET")

def parse(text):
    text = text.strip().replace(" ","").rstrip("。！")
    simple = {"开始导览":"start","暂停讲解":"pause","继续导览":"resume","结束导览":"end",
              "停止当前任务":"stop","停止":"stop"}
    if text in simple:
        return simple[text], None
    for prefix in ("前往","去"):
        if text.startswith(prefix) and text[len(prefix):] in CATALOG["points"]:
            return "navigate", CATALOG["points"][text[len(prefix):]]
    for prefix in ("播放讲解","播放","讲解"):
        if text.startswith(prefix) and text[len(prefix):] in CATALOG["narrations"]:
            return "narrate",text[len(prefix):]
    if text.removeprefix("请求") in CATALOG["actions"]:
        return "action",CATALOG["actions"][text.removeprefix("请求")]
    return "question",None
