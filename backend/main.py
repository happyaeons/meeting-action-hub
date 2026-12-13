from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread
from urllib.parse import quote

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import audio, speech
from .access import HostedAccess
from .agents import configured
from .chat import ChatRequest, answer_meeting
from .export import actions_csv, markdown
from .providers import check_connection, describe_profiles, diagnostic
from .schema import (
    EditAction,
    EditDecision,
    LinkPrevious,
    ManualAction,
    ManualDecision,
    Pin,
    Reschedule,
    Schedule,
    Source,
)
from .storage import ROOT, RULES, SAMPLE, Conflict, Database
from .transcripts import MAX_BYTES, ExcelMapping, excel_columns, parse_text, read_file
from .usage import model_options, resolve_model

DIST = Path(os.getenv("HUB_DIST", ROOT / "web" / "dist"))
DEMO_AUDIO = ROOT / "data" / "双人会议_合成示例.mp3"
DB = Path(os.getenv("HUB_DB", ROOT / ".runtime" / "meetings.sqlite3"))
db = Database(DB)
logger = logging.getLogger("hub")


@asynccontextmanager
async def lifespan(app):
    audio.expire_drafts()
    if os.getenv("HUB_SEED", "1") != "0":
        db.seed()
    yield
    db.engine.dispose()


app = FastAPI(title="会后行动台", lifespan=lifespan)
allowed_hosts = ["127.0.0.1", "localhost", "testserver", "[::1]"]
allowed_hosts.extend(host.strip() for host in os.getenv("HUB_ALLOWED_HOSTS", "").split(",") if host.strip())
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
if os.getenv("HUB_HOSTED") == "1":
    app.add_middleware(
        HostedAccess,
        username=os.getenv("HUB_AUTH_USER", ""),
        password=os.getenv("HUB_AUTH_PASSWORD", ""),
        origin=os.getenv("HUB_PUBLIC_ORIGIN", ""),
    )
api = APIRouter(prefix="/api/v1")
TEXT_ONLY = os.getenv("HUB_TEXT_ONLY") == "1"


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    first = exc.errors()[0]
    field = str(first["loc"][-1])
    return JSONResponse(
        {
            "detail": {
                "date": "请填写有效的会议日期",
                "title": "标题不能为空或过长",
                "due": "请检查截止日期",
                "start_time": "开始时间格式应为小时和分钟",
                "end_time": "结束时间格式应为小时和分钟",
                "version": "请刷新页面并重试",
                "body": str(first.get("ctx", {}).get("error", "请检查会议时间")),
                "text": "请填写转写内容，最多 16 万个字符",
            }.get(field, "提交内容有误，请核对后重试")
        },
        status_code=422,
    )


@app.exception_handler(ValueError)
async def bad_request(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409 if isinstance(exc, Conflict) else 400)


@app.exception_handler(LookupError)
async def absent(request, exc):
    return JSONResponse({"detail": "没有找到这条记录"}, status_code=404)


@app.get("/healthz", include_in_schema=False)
def liveness():
    return Response("ok", media_type="text/plain")


@api.get("/health")
def health():
    models = model_options()
    return dict(
        audio=not TEXT_ONLY and audio.ready(),
        sample_workbook=SAMPLE.is_file(),
        sample_audio=not TEXT_ONLY and DEMO_AUDIO.is_file(),
        deepagents=bool(models),
        models=models,
        profiles=describe_profiles(),
        text_only=TEXT_ONLY,
        status="ok",
        rules=RULES,
    )


@api.post("/models/check")
def probe_model(body: dict):
    selected = body.get("model_id")
    if not isinstance(selected, str) or not selected:
        raise HTTPException(422, "请选择已配置的模型")
    return check_connection(selected)


@api.post("/preview")
def preview(body: dict):
    return parse_text(body.get("text", ""))


