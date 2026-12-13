"""Read transcript sources without losing speaker turns, order or raw timestamps."""

from __future__ import annotations

import io
import re
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_BYTES = 6 * 1024 * 1024
MAX_LINES = 2500
MAX_TEXT = 160000
TS = r"(?:\d{1,3}[:：])?\d{1,3}[:：]\d{2}(?:[.,]\d{1,3})?"
PREFIX = re.compile(rf"^\s*[\[【(（]?({TS})[]】)）]?\s*")
AFTER = re.compile(rf"^([^\[【(（:：\t]{{1,30}}?)(?:\s*[\[【(（]|\s+)({TS})[]】)）]?\s*(?:[:：]\s*|\s+)(.+)$")
TURN = re.compile(r"^([^:：\t\n]{1,50}?)\s*(?:(?<!\d)[:：]|[:：](?!\d{2})|\t)\s*(.+)$")
DATE = re.compile(r"(\d{4})[年./-](\d{1,2})[月./-](\d{1,2})")


def stamp_ms(value):
    if not re.fullmatch(TS, value):
        return None
    parts = value.replace("：", ":").replace(",", ".").split(":")
    if float(parts[-1]) >= 60 or (len(parts) == 3 and int(parts[-2]) >= 60):
        return None
    return round(sum(float(n) * 60**i for i, n in enumerate(reversed(parts))) * 1000)


def utterance(seq, speaker, timestamp, text):
    return dict(
        id=f"U{seq:03}",
        sequence=seq,
        speaker=speaker.strip(),
        timestamp=timestamp,
        timestamp_ms=stamp_ms(timestamp),
        text=text.strip(),
    )


def parse_text(text: str):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("请提供会议转写内容")
    if len(text) > MAX_TEXT:
        raise ValueError(f"转写不能超过 {MAX_TEXT} 字符，请分段导入")
    rows = []
    for line in text.lstrip("\ufeff").splitlines():
        line = re.sub(r"^\s*(?:[-*+]\s+|>\s*)", "", line).strip()
        if not line:
            continue
        if len(rows) >= MAX_LINES:
            raise ValueError(f"每场会议最多导入 {MAX_LINES} 条发言")
        stamp = speaker = ""
        line = re.sub(r"^\*\*(.{1,30}?)\*\*", r"\1", line).strip()
        first = PREFIX.match(line)
        if first:
            stamp, line = first[1], line[first.end() :].strip()
        match = TURN.match(line)
        second = AFTER.match(line) if not stamp else None
        if second and (not match or len(match[1]) > len(second[1])):
            speaker, stamp, line = second.groups()
        elif match and not re.search(r"[。！？，；]", match[1]):
            speaker, line = match.groups()
            if (
                not stamp
                and (inner := PREFIX.match(line))
                and (line[0] in "[【(（" or not line[inner.end() :].startswith(("前", "后", "点", "分")))
            ):
                stamp, line = inner[1], line[inner.end() :]
        elif stamp and (spaced := re.match(r"^([\w·]{1,12})\s+(.+)$", line)):
            speaker, line = spaced.groups()
        if not line.strip():
            raise ValueError(f"第 {len(rows) + 1} 行没有发言内容，请补充后重试")
        rows.append(utterance(len(rows) + 1, speaker.strip("* "), stamp, line))
    if not rows:
        raise ValueError("没有识别到发言内容")
    return rows


def serialize(rows):
    return "\n".join(
        (f"[{r['timestamp']}] " if r["timestamp"] else "")
        + (r["speaker"] + "：" if r["speaker"] else "")
        + r["text"]
        for r in rows
    )


def structured(records):
    rows = []
    for i, rec in enumerate(records, 1):
        if not rec.text.strip() or any(
            "\n" in x or "\r" in x for x in [rec.speaker, rec.text, rec.timestamp]
        ):
            raise ValueError(f"第 {i} 条发言为空或含换行，请按发言分段")
        row = utterance(i, rec.speaker, rec.timestamp, rec.text)
        for k in ("source_sheet", "source_row", "source_order"):
            if getattr(rec, k):
                row[k] = getattr(rec, k)
        rows.append(row)
    if len(serialize(rows)) > MAX_TEXT:
        raise ValueError("转写超过 16 万字符，请分段导入")
    return rows


