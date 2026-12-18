"""Optional Windows x64 installation for local DocFlow study guides."""

import hashlib
import os
from pathlib import Path
import subprocess
import zipfile

TARGET = Path(__file__).resolve().parents[1] / ".venv" / "llama"
SERVER = "https://github.com/ggml-org/llama.cpp/releases/download/b13465/llama-b13465-bin-win-vulkan-x64.zip"
MODEL = "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q4_K_M.gguf"


def download(url: str, checksum: str) -> Path:
    target = TARGET / url.rsplit("/", 1)[-1]
    path = target if target.exists() else target.with_suffix(target.suffix + ".part")
    if not target.exists():
        subprocess.run(
            ["curl.exe", "-fL", "--retry", "3", "-C", "-", url, "-o", str(path)],
            check=True,
        )
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise RuntimeError(f"Checksum mismatch for {path.name}")
    if path != target:
        path.rename(target)
    return target


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("This optional installer targets Windows x64 with Vulkan.")
    TARGET.mkdir(exist_ok=True, parents=True)
    archive = download(
        SERVER, "1cdabd064494ce60e818d11f43eef7898f0ac84f5bbfb867a8ef41d34624acd1"
    )
    with zipfile.ZipFile(archive) as package:
        package.extractall(TARGET)
    download(MODEL, "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223")
    print("Local study model ready.")
