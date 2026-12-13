"""Transactional persistence. Raw turns are immutable, edits are versioned."""

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    event,
    insert,
    inspect,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError

from .agents import analyze_model
from .dates import corrected_from, normalize
from .notes import analyze_local
from .providers import profile_for
from .schema import Source
from .transcripts import parse_text, read_excel, serialize, structured
from .usage import resolve_model
from .validate import accepted, placeholder, risks, source_warnings, validated

RULES = "2026.12.13.1"

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "demo.xlsx"
meta = MetaData()
meeting = Table(
    "meetings",
    meta,
    Column("id", String, primary_key=True),
    Column("digest", String, unique=True),
    Column("created", String),
    Column("title", String),
    Column("date", String),
    Column("attendees", Text),
    Column("kind", String),
    Column("text", Text),
    Column("audio", String),
    Column("engine", String),
    Column("model_usage", JSON),
    Column("topics", JSON),
    Column("summary", Text),
    Column("start_time", String, nullable=False, server_default=""),
    Column("end_time", String, nullable=False, server_default=""),
    Column("pinned_at", String, nullable=False, server_default=""),
    Column("deleted_at", String, nullable=False, server_default=""),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("family", String, nullable=False, server_default=""),
    Column("active", Integer, nullable=False, server_default="1"),
    Column("project", String, nullable=False, server_default=""),
    Column("previous", String, nullable=False, server_default=""),
    Column("rules", String, nullable=False, server_default=""),
    Column("sample", Integer, nullable=False, server_default="0"),
)
LIVE = (meeting.c.deleted_at == "") & (meeting.c.active == 1)
flags = Table("workspace_flags", meta, Column("key", String, primary_key=True))
utterance = Table(
    "utterances",
    meta,
    Column("meeting_id", ForeignKey("meetings.id"), primary_key=True),
    Column("sequence", Integer, primary_key=True),
    Column("data", JSON),
)
item = Table(
    "items",
    meta,
    Column("id", String, primary_key=True),
    Column("meeting_id", ForeignKey("meetings.id"), index=True),
    Column("category", String),
    Column("sequence", Integer),
    Column("data", JSON),
    Column("version", Integer),
)
log = Table(
    "review_logs",
    meta,
    Column("id", Integer, primary_key=True),
    Column("item_id", ForeignKey("items.id"), index=True),
    Column("created", String),
    Column("changes", JSON),
)


class Conflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sample_sources():
    if SAMPLE.exists():
        for b in read_excel(SAMPLE.read_bytes()):
            yield Source(**{k: b[k] for k in ("title", "date", "kind", "attendees", "text", "rows")})


def flatten(row):
    return {
        "reviewed": False,
        **row["data"],
        "id": row["id"],
        "meeting_id": row["meeting_id"],
        "version": row["version"],
    }


def fingerprint(source, rows):
    values = [
        source.engine,
        source.title,
        source.date,
        source.kind,
        source.audio,
        [{k: v for k, v in row.items() if not k.startswith("source_")} for row in rows],
    ]
    if source.model_id:
        values.append({"model_id": source.model_id})
    if source.attendees or source.project:
        values.extend([source.attendees, source.project])
    # Preserve digests produced before clock times were supported.
    if source.start_time:
        values += [source.start_time, source.end_time]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def check_meeting(c, mid, version=None, *, trashed=False):
    row = c.execute(select(meeting).where(meeting.c.id == mid)).mappings().first()
    if row is None or not row["active"] or bool(row["deleted_at"]) != trashed:
        raise LookupError("会议不存在或已移至回收站")
    if version is not None and row["version"] != version:
        raise Conflict("会议已被修改，请刷新后重试")
    return row


def previous_family(c, mid, current=""):
    if not mid:
        return ""
    parent = check_meeting(c, mid)
    if not parent["text"]:
        raise ValueError("上场会议尚无纪要")
    cursor = parent["family"]
    visited = {current}
    while cursor:
        if cursor in visited:
            raise ValueError("不能循环关联会议")
        visited.add(cursor)
        cursor = c.scalar(select(meeting.c.previous).where(meeting.c.family == cursor, meeting.c.active == 1))
    return parent["family"]