def cell(value):
    if value is None:
        return ""
    if isinstance(value, time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, datetime):
        return value.date().isoformat()
    return str(value).strip()


def sheet_date(value):
    found = DATE.search(value)
    if found:
        try:
            return datetime(*map(int, found.groups())).date().isoformat()
        except ValueError:
            pass
    return ""


class ExcelMapping(BaseModel):
    """Explicitly choose one sheet, preserving original one-based row and column numbers."""

    model_config = ConfigDict(extra="forbid", strict=True)
    sheet: str = Field(min_length=1, max_length=80)
    header: int = Field(ge=1, le=500)
    body: int = Field(ge=1, le=64)
    speaker: int | None = Field(default=None, ge=1, le=64)
    time: int | None = Field(default=None, ge=1, le=64)
    group: int | None = Field(default=None, ge=1, le=64)

    @model_validator(mode="after")
    def distinct(self):
        indices = [v for v in (self.body, self.speaker, self.time, self.group) if v is not None]
        if len(indices) != len(set(indices)):
            raise ValueError("同一列不能重复选择")
        return self

    def labels(self, width):
        labels = [""] * width
        for index, key in (
            (self.body, "text"),
            (self.speaker, "speaker"),
            (self.time, "time"),
            (self.group, "meeting_id"),
        ):
            if index is not None:
                if index > width:
                    raise ValueError("所选列超过工作表范围，请重新选择")
                labels[index - 1] = key
        return labels


def open_excel(blob):
    if not blob or len(blob) > MAX_BYTES:
        raise ValueError("请选择非空且不大于 6 MB 的文件")
    try:
        with ZipFile(io.BytesIO(blob)) as archive:
            if len(archive.infolist()) > 500 or sum(f.file_size for f in archive.infolist()) > 32 * 1024**2:
                raise ValueError("解压后的工作簿过大，请拆分文件")
        return load_workbook(io.BytesIO(blob), read_only=True, data_only=True, keep_links=False)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法读取 Excel，请检查工作簿格式或密码保护") from exc


def excel_columns(blob, sheet, header):
    workbook = open_excel(blob)
    try:
        names = [ws.title for ws in workbook.worksheets]
        if not names or (sheet and sheet not in names):
            raise ValueError("未找到工作表，请重新选择")
        ws = workbook[sheet or names[0]]
        row = next(
            ws.iter_rows(
                min_row=header, max_row=header, max_col=min(64, ws.max_column or 64), values_only=True
            ),
            (),
        )
        columns = [
            f"{get_column_letter(i)} · {cell(value)[:60] or '无列名'}" for i, value in enumerate(row, 1)
        ]
        return dict(sheets=names, sheet=ws.title, header=header, columns=columns)
    finally:
        workbook.close()


