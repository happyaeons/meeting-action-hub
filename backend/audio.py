"""Offline audio pipeline. Decode, diarize, recognize and keep seekable local playback."""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import sherpa_onnx as so

from .transcripts import utterance

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
AUDIO = Path(os.getenv("AUDIO_DIR", ROOT / ".runtime" / "audio"))
RATE = 16000
MAX_SECONDS = 7200
MAX_UPLOAD = 256 * 1024**2
LOCK = threading.Lock()


@lru_cache(maxsize=8)
def verified(path, size, modified, digest):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def ready():
    if not shutil.which("ffmpeg"):
        return False
    try:
        hashes = dict(
            line.split()[::-1] for line in (ROOT / "scripts/models.sha256").read_text().splitlines()
        )
        for name in ("sensevoice.onnx", "tokens.txt", "segment.onnx", "speaker.onnx"):
            asset = MODELS / name
            info = asset.stat()
            if not verified(asset, info.st_size, info.st_mtime_ns, hashes[name]):
                return False
        return True
    except OSError, KeyError, ValueError:
        return False


def audio_path(key):
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("录音编号无效")
    return AUDIO / (key + ".mp3")


def playback_path(key):
    permanent = audio_path(key)
    return permanent if permanent.is_file() else AUDIO / ".drafts" / permanent.name


def retain(key):
    path = playback_path(key)
    try:
        if path != audio_path(key):
            path.replace(audio_path(key))
    except FileNotFoundError:
        raise ValueError("临时录音已过期，请重新上传") from None


def expire_drafts():
    # Only files created in the temporary staging area are eligible. Never scan
    # the original recordings or the directory of saved meeting attachments.
    cutoff = time.time() - 86400
    for path in (AUDIO / ".drafts").glob("*.mp3"):
        try:
            if re.fullmatch("[0-9a-f]{32}", path.stem) and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            continue


@lru_cache(maxsize=1)
def recognizer():
    return so.OfflineRecognizer.from_sense_voice(
        model=str(MODELS / "sensevoice.onnx"),
        tokens=str(MODELS / "tokens.txt"),
        language="zh",
        num_threads=4,
        use_itn=True,
    )


@lru_cache(maxsize=2)
def diarizer(count):
    config = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(MODELS / "segment.onnx")),
            num_threads=2,
        ),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(MODELS / "speaker.onnx"), num_threads=2),
        clustering=so.FastClusteringConfig(num_clusters=count if count > 0 else -1, threshold=0.48),
        min_duration_on=0.22,
        min_duration_off=0.34,
    )
    if not config.validate():
        raise ValueError("本机说话人模型不完整")
    return so.OfflineSpeakerDiarization(config)


def stamp(t):
    seconds, ms = divmod(round(t * 1000), 1000)
    mins, sec = divmod(seconds, 60)
    value = f"{mins // 60:02}:{mins % 60:02}:{sec:02}" if mins >= 60 else f"{mins:02}:{sec:02}"
    return value + (f".{ms:03}" if ms else "")


def pieces(wave, start, end):
    """Prefer low-energy boundaries over cutting a word at the model window."""
    a = max(0, int((start - 0.12) * RATE))
    b = min(len(wave), int((end + 0.14) * RATE))
    while b - a > 24 * RATE:
        block = wave[a + 15 * RATE : a + 23 * RATE].reshape(-1, 1600)
        cut = a + 15 * RATE + int(np.argmin((block**2).mean(axis=1))) * 1600 + 800
        yield a, cut
        a = cut
    if b - a > RATE * 0.18:
        yield a, b