@api.post("/import")
def upload(file: UploadFile = File(), mapping: str = Form("", max_length=1024)):
    try:
        columns = ExcelMapping.model_validate_json(mapping) if mapping else None
    except ValueError:
        raise HTTPException(422, "请选择有效的正文列，且各字段不能使用同一列") from None
    return read_file(file.filename or "", file.file.read(MAX_BYTES + 1), columns)


@api.post("/import/columns")
def columns(
    file: UploadFile = File(), sheet: str = Form("", max_length=80), header: int = Form(1, ge=1, le=500)
):
    return excel_columns(file.file.read(MAX_BYTES + 1), sheet, header)


def stream(work):
    """Only progress events, source transcript and final results cross the wire."""
    events = asyncio.Queue()
    closed = Event()

    def run(loop):
        def emit(value):
            if closed.is_set():
                raise InterruptedError
            loop.call_soon_threadsafe(
                events.put_nowait, {"stage": value} if isinstance(value, str) else value
            )

        try:
            emit(dict(stage="complete", result=work(emit)))
        except InterruptedError:
            return
        except ValueError as exc:
            emit(
                dict(
                    stage="error",
                    message=str(exc)
                    if type(exc) is ValueError or isinstance(exc, Conflict)
                    else "无法验证分析结果，请检查原文或切换本地分析",
                )
            )
        except LookupError:
            emit(dict(stage="error", message="关联的会议已移除，请先去回收站恢复"))
        except Exception as exc:
            logger.warning("Operation failed: %s", type(exc).__name__)
            emit(dict(stage="error", message="处理失败。请检查音频、模型服务或网络，原文可保留重试。"))
        finally:
            if not closed.is_set():
                loop.call_soon_threadsafe(events.put_nowait, None)

    async def send():
        Thread(target=run, args=(asyncio.get_running_loop(),), daemon=True).start()
        try:
            while (message := await events.get()) is not None:
                yield json.dumps(message, ensure_ascii=False) + "\n"
        finally:
            closed.set()

    return StreamingResponse(
        send(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@api.get("/sample.xlsx")
def sample_workbook():
    if not SAMPLE.is_file():
        raise HTTPException(404, "没有找到合成示例")
    return FileResponse(SAMPLE, filename="demo.xlsx")


@api.get("/sample.mp3")
def sample_audio():
    if TEXT_ONLY or not DEMO_AUDIO.is_file():
        raise HTTPException(404, "没有找到合成示例")
    return FileResponse(DEMO_AUDIO, media_type="audio/mpeg")


@api.post("/transcribe")
def transcribe(file: UploadFile = File(), speakers: int = Form(0, ge=0, le=20)):
    if TEXT_ONLY:
        raise HTTPException(404, "此部署仅支持文字和文件转写")
    if file.size and file.size > audio.MAX_UPLOAD:
        raise ValueError("文件超过 256 MB，请压缩或拆分后重试")

    def process(emit):
        audio.expire_drafts()
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "input"
            with src.open("wb") as target:
                while chunk := file.file.read(1024 * 1024):
                    if target.tell() + len(chunk) > audio.MAX_UPLOAD:
                        raise ValueError("文件超过 256 MB")
                    target.write(chunk)
            return speech.transcribe(src, speakers, emit)

    return stream(process)


@api.get("/audio/{key}")
def recording(key: str):
    path = audio.playback_path(key)
    if not path.is_file():
        raise HTTPException(404, "未找到录音")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, no-store"})


@api.get("/meetings")
def all_meetings():
    return db.meetings()


@api.post("/meetings")
def analyze(source: Source):
    return stream(lambda emit: db.create(source, emit))


@api.post("/schedules")
def schedule(appointment: Schedule):
    return db.schedule(appointment)


@api.post("/meetings/{mid}/chat")
def meeting_chat(mid: str, chat: ChatRequest):
    meeting = next(iter(db.meetings(mid)), None)
    if not meeting or meeting["planned"] or not meeting["rows"]:
        raise HTTPException(404, "未找到有转写的会议")
    if not chat.question.strip():
        raise HTTPException(422, "请输入问题")
    if not configured():
        raise HTTPException(503, "请先在后端配置 AI 模型（LLM_MODEL 和 OPENAI_API_KEY）")
    selected = resolve_model(chat.model_id)
    try:
        return answer_meeting(meeting, chat, selected)
    except Exception as exc:
        logger.warning("Meeting chat failed: %s", type(exc).__name__)
        raise HTTPException(502, diagnostic(exc, "会议问答失败，请检查模型配置或稍后重试")) from None


@api.patch("/meetings/{mid}")
def reschedule(mid: str, patch: Reschedule):
    return db.update_meeting(mid, patch)


@api.patch("/meetings/{mid}/pin")
def pin(mid: str, patch: Pin):
    return db.update_meeting(mid, patch)


@api.delete("/meetings/{mid}")
def remove(mid: str, version: int):
    return db.remove(mid, version)


@api.get("/trash")
def trash():
    return db.trash()


@api.post("/trash/{mid}/restore")
def restore(mid: str, version: int):
    return db.remove(mid, version, restore=True)


@api.delete("/trash/{mid}")
def purge(mid: str, version: int):
    return db.remove(mid, version, permanent=True)


@api.get("/meetings/{mid}")
def details(mid: str):
    items = db.meetings(mid)
    if not items:
        raise HTTPException(404, "会议不存在")
    return items[0]


@api.get("/meetings/{mid}/export.csv")
def export_actions(mid: str):
    m = details(mid)
    name = quote((m["date"] or "日期未指定") + "-" + m["title"][:58] + "-待办.csv", safe="")
    return Response(
        actions_csv(m),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + name},
    )


@api.get("/meetings/{mid}/export.md")
def export(mid: str):
    m = details(mid)
    name = quote((m["date"] or "日期未指定") + "-" + m["title"][:58] + "-会议纪要.md", safe="")
    return Response(
        markdown(m),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + name},
    )