def evidence(c, mid, ids):
    by_id = {r["id"]: r for r in c.scalars(select(utterance.c.data).where(utterance.c.meeting_id == mid))}
    if not ids or set(ids) - by_id.keys():
        raise ValueError("请关联本场会议中的实际发言")
    return [by_id[i] for i in dict.fromkeys(ids)]


def validate_links(c, row, data, fields):
    """References are explicit and version-specific. Never guess a replacement item."""
    mid, category = row["meeting_id"], row["category"]
    if category == "decisions":
        if data["status"] != "decided":
            if fields.get("action_id"):
                raise ValueError("请先将决策标为已决定")
            if data.get("action_id"):
                data["action_id"] = ""
        elif fields.get("action_id") and fields["action_id"] != "none":
            action = c.scalar(
                select(item.c.data).where(
                    item.c.id == fields["action_id"], item.c.meeting_id == mid, item.c.category == "actions"
                )
            )
            if not action or action.get("excluded"):
                raise ValueError("请选择本场会议中有效的待办")
    target = fields.get("related_id")
    if not target:
        return
    origin = check_meeting(c, mid)
    visited = {row["id"]}
    while target:
        if target in visited:
            raise ValueError("不能循环关联同一事项")
        visited.add(target)
        ref = (
            c.execute(select(item).where(item.c.id == target, item.c.category == category)).mappings().first()
        )
        if not ref:
            raise ValueError("找不到对应事项")
        if target == fields["related_id"]:
            other = check_meeting(c, ref["meeting_id"])
            same_project = bool(origin["project"] and origin["project"] == other["project"])
            previous = origin["previous"] == other["family"] and not (origin["project"] and other["project"])
            if (
                ref["data"].get("excluded")
                or origin["family"] == other["family"]
                or origin["sample"] != other["sample"]
                or not (same_project or previous)
            ):
                raise ValueError("请关联同项目或已关联上场会议中的有效同类事项")
        target = ref["data"].get("related_id")


