"""Isolate native model inference so a long recording cannot stall the web server."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import audio

# Do not keep several copies of a long waveform and model in memory at once.
slot = threading.Lock()


def transcribe(src: Path, speakers: int, notify):
    audio.AUDIO.mkdir(exist_ok=True, parents=True)
    if slot.locked():
        notify({"stage": "queued"})
    with (
        slot,
        tempfile.TemporaryDirectory(dir=audio.AUDIO) as work,
        subprocess.Popen(
            [sys.executable, "-m", "backend.speech", str(src.resolve()), str(speakers)],
            cwd=audio.ROOT,
            env={
                **os.environ,
                "AUDIO_DIR": str(audio.AUDIO.resolve()),
                "HUB_AUDIO_WORK": str(Path(work).resolve()),
            },
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as worker,
    ):
        rows = []
        result = None
        for line in worker.stdout:
            if not line.startswith(b"meeting\t"):
                continue
            event = json.loads(line[8:])
            if event["stage"] == "error":
                raise ValueError(event["message"])
            if event["stage"] == "done":
                result = dict(audio=event["audio"], seconds=event["seconds"], rows=rows)
            else:
                if "row" in event:
                    rows.append(event["row"])
                try:
                    notify(event)
                except InterruptedError:
                    worker.terminate()
                    raise
        if worker.wait() or not result or not rows:
            raise ValueError("语音处理意外停止。请检查可用内存和磁盘空间，或分段导入录音。")
        return result


def send(event):
    record = json.dumps(event, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(b"meeting\t" + record + b"\n")
    sys.stdout.buffer.flush()


def main():
    try:
        result = audio.transcribe(Path(sys.argv[1]), int(sys.argv[2]), send)
        send(dict(stage="done", audio=result["audio"], seconds=result["seconds"]))
    except ValueError as exc:
        send(dict(stage="error", message=str(exc)))
    except subprocess.SubprocessError, OSError:
        send(dict(stage="error", message="音频读写失败，请检查磁盘空间及 FFmpeg。"))


if __name__ == "__main__":
    main()
