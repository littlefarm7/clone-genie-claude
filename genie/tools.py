"""Localiza ffmpeg, ffprobe e as fontes, dentro do app empacotado ou no sistema."""
import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
ASSETS = Path(__file__).resolve().parent / "assets" if not FROZEN else BASE / "genie" / "assets"
FONTS = ASSETS / "fonts"
EXTRA_DIRS = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]  # apps de Mac não herdam o PATH do terminal


@lru_cache(maxsize=None)
def find(name):
    """Caminho do executável: variável GENIE_<NOME>, pasta bin do app, PATH ou pastas comuns."""
    env = os.environ.get(f"GENIE_{name.upper()}")
    if env and Path(env).exists():
        return env
    exe = name + (".exe" if os.name == "nt" else "")
    for d in (BASE / "bin", Path(sys.executable).parent / "bin"):
        if (d / exe).exists():
            return str(d / exe)
    found = shutil.which(name)
    if found:
        return found
    for d in EXTRA_DIRS:
        if (Path(d) / exe).exists():
            return str(Path(d) / exe)
    return None


def ffmpeg():
    return find("ffmpeg") or "ffmpeg"


def ffprobe():
    return find("ffprobe") or "ffprobe"


def has_ffmpeg():
    return bool(find("ffmpeg") and find("ffprobe"))


@lru_cache(maxsize=None)
def filters():
    """Nomes dos filtros que este ffmpeg tem (ex.: 'subtitles' exige libass)."""
    import subprocess
    try:
        out = subprocess.run([ffmpeg(), "-hide_banner", "-filters"], capture_output=True, text=True,
                             timeout=30, **no_window()).stdout
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    return frozenset(line.split()[1] for line in out.splitlines()
                     if len(line.split()) > 2 and len(line.split()[0]) <= 3)


def has_filter(name):
    if os.environ.get("GENIE_NO_LIBASS") and name in ("subtitles", "ass"):
        return False  # usado nos testes para simular um ffmpeg sem libass
    return name in filters()


def font(serif=False):
    p = FONTS / ("DejaVuSerif-Bold.ttf" if serif else "DejaVuSans-Bold.ttf")
    return str(p) if p.exists() else None


def no_window():
    """Evita abrir uma janela de terminal a cada chamada do ffmpeg no Windows."""
    if os.name == "nt":
        import subprocess
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}