def read_excel(blob: bytes, default_title="新会议", mapping: ExcelMapping | None = None):
    workbook = open_excel(blob)
    meta, groups = {}, defaultdict(list)
    try:
        for sheet in workbook.worksheets:
            if (mapping and sheet.title != mapping.sheet) or (not mapping and sheet.title == "字段说明"):
                continue
            header = mapping.header if mapping else 1
            data = sheet.iter_rows(
                min_row=header,
                max_col=min(64, sheet.max_column or 64),
                max_row=header + MAX_LINES * 4 + 1,
                values_only=True,
            )
            row_names = next(data, [])
            headers = (
                mapping.labels(len(row_names))
                if mapping
                else [re.sub(r"[（(].*?[）)]", "", cell(c)).lower() for c in row_names]
            )
            for line_no, values in enumerate(data, header + 1):
                if line_no > MAX_LINES * 4 + header:
                    raise ValueError("工作表超过行数限制，请拆分文件")
                row = dict(zip(headers, map(cell, values)))

                def get(*names):
                    return next((row[n] for n in names if row.get(n)), "")

                key = get("meeting_id", "会议编号", "会议id") or "sheet:" + sheet.title
                title = get("会议名称", "会议标题", "title")
                date = sheet_date(get("会议日期", "日期", "date"))
                if title or date:
                    previous = meta.get(key, {})
                    if (title and previous.get("title") and title != previous["title"]) or (
                        date and previous.get("date") and date != previous["date"]
                    ):
                        raise ValueError(
                            f"工作表 {sheet.title} 第 {line_no} 行的标题或日期与前文冲突，请给不同会议填写不同的会议编号"
                        )
                    meta[key] = dict(
                        title=title or previous.get("title", ""),
                        date=date or previous.get("date", ""),
                        kind=get("类型", "会议类型", "kind") or previous.get("kind", "其他"),
                        attendees=get("参会人", "参会人员") or previous.get("attendees", ""),
                    )
                body = get("内容", "发言内容", "文本", "转写文本", "text", "content")
                if not body:
                    continue
                if mapping and mapping.group:
                    group = get("meeting_id")
                    if not group:
                        raise ValueError(f"第 {line_no} 行缺少会议分组，请填写后再导入")
                    key = "group:" + group
                    meta[key] = dict(title=group[:120], date="", kind="其他", attendees="")
                speaker = get("说话人", "发言人", "speaker")
                ts = get("时间戳", "时间", "timestamp", "time")
                order = get("行号", "序号", "sequence", "line_no")
                ordered = bool(set(headers) & {"行号", "序号", "sequence", "line_no"})
                if ordered and (not order.isdecimal() or int(order) < 1):
                    raise ValueError(f"{sheet.title} 第 {line_no} 行缺少有效行号")
                groups[key].append(
                    dict(
                        speaker=speaker,
                        timestamp=ts,
                        text=body.replace("\n", " ").replace("\r", " "),
                        source_row=line_no,
                        source_order=int(order) if order else None,
                        source_sheet=sheet.title,
                    )
                )
    finally:
        workbook.close()
    if not groups:
        raise ValueError("工作簿中未找到转写。请检查「内容」列，或展开「手动选择 Excel 列」指定正文。")
    result = []
    for key, lines in groups.items():
        if any(r["source_order"] for r in lines):
            lines.sort(key=lambda r: r["source_order"] or 0)
            if [r["source_order"] for r in lines] != list(range(1, len(lines) + 1)):
                raise ValueError(f"{key} 的发言行号重复或缺失，请核对从 1 开始的连续行号")
        if len(lines) > MAX_LINES:
            raise ValueError(f"每场会议最多导入 {MAX_LINES} 条发言")
        from .schema import TurnInput

        turns = structured([TurnInput(**r) for r in lines])
        text = serialize(turns)
        default_name = key[6:] if key.startswith("sheet:") and len(groups) > 1 else default_title
        info = meta.get(key, dict(date="", kind="其他", attendees=""))
        info["title"] = info.get("title") or default_name
        result.append(
            dict(
                **info,
                source_id=key,
                text=text,
                rows=turns,
            )
        )
    return result


def read_file(name, blob, mapping=None):
    if not blob or len(blob) > MAX_BYTES:
        raise ValueError("请选择非空且不大于 6 MB 的文件")
    path = Path(name)
    if mapping is not None and path.suffix.lower() != ".xlsx":
        raise ValueError("手动选列仅支持 XLSX 工作簿")
    if path.suffix.lower() == ".xlsx":
        try:
            return read_excel(blob, path.stem, mapping)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("无法读取 Excel，请检查工作簿格式或密码保护") from exc
    if path.suffix.lower() not in (".txt", ".md"):
        raise ValueError("请上传 TXT、MD 或 XLSX 文件")
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = blob.decode(enc)
            if "\0" in text:
                break
            return [
                dict(title=path.stem, date="", kind="其他", attendees="", text=text, rows=parse_text(text))
            ]
        except UnicodeDecodeError:
            continue
    raise ValueError("文件编码无法识别，请另存为 UTF-8 文本")