def split_speakers(wave, count, notify):
    # Short utterances may be too brief to form speaker clusters.
    if len(wave) < RATE * 2:
        return [(0, len(wave) / RATE, 0)]

    def progress(n, total):
        if n == total or n % 10 == 0:
            notify(dict(stage="voices", percent=round(8 + 34 * n / max(1, total))))
        return 0

    result = diarizer(count).process(wave, callback=progress)
    segments = []
    for x in result.sort_by_start_time():
        if segments and x.start < segments[-1][1]:
            if x.end <= segments[-1][1]:
                continue
            edge = (x.start + segments[-1][1]) / 2
            segments[-1][1] = edge
        else:
            edge = x.start
        segments.append([edge, x.end, x.speaker])
    return segments or [(0, len(wave) / RATE, 0)]


def convert(src, pcm):
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-protocol_whitelist",
                "file,pipe",
                "-format_whitelist",
                "mp3,mov,mp4,m4a,3gp,3g2,mj2,wav,flac,ogg,aiff,asf,aac,matroska,webm,amr,caf",
                "-i",
                str(src),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(RATE),
                "-t",
                str(MAX_SECONDS + 1),
                "-f",
                "s16le",
                str(pcm),
            ],
            check=True,
            timeout=240,
            stderr=subprocess.PIPE,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError("无法读取音轨，请检查文件，或转换成 MP3、M4A、WAV 再试") from exc
    seconds = pcm.stat().st_size / (RATE * 2)
    if seconds > MAX_SECONDS:
        raise ValueError("音频超过 2 小时，请分段上传")
    if seconds < 0.35:
        raise ValueError("录音太短，请选择有清晰人声的录音")
    return seconds


def transcribe(src, count=0, notify=lambda _: None):
    if not ready():
        raise ValueError("本机缺少 FFmpeg 或语音模型，请检查启动说明")
    AUDIO.mkdir(exist_ok=True, parents=True)
    with LOCK, tempfile.TemporaryDirectory(dir=os.getenv("HUB_AUDIO_WORK") or AUDIO) as d:
        notify(dict(stage="decode", percent=4))
        pcm = Path(d) / "source.pcm"
        seconds = convert(src, pcm)
        wave = np.fromfile(pcm, dtype="<i2").astype(np.float32) / 32768
        if abs(wave).max() < 0.001:
            raise ValueError("录音中没有检测到人声")
        notify(dict(stage="voices", percent=8))
        turns = split_speakers(wave, count, notify)
        chunks = [(a, b, sp) for start, end, sp in turns for a, b in pieces(wave, start, end)]
        engine = recognizer()
        rows, names = [], {}
        for i, (a, b, sp) in enumerate(chunks):
            stream = engine.create_stream()
            stream.accept_waveform(RATE, wave[a:b])
            engine.decode_stream(stream)
            words = re.sub(r"<\|.*?\|>", "", stream.result.text).strip()
            event = dict(stage="recognize", percent=round(43 + 52 * (i + 1) / len(chunks)))
            if any(c.isalnum() for c in words):
                name = names.setdefault(sp, "说话人 " + str(len(names) + 1))
                turn = utterance(len(rows) + 1, name, stamp(a / RATE), words)
                rows.append(turn)
                event["row"] = turn
            notify(event)
        if not rows:
            raise ValueError("未识别到讲话内容，请检查录音音量与语言")
        notify(dict(stage="audio_save", percent=96))
        with pcm.open("rb") as raw:
            key = hashlib.file_digest(raw, "sha256").hexdigest()[:32]
        staged = playback_path(key)
        if staged.is_file():
            if staged != audio_path(key):
                try:
                    os.utime(staged)
                except FileNotFoundError:
                    if not audio_path(key).exists():
                        raise ValueError("临时录音已过期，请重新上传") from None
            return dict(audio=key, seconds=seconds, rows=rows)
        playback = Path(d) / "play.mp3"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-f",
                "s16le",
                "-ar",
                str(RATE),
                "-ac",
                "1",
                "-i",
                str(pcm),
                "-b:a",
                "64k",
                str(playback),
            ],
            check=True,
            timeout=240,
        )
        staged.parent.mkdir(exist_ok=True)
        playback.replace(staged)
        return dict(audio=key, seconds=seconds, rows=rows)
