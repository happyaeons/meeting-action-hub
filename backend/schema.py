from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

DecisionState = Literal["decided", "under_discussion", "proposed", "rejected", "superseded"]
TaskState = Literal["review", "todo", "doing", "done"]
STATUSES = {"review": "待确认", "todo": "待开始", "doing": "进行中", "done": "已完成"}
DECISIONS = {
    "decided": "已决定",
    "under_discussion": "讨论中",
    "proposed": "提议",
    "rejected": "已否决",
    "superseded": "被替代",
}


class Record(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class MeetingInfo(Record):
    title: str = Field(min_length=1, max_length=120)
    date: str = ""
    start_time: str = Field(default="", pattern=r"^(?:([01]\d|2[0-3]):[0-5]\d)?$")
    end_time: str = Field(default="", pattern=r"^(?:([01]\d|2[0-3]):[0-5]\d)?$")
    kind: str = Field(default="其他", max_length=30)
    attendees: str = Field(default="", max_length=3000)
    project: str = Field(default="", max_length=100)

    @field_validator("date")
    @classmethod
    def check_date(cls, v):
        return date.fromisoformat(v).isoformat() if v else ""

    @model_validator(mode="after")
    def validate_slot(self):
        if self.start_time and not self.date:
            raise ValueError("设置时间时请同时填写会议日期")
        if self.end_time and (not self.start_time or self.end_time <= self.start_time):
            raise ValueError("结束时间须晚于当天的开始时间")
        return self


class Schedule(MeetingInfo):
    previous: str = Field(default="", pattern=r"^(?:[0-9a-f]{16})?$")

    @model_validator(mode="after")
    def require_slot(self):
        if not self.date or not self.start_time:
            raise ValueError("请填写会议日期和开始时间")
        return self


class Reschedule(MeetingInfo):
    version: int = Field(ge=1)


class Pin(Record):
    pinned: bool
    version: int = Field(ge=1)


class TurnInput(BaseModel):
    speaker: str = Field(default="", max_length=100)
    timestamp: str = Field(default="", max_length=40)
    text: str = Field(min_length=1, max_length=160000)
    source_sheet: str = Field(default="", max_length=80)
    source_row: int | None = None
    source_order: int | None = None


class Source(MeetingInfo):
    text: str = Field(min_length=1, max_length=160000)
    fresh: bool = False
    audio: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    engine: Literal["local", "deepagents"] = "local"
    model_id: str = Field(default="", max_length=128)

    schedule_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{16})?$")
    schedule_version: int | None = Field(default=None, ge=1)
    revision_of: str = Field(default="", pattern=r"^(?:[0-9a-f]{16})?$")
    revision_version: int | None = Field(default=None, ge=1)
    rows: list[TurnInput] | None = Field(default=None, min_length=1, max_length=2500)

    @model_validator(mode="after")
    def completing(self):
        if self.model_id and self.engine != "deepagents":
            raise ValueError("仅在使用模型分析时指定模型")
        if self.revision_of and (self.schedule_id or self.revision_version is None):
            raise ValueError("请指定需要校订的会议版本")
        if self.schedule_id and (not self.schedule_version or not self.start_time):
            raise ValueError("请确认原会议排期和开始时间")
        return self


class Fact(Record):
    title: str = Field(min_length=1, max_length=260)
    evidence: list[str] = Field(min_length=1)


class Topic(Fact):
    summary: str = Field(min_length=1, max_length=1000)


class Decision(Fact):
    status: DecisionState
    note: str = Field(default="", max_length=600)


class Action(Fact):
    owner: str = Field(default="", max_length=50)
    raw: str = Field(default="", max_length=80)
    commitment: str = Field(default="", max_length=50)
    candidate: str = Field(default="", max_length=50)
    note: str = Field(default="", max_length=600)


class Extraction(Record):
    summary: str = Field(min_length=1, max_length=1500)
    topics: list[Topic] = Field(min_length=1)
    decisions: list[Decision]
    actions: list[Action]
    # Transport metadata is never part of the model's structured output schema.
    _calls: list[dict] = PrivateAttr(default_factory=list)


class EditFact(Record):
    related_id: str | None = Field(default=None, pattern=r"^(?:[0-9a-f]{16})?$")
    version: int = Field(ge=1)
    evidence: list[str] | None = Field(default=None, min_length=1, max_length=100)
    excluded: bool | None = None
    exclusion_reason: str | None = Field(default=None, max_length=200)


class EditAction(EditFact):
    title: str | None = Field(default=None, min_length=1, max_length=260)
    owner: str | None = Field(default=None, max_length=50)
    due: str | None = None
    status: TaskState | None = None
    confirm: bool = False
    clear_commitment: bool = False
    due_manual: bool | None = None

    @field_validator("due")
    @classmethod
    def check_due(cls, v):
        return date.fromisoformat(v).isoformat() if v else v


class EditDecision(EditFact):
    action_id: str | None = Field(default=None, pattern=r"^(?:none|[0-9a-f]{16})?$")
    title: str | None = Field(default=None, min_length=1, max_length=260)
    status: DecisionState | None = None


class ManualDecision(Record):
    title: str = Field(min_length=1, max_length=260)
    status: DecisionState
    evidence: list[str] = Field(min_length=1, max_length=100)


class LinkPrevious(Record):
    previous: str = Field(pattern=r"^(?:[0-9a-f]{16})?$")
    version: int = Field(ge=1)


class ManualAction(Record):
    title: str = Field(min_length=1, max_length=260)
    owner: str = Field(default="", max_length=50)
    due: str = ""
    evidence: list[str] = Field(min_length=1, max_length=100)

    @field_validator("due")
    @classmethod
    def check_due(cls, v):
        return date.fromisoformat(v).isoformat() if v else ""