@api.post("/meetings/{mid}/action-items")
def manual_task(mid: str, patch: ManualAction):
    return db.manual_action(mid, patch)


@api.post("/meetings/{mid}/decisions")
def add_decision(mid: str, patch: ManualDecision):
    return db.manual_action(mid, patch, "decisions")


@api.patch("/meetings/{mid}/previous")
def associate(mid: str, link: LinkPrevious):
    return db.associate(mid, link)


@api.post("/meetings/{mid}/versions/{target}/activate")
def activate(mid: str, target: str, version: int):
    return db.activate(mid, target, version)


@api.get("/meetings/{mid}/prepare")
def prepare(mid: str):
    m = details(mid)
    return dict(
        id=mid,
        title=m["title"],
        date=m["date"],
        open_decisions=[d for d in m["decisions"] if d["status"] in ("proposed", "under_discussion")],
        unfinished=[a for a in m["actions"] if a["status"] != "done"],
        owners=[
            a
            for a in m["actions"]
            if a["status"] != "done" and (not a["owner"] or "待确认接单" in a["risks"])
        ],
    )


@api.get("/tasks")
def tasks():
    return [t for m in db.meetings() for t in m["actions"]]


@api.get("/items/{iid}/history")
def history(iid: str):
    return db.history(iid)


@api.patch("/action-items/{iid}")
@api.patch("/tasks/{iid}/status")
def edit_task(iid: str, patch: EditAction):
    return db.edit(iid, "actions", patch)


@api.patch("/decisions/{iid}")
def edit_decision(iid: str, patch: EditDecision):
    return db.edit(iid, "decisions", patch)


app.include_router(api)
app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets")


@app.get("/{route:path}", include_in_schema=False)
def index(route: str):
    if route.startswith("api/"):
        raise HTTPException(404, "接口不存在")
    if not (DIST / "index.html").exists():
        return Response("前端尚未构建，请先在 web 目录运行 npm run build", status_code=503)
    return FileResponse(
        DIST / (route if route in ("mark.svg",) else "index.html"), headers={"Cache-Control": "no-cache"}
    )
