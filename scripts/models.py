"""Fetch only the ASR and diarization weights from the published sherpa-onnx releases."""

import hashlib
import shutil
import subprocess
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
ROOT = Path(__file__).resolve().parents[1] / "models"
ASSETS = [
    (
        "asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2",
        {"model.int8.onnx": "sensevoice.onnx", "tokens.txt": "tokens.txt"},
    ),
    (
        "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
        {"model.onnx": "segment.onnx"},
    ),
    (
        "speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
        {"": "speaker.onnx"},
    ),
]
HASHES = Path(__file__).with_name("models.sha256")


def fetch(pair):
    url, names = pair
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        temp = Path(temp)
        if not all((ROOT / n).exists() for n in names.values()):
            print("Downloading", url, flush=True)
            subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--location",
                    "--retry",
                    "3",
                    "--proto",
                    "=https",
                    "--connect-timeout",
                    "15",
                    "--max-time",
                    "600",
                    "--output",
                    str(temp / "asset"),
                    BASE + url,
                ],
                check=True,
            )
            if url.endswith(".bz2"):
                with tarfile.open(temp / "asset", "r|bz2") as ar:
                    for entry in ar:
                        if entry.isfile() and (target := names.get(Path(entry.name).name)):
                            with ar.extractfile(entry) as src, (temp / target).open("wb") as dst:
                                shutil.copyfileobj(src, dst)
            else:
                (temp / "asset").rename(temp / names[""])
        for n in names.values():
            f = temp / n if (temp / n).exists() else ROOT / n
            with f.open("rb") as fp:
                digest = hashlib.file_digest(fp, "sha256").hexdigest()
            if HASHES.exists() and f"{digest}  {n}" not in HASHES.read_text().splitlines():
                raise ValueError("Model checksum mismatch: " + n)
            if f.parent != ROOT:
                f.replace(ROOT / n)
            print(digest, " " + n, flush=True)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch, ASSETS))