class Database:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            "sqlite:///" + str(path), connect_args={"check_same_thread": False, "timeout": 10}
        )

        @event.listens_for(self.engine, "connect")
        def configure(db, _):
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA journal_mode=WAL")

        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            meta.create_all(c)
            columns = {col["name"] for col in inspect(c).get_columns("meetings")}
            if "model_usage" not in columns:
                c.exec_driver_sql("ALTER TABLE meetings ADD COLUMN model_usage JSON")
            for key in (
                "start_time",
                "end_time",
                "pinned_at",
                "deleted_at",
                "version",
                "family",
                "project",
                "previous",
                "rules",
                "active",
                "sample",
            ):
                if key not in columns:
                    definition = (
                        "INTEGER NOT NULL DEFAULT 1"
                        if key in ("version", "active")
                        else "INTEGER NOT NULL DEFAULT 0"
                        if key == "sample"
                        else "TEXT NOT NULL DEFAULT ''"
                    )
                    c.exec_driver_sql(f"ALTER TABLE meetings ADD COLUMN {key} {definition}")
            if "family" not in columns:
                c.execute(update(meeting).values(family=meeting.c.id))
                if SAMPLE.exists():
                    try:
                        for src in sample_sources():
                            c.execute(
                                update(meeting)
                                .where(meeting.c.title == src.title, meeting.c.text == src.text)
                                .values(sample=1)
                            )
                    except Exception:
                        logging.getLogger("hub").warning("未能标注工作簿样例")

    def seed(self):
        with self.engine.connect() as c:
            if c.scalar(select(flags.c.key).where(flags.c.key == "seeded")):
                return
            existing = bool(c.scalar(select(meeting.c.id).limit(1)))
        if not existing:
            try:
                sources = list(sample_sources())
                if not sources:
                    return
                for s in sources:
                    rows = structured(s.rows)
                    validated(analyze_local(rows), rows, s.date)
                for s in sources:
                    self.create(s, sample=True)
            except Exception:
                logging.getLogger("hub").warning("样例未就绪，可正常导入其他会议。修复工作簿后可重试。")
                return
        with self.engine.begin() as c:
            c.execute(insert(flags).prefix_with("OR IGNORE").values(key="seeded"))

    def by_digest(self, digest, source=None, rows=None):
        with self.engine.connect() as c:
            family = c.scalar(select(meeting.c.family).where(meeting.c.digest == digest))
            # Older releases hashed neither attendees nor project. Match those
            # meetings without changing their stored digest or losing metadata.
            if not family and source and not source.project:
                previous = fingerprint(source.model_copy(update={"attendees": ""}), rows)
                family = c.scalar(
                    select(meeting.c.family).where(
                        meeting.c.digest == previous,
                        meeting.c.rules == "",
                        meeting.c.attendees == source.attendees,
                    )
                )
            if family:
                current = c.execute(
                    select(meeting.c.id, meeting.c.model_usage).where(meeting.c.family == family, LIVE)
                ).first()
                if current and source and source.model_id:
                    if (current.model_usage or {}).get(
                        "model_option", (current.model_usage or {}).get("requested_model")
                    ) != source.model_id:
                        return None
                return current.id if current else None

    def schedule(self, plan):
        mid = uuid.uuid4().hex[:16]
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            c.execute(
                insert(meeting).values(
                    id=mid,
                    family=mid,
                    previous=previous_family(c, plan.previous),
                    created=now(),
                    digest="plan-" + mid,
                    **plan.model_dump(exclude={"previous"}),
                    text="",
                    audio="",
                    engine="local",
                    topics=[],
                    summary="",
                )
            )
        return {"id": mid}

    def associate(self, mid, link):
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            current = check_meeting(c, mid, link.version)
            prev = previous_family(c, link.previous, current["family"])
            c.execute(
                update(meeting).where(meeting.c.id == mid).values(previous=prev, version=link.version + 1)
            )
        return {"id": mid}

    def activate(self, mid, target, version):
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            current = check_meeting(c, mid, version)
            match = (
                (meeting.c.id == target) & (meeting.c.family == current["family"]) & (meeting.c.active == 0)
            )
            if not c.scalar(select(meeting.c.id).where(match)):
                raise LookupError("版本不存在")
            c.execute(update(meeting).where(meeting.c.id == mid).values(active=0, version=version + 1))
            c.execute(
                update(meeting)
                .where(match)
                .values(
                    active=1,
                    version=meeting.c.version + 1,
                    pinned_at=current["pinned_at"],
                    previous=current["previous"],
                    project=current["project"],
                )
            )
        return {"id": target}

    def update_meeting(self, mid, patch):
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            old = check_meeting(c, mid, patch.version)
            values = {"version": old["version"] + 1}
            changed = 0
            if hasattr(patch, "pinned"):
                values["pinned_at"] = now() if patch.pinned else ""
            else:
                if not old["text"] and not patch.start_time:
                    raise ValueError("待开会议需要开始时间")
                values.update(patch.model_dump(exclude={"version"}))
                if old["text"]:
                    rows = c.scalars(
                        select(utterance.c.data)
                        .where(utterance.c.meeting_id == mid)
                        .order_by(utterance.c.sequence)
                    ).all()
                    source = Source(
                        **patch.model_dump(exclude={"version"}),
                        text=old["text"],
                        audio=old["audio"],
                        engine=old["engine"],
                        model_id=(old["model_usage"] or {}).get(
                            "model_option", (old["model_usage"] or {}).get("requested_model", "")
                        ),
                    )
                    digest = fingerprint(source, rows)
                    if any(
                        old[k] != values[k]
                        for k in ("title", "kind", "date", "start_time", "end_time", "project", "attendees")
                    ):
                        if c.scalar(
                            select(meeting.c.id).where(meeting.c.digest == digest, meeting.c.id != mid)
                        ):
                            digest += "-" + mid
                        values["digest"] = digest
                    if old["date"] != patch.date:
                        changed = self._adjust_deadlines(c, mid, patch.date, rows)
            c.execute(update(meeting).where(meeting.c.id == mid).values(**values))
        return dict(id=mid, version=values["version"], adjusted=changed)

    def _adjust_deadlines(self, c, mid, base, rows):
        # A title correction is independent of a hand-picked date.
        texts = {r["id"]: r["text"] for r in rows}
        tasks = (
            c.execute(select(item).where(item.c.meeting_id == mid, item.c.category == "actions"))
            .mappings()
            .all()
        )
        count = 0
        for row in tasks:
            a = row["data"]
            if a.get("due_manual") or not a.get("raw") or a["status"] in ("doing", "done"):
                continue
            if (
                "due_manual" not in a
                and a.get("reviewed")
                and any(
                    "due" in changes
                    for changes in c.scalars(select(log.c.changes).where(log.c.item_id == row["id"]))
                )
            ):
                continue
            due = normalize(a["raw"], base, " ".join(texts[e] for e in a["evidence"]))
            if due == a["due"]:
                continue
            new = dict(a, due=due)
            new["risks"] = risks(new)
            new["status"] = "review" if new["risks"] else "todo"
            changes = {k: [a[k], new[k]] for k in ("due", "status", "risks") if new[k] != a[k]}
            c.execute(update(item).where(item.c.id == row["id"]).values(data=new, version=row["version"] + 1))
            c.execute(insert(log).values(item_id=row["id"], created=now(), changes=changes))
            count += 1
        return count

    def trash(self):
        with self.engine.connect() as c:
            cols = [
                meeting.c[k]
                for k in ("id", "title", "kind", "date", "start_time", "end_time", "deleted_at", "version")
            ]
            return [
                dict(r)
                for r in c.execute(
                    select(*cols).where(meeting.c.deleted_at != "").order_by(meeting.c.deleted_at.desc())
                ).mappings()
            ]

    def remove(self, mid, version, *, restore=False, permanent=False):
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            row = check_meeting(c, mid, version, trashed=restore or permanent)
            if permanent:
                from .audio import audio_path

                family = meeting.c.family == row["family"]
                mids = select(meeting.c.id).where(family)
                keys = set(c.scalars(select(meeting.c.audio).where(family))) - {"", None}
                ids = select(item.c.id).where(item.c.meeting_id.in_(mids))
                c.execute(delete(log).where(log.c.item_id.in_(ids)))
                c.execute(delete(item).where(item.c.meeting_id.in_(mids)))
                c.execute(delete(utterance).where(utterance.c.meeting_id.in_(mids)))
                c.execute(delete(meeting).where(family))
                c.execute(update(meeting).where(meeting.c.previous == row["family"]).values(previous=""))
                for key in keys:
                    if c.scalar(select(meeting.c.id).where(meeting.c.audio == key).limit(1)):
                        continue
                    try:
                        audio_path(key).unlink(missing_ok=True)
                    except OSError as exc:
                        raise ValueError("本机录音副本无法移除，已保留会议") from exc
            else:
                if restore:
                    digest = row["digest"].removesuffix("-trash-" + mid)
                    if c.scalar(select(meeting.c.id).where(meeting.c.digest == digest, meeting.c.id != mid)):
                        digest += "-" + mid
                else:
                    digest = (row["digest"] or mid) + "-trash-" + mid
                c.execute(
                    update(meeting)
                    .where(meeting.c.id == mid)
                    .values(deleted_at="" if restore else now(), digest=digest, version=row["version"] + 1)
                )
        return dict(id=mid, version=row["version"] + 1)

    def create(self, source, stage=lambda _: None, sample=False):
        stage("parse")
        if source.engine == "deepagents":
            source = source.model_copy(update={"model_id": resolve_model(source.model_id)})
        rows = structured(source.rows) if source.rows else parse_text(source.text)
        if source.rows:
            source = source.model_copy(update={"text": serialize(rows)})
        if source.audio:
            from .audio import playback_path, retain

            if not playback_path(source.audio).is_file():
                raise ValueError("录音未找到，请重新导入")
        digest = fingerprint(source, rows)
        if source.revision_of:
            with self.engine.connect() as c:
                original = check_meeting(c, source.revision_of, source.revision_version)
                if not original["text"]:
                    raise ValueError("请先补录会议")
            digest += "-revision-" + uuid.uuid4().hex
        elif source.schedule_id:
            with self.engine.connect() as c:
                plan = check_meeting(c, source.schedule_id, source.schedule_version)
                if plan["text"]:
                    raise Conflict("此场会议已有纪要，不能重复补录")
        elif source.fresh:
            # Preserve the original and its review trail when explicitly rerunning an analysis.
            digest += "-" + uuid.uuid4().hex
        elif existing := self.by_digest(digest, source, rows):
            return dict(id=existing, existing=True)
        draft = (
            analyze_model(source, rows, stage)
            if source.engine == "deepagents"
            else analyze_local(rows, stage)
        )
        stage("validate")
        data = validated(draft, rows, source.date, model=source.engine == "deepagents")
        from .notes import segment, summarize

        if (
            source.engine == "local"
            or any("原话未充分" in d["note"] for d in data["decisions"])
            or any("模型推断缺少依据" in a["risks"] for a in data["actions"])
        ):
            data["topics"], data["summary"] = summarize(segment(rows), data["decisions"], data["actions"])
        data["actions"].extend(data.get("withdrawn", []))
        mid = source.schedule_id or uuid.uuid4().hex[:16]
        profile = profile_for(source.model_id) if source.model_id else None
        stage("save")
        try:
            with self.engine.begin() as c:
                c.exec_driver_sql("BEGIN IMMEDIATE")
                if source.audio and not playback_path(source.audio).is_file():
                    raise ValueError("录音已被移除，请重新上传")
                values = dict(
                    digest=digest,
                    **source.model_dump(
                        exclude={
                            "fresh",
                            "model_id",
                            "schedule_id",
                            "schedule_version",
                            "revision_of",
                            "revision_version",
                            "rows",
                        }
                    ),
                    rules=RULES,
                    model_usage=(
                        {
                            "requested_model": profile.model,
                            "model_option": source.model_id,
                            "provider": profile.provider,
                            "calls": draft._calls,
                        }
                        if profile
                        else None
                    ),
                    sample=int(sample),
                    summary=data["summary"],
                    topics=data["topics"],
                )
                if source.schedule_id:
                    plan = check_meeting(c, mid, source.schedule_version)
                    if plan["text"]:
                        raise Conflict("此场会议已有纪要，不能重复补录")
                    if c.scalar(select(meeting.c.id).where(meeting.c.digest == digest)):
                        values["digest"] += "-" + mid
                    c.execute(
                        update(meeting)
                        .where(meeting.c.id == mid)
                        .values(**values, version=plan["version"] + 1)
                    )
                else:
                    values["family"] = mid
                    if source.revision_of:
                        original = check_meeting(c, source.revision_of, source.revision_version)
                        c.execute(
                            update(meeting)
                            .where(meeting.c.id == original["id"])
                            .values(active=0, version=original["version"] + 1)
                        )
                        for k in ("family", "previous", "pinned_at", "sample"):
                            values[k] = original[k]
                    elif c.scalar(
                        select(meeting.c.id).where(meeting.c.digest == digest, meeting.c.active == 0)
                    ):
                        values["digest"] += "-" + mid
                    c.execute(insert(meeting).values(id=mid, created=now(), **values))
                c.execute(
                    insert(utterance), [dict(meeting_id=mid, sequence=r["sequence"], data=r) for r in rows]
                )
                for cat in ("actions", "decisions"):
                    for seq, entry in enumerate(data[cat]):
                        c.execute(
                            insert(item).values(
                                id=uuid.uuid4().hex[:16],
                                meeting_id=mid,
                                category=cat,
                                sequence=seq,
                                data=entry,
                                version=1,
                            )
                        )
                if source.audio:
                    retain(source.audio)
        except IntegrityError:
            if not source.schedule_id and (existing := self.by_digest(digest, source, rows)):
                return dict(id=existing, existing=True)
            raise
        return dict(id=mid, existing=False)

    def meetings(self, mid=None):
        with self.engine.connect() as c:
            active = LIVE
            if mid:
                live_families = select(meeting.c.family).where(LIVE)
                active = (meeting.c.deleted_at == "") & meeting.c.family.in_(live_families)
            versions = {}
            for v in c.execute(
                select(
                    meeting.c.family,
                    meeting.c.id,
                    meeting.c.created,
                    meeting.c.title,
                    meeting.c.rules,
                    meeting.c.active,
                )
                .where(meeting.c.deleted_at == "")
                .order_by(meeting.c.created.desc())
            ).mappings():
                versions.setdefault(v["family"], []).append(dict(v))
            q = (
                select(meeting)
                .where(active)
                .order_by(meeting.c.pinned_at.desc(), meeting.c.created.desc(), meeting.c.id)
            )
            turns = select(utterance).join(meeting).where(active).order_by(utterance.c.sequence)
            entries = select(item).join(meeting).where(active).order_by(item.c.sequence)
            if mid:
                q = q.where(meeting.c.id == mid)
                turns = turns.where(utterance.c.meeting_id == mid)
                entries = entries.where(item.c.meeting_id == mid)
            result = {}
            for row in c.execute(q).mappings():
                m = dict(row)
                m["planned"] = not m.pop("text")
                m["pinned"] = bool(m["pinned_at"])
                m["versions"] = versions.get(m["family"], [])
                m["legacy"] = not m["planned"] and m["rules"] != RULES
                del m["digest"], m["deleted_at"]
                result[m["id"]] = dict(**m, rows=[], decisions=[], actions=[])
            for row in c.execute(turns).mappings():
                if row["meeting_id"] in result:
                    result[row["meeting_id"]]["rows"].append(row["data"])
            for row in c.execute(entries).mappings():
                if row["meeting_id"] in result:
                    result[row["meeting_id"]][row["category"]].append(flatten(row))
            for m in result.values():
                m["excluded"] = [a for a in m["actions"] if a.get("excluded")]
                m["actions"] = [a for a in m["actions"] if not a.get("excluded")]
                m["excluded_decisions"] = [d for d in m["decisions"] if d.get("excluded")]
                m["decisions"] = [d for d in m["decisions"] if not d.get("excluded")]
                if any(
                    t["version"] > 1 or t.get("reviewed")
                    for t in m["actions"] + m["decisions"] + m["excluded"] + m["excluded_decisions"]
                ):
                    from .notes import segment, summarize

                    m["topics"], m["summary"] = summarize(segment(m["rows"]), m["decisions"], m["actions"])
            return list(result.values())

    def history(self, iid):
        with self.engine.connect() as c:
            return [
                dict(r)
                for r in c.execute(
                    select(log)
                    .select_from(log.join(item).join(meeting))
                    .where(log.c.item_id == iid, LIVE)
                    .order_by(log.c.id.desc())
                ).mappings()
            ]

    def manual_action(self, mid, patch, category="actions"):
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            check_meeting(c, mid)
            refs = evidence(c, mid, patch.evidence)
            data = dict(**patch.model_dump(), reviewed=True, note="人工补录")
            data["evidence"] = [r["id"] for r in refs]
            if category == "actions":
                if patch.owner and placeholder(patch.owner):
                    raise ValueError("请填写具体姓名，暂未确定时留空")
                data.update(
                    candidate="",
                    raw="",
                    commitment="",
                    warnings=source_warnings(refs),
                    due_manual=bool(patch.due),
                    time_kind="人工指定" if patch.due else "时间待定",
                )
                data["risks"] = risks(data)
                if source_warnings(refs):
                    data["reviewed"] = False
                data["status"] = "review" if data["risks"] else "todo"
            for prior in c.scalars(
                select(item.c.data).where(item.c.meeting_id == mid, item.c.category == category)
            ):
                if (
                    not prior.get("excluded")
                    and all(prior.get(k) == data.get(k) for k in ("title", "owner", "due"))
                    and set(prior["evidence"]) == set(data["evidence"])
                ):
                    raise Conflict("同一条原话已关联相同内容，请直接编辑已有记录")
            iid = uuid.uuid4().hex[:16]
            seq = c.execute(
                select(item.c.sequence).where(item.c.meeting_id == mid).order_by(item.c.sequence.desc())
            ).scalar()
            c.execute(
                insert(item).values(
                    id=iid, meeting_id=mid, category=category, sequence=(seq or 0) + 1, data=data, version=1
                )
            )
            c.execute(
                insert(log).values(
                    item_id=iid,
                    created=now(),
                    changes={
                        k: ["", data[k]] for k in ("title", "owner", "due", "status", "evidence") if k in data
                    },
                )
            )
            return dict(id=iid)

    def edit(self, iid, category, patch):
        with self.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            row = (
                c.execute(
                    select(item).join(meeting).where(item.c.id == iid, item.c.category == category, LIVE)
                )
                .mappings()
                .first()
            )
            if not row:
                raise LookupError("未找到对应记录")
            old = row["data"]
            if patch.version != row["version"]:
                raise Conflict("内容已有更新，请核对最新版本")
            fields = patch.model_dump(exclude_none=True, exclude={"version", "confirm", "clear_commitment"})
            data = {**old, **fields}
            validate_links(c, row, data, fields)
            refs = evidence(c, row["meeting_id"], data["evidence"])
            data["evidence"] = [r["id"] for r in refs]
            if patch.excluded:
                data["exclusion_reason"] = patch.exclusion_reason or "人工移出"
            elif patch.excluded is False:
                data["exclusion_reason"] = ""
            if category == "actions":
                if data["owner"] and placeholder(data["owner"]):
                    raise ValueError("请填写具体姓名，暂未确定时留空")
                if patch.due_manual is False and old.get("due_manual"):
                    raise ValueError("原期限已人工指定，请手动选择日期")
                if "due" in fields and fields["due"] != old["due"]:
                    data["due_manual"] = True
                if data.get("due_manual"):
                    data["time_kind"] = "人工指定" if data["due"] else "时间待定"
                if (
                    patch.clear_commitment
                    or (data["owner"] and data["commitment"] != data["owner"])
                    or not any(r["speaker"] == data["commitment"] and accepted(r["text"]) for r in refs)
                ):
                    data["commitment"] = ""
                if data["owner"]:
                    data["candidate"] = ""
                if data["evidence"] != old["evidence"]:
                    data["reviewed"] = False
                    joined = " ".join(r["text"] for r in refs)
                    data["corrected_from"] = corrected_from(
                        "。".join(r["text"] for r in sorted(refs, key=lambda r: r["sequence"])), data["raw"]
                    )
                    if data["raw"] and data["raw"] not in joined:
                        data["raw"] = ""
                        if not data.get("due_manual"):
                            data["due"] = ""
                            data["time_kind"] = "时间待定"
                    if not any(data["candidate"] in (r["speaker"] + r["text"]) for r in refs):
                        data["candidate"] = ""
                data["warnings"] = [
                    w for w in old.get("warnings", []) if not w.startswith("来源")
                ] + source_warnings(refs)
                if (
                    data["owner"]
                    and not data["commitment"]
                    and (patch.clear_commitment or data["owner"] != old["owner"])
                ):
                    data["warnings"].append("待确认接单")
                    data["reviewed"] = False
                if old.get("cancelled") and patch.excluded is False:
                    data.update(cancelled=False, note="会中取消，人工恢复", reviewed=False)
                    data["warnings"].append("已恢复，请确认是否执行")
                    for change in c.execute(
                        select(item).where(
                            item.c.meeting_id == row["meeting_id"], item.c.category == "decisions"
                        )
                    ).mappings():
                        d = change["data"]
                        if d["title"].startswith("已取消「") and set(d["evidence"]) == set(old["evidence"]):
                            c.execute(
                                update(item)
                                .where(item.c.id == change["id"])
                                .values(
                                    version=change["version"] + 1,
                                    data={**d, "status": "superseded", "note": "事项已由人工恢复"},
                                )
                            )
                            c.execute(
                                insert(log).values(
                                    item_id=change["id"],
                                    created=now(),
                                    changes={"status": [d["status"], "superseded"]},
                                )
                            )
                if patch.confirm:
                    data["reviewed"] = not source_warnings(refs)
                if source_warnings(refs):
                    data["reviewed"] = False
                data["risks"] = risks(data)
                if data["risks"]:
                    if (
                        fields.get("status") not in (None, "review")
                        and fields.get("status") != old["status"]
                        and not (patch.confirm and fields["status"] == "todo")
                    ):
                        raise ValueError("请先补全负责人和明确截止日，并确认待核实信息")
                    data["status"] = "review"
                elif old["status"] == "review" and patch.confirm and not patch.status:
                    data["status"] = "todo"
            else:
                data["reviewed"] = True
            changes = {k: [old.get(k), v] for k, v in data.items() if old.get(k) != v}
            if changes:
                count = c.execute(
                    update(item)
                    .where(item.c.id == iid, item.c.version == patch.version)
                    .values(data=data, version=patch.version + 1)
                ).rowcount
                if count != 1:
                    raise Conflict("记录已更改，请刷新后重试")
                c.execute(insert(log).values(item_id=iid, created=now(), changes=changes))
            return flatten({**row, "data": data, "version": row["version"] + int(bool(changes))})
