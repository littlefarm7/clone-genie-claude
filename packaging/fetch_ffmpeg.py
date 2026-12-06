"""Baixa ffmpeg e ffprobe estáticos para packaging/bin (usado no build do app).

Windows e Linux: builds GPL do projeto BtbN/FFmpeg-Builds (incluem libass e freetype).
macOS: não baixa; o app usa o ffmpeg do Homebrew (brew install ffmpeg).
"""
import io
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

BIN = Path(__file__).resolve().parent / "bin"
BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
URLS = {"win32": BASE + "ffmpeg-master-latest-win64-gpl.zip",
        "linux": BASE + "ffmpeg-master-latest-linux64-gpl.tar.xz"}


def main():
    url = URLS.get(sys.platform)
    if not url:
        print("Sem ffmpeg embutido nesta plataforma (no Mac use: brew install ffmpeg).")
        return
    BIN.mkdir(parents=True, exist_ok=True)
    print("Baixando", url)
    data = urllib.request.urlopen(url, timeout=600).read()
    wanted = {"ffmpeg", "ffprobe", "ffmpeg.exe", "ffprobe.exe"}
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if Path(n).name in wanted and "/bin/" in n:
                    with z.open(n) as src, open(BIN / Path(n).name, "wb") as dst:
                        shutil.copyfileobj(src, dst)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
            for m in t.getmembers():
                if Path(m.name).name in wanted and "/bin/" in m.name:
                    with t.extractfile(m) as src, open(BIN / Path(m.name).name, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    (BIN / Path(m.name).name).chmod(0o755)
    print("Pronto:", sorted(p.name for p in BIN.iterdir()))


if __name__ == "__main__":
    main()
