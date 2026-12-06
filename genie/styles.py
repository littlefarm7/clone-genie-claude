"""Os 14 estilos de edição e a criação de estilo a partir de um vídeo de referência."""
import json
import re
import subprocess
from pathlib import Path

from . import db, tools


def _sub(size=58, color="FFFFFF", outline="000000", pos="bottom", upper=False, words=4,
         highlight="FFD400", font="DejaVu Sans", box=False):
    return {"size": size, "color": color, "outline": outline, "pos": pos, "upper": upper,
            "words": words, "highlight": highlight, "font": font, "box": box}


def _st(name, desc, palette, motion="zoom_in", transition="fade", grade=None, vignette=False, grain=0,
        sub=None, music="dark", music_vol=0.12, letterbox=False, rate="+0%", zoom_speed=0.0012):
    return {"name": name, "desc": desc, "palette": palette, "motion": motion, "zoom_speed": zoom_speed,
            "transition": transition, "grade": grade or {"brightness": 0, "contrast": 1, "saturation": 1},
            "vignette": vignette, "grain": grain, "sub": sub or _sub(), "music": music,
            "music_vol": music_vol, "letterbox": letterbox, "rate": rate}


BUILTIN = {
    "documentario": _st("Documentário", "Ken Burns lento, cores naturais, legenda discreta.",
                        ["#1d2b3a", "#3c5a73", "#e8c27a"], "zoom_in", "fade", sub=_sub(48)),
    "misterio": _st("Mistério Sombrio", "Escuro, vinheta forte, granulado, música tensa.",
                    ["#05060a", "#1b1f3a", "#8a2be2"], "zoom_in", "fade",
                    {"brightness": -0.05, "contrast": 1.15, "saturation": 0.7}, True, 12,
                    _sub(54, highlight="B388FF"), "dark", 0.14, rate="-5%"),
    "curiosidades": _st("Curiosidades Rápidas", "Cortes secos, zoom rápido, legenda grande amarela.",
                        ["#ff5f1f", "#ffd400", "#1a1a1a"], "zoom_in", "cut",
                        {"brightness": 0.02, "contrast": 1.1, "saturation": 1.3},
                        sub=_sub(72, "FFD400", upper=True, words=2, highlight="FFFFFF"),
                        music="upbeat", rate="+10%", zoom_speed=0.003),
    "motivacional": _st("Motivacional", "Contraste alto, flashes, música épica.",
                        ["#0b0b0b", "#c99a2e", "#ffffff"], "zoom_out", "flash",
                        {"brightness": 0, "contrast": 1.25, "saturation": 0.85}, True, 0,
                        _sub(66, upper=True, words=3, highlight="F5C518"), "epic", 0.18),
    "minimalista": _st("Minimalista", "Fundo limpo, sem movimento, legenda central.",
                       ["#f4f1ea", "#d9d4c7", "#222222"], "none", "fade",
                       sub=_sub(52, "222222", "F4F1EA", "center", words=5), music="calm", music_vol=0.08),
    "historia": _st("História Antiga", "Tons sépia, granulado, pan lateral.",
                    ["#3b2a1a", "#8b6b43", "#e6d2a8"], "pan", "fade",
                    {"brightness": 0, "contrast": 1.05, "saturation": 0.55}, True, 8,
                    _sub(50, "F3E5C0", font="DejaVu Serif"), "epic", 0.12),
    "tech": _st("Tech Neon", "Neon ciano e magenta, cortes rápidos.",
                ["#050816", "#00e5ff", "#ff00c8"], "zoom_in", "cut",
                {"brightness": 0, "contrast": 1.15, "saturation": 1.35}, False, 0,
                _sub(60, "00E5FF", highlight="FF00C8", words=3), "upbeat", 0.12, zoom_speed=0.002),
    "financas": _st("Finanças Clean", "Verde e branco, gráficos, ritmo médio.",
                    ["#0d1f17", "#1f8a5b", "#d7f5e6"], "zoom_in", "fade",
                    sub=_sub(54, highlight="3DDC97", box=True), music="calm", music_vol=0.1),
    "terror": _st("Terror", "Muito escuro, tremor leve, vinheta pesada.",
                  ["#000000", "#2a0000", "#b00000"], "shake", "flash",
                  {"brightness": -0.08, "contrast": 1.2, "saturation": 0.5}, True, 18,
                  _sub(56, "EDEDED", highlight="FF2A2A"), "dark", 0.16, rate="-8%"),
    "infantil": _st("Infantil Colorido", "Cores vivas, legenda redonda e grande.",
                    ["#ffde59", "#ff66c4", "#5ce1e6"], "zoom_in", "fade",
                    {"brightness": 0.04, "contrast": 1, "saturation": 1.4},
                    sub=_sub(70, "FFFFFF", "7A2BCF", words=3, highlight="FFDE59"), music="upbeat",
                    rate="+5%"),
    "noticias": _st("Notícias", "Faixa de legenda com caixa, cortes secos.",
                    ["#0a1a33", "#c8102e", "#ffffff"], "zoom_in", "cut",
                    sub=_sub(50, box=True, words=6, highlight="FFFFFF"), music="dark", music_vol=0.08),
    "lofi": _st("Lo-fi Calmo", "Pastel, granulado leve, movimento lento.",
                ["#2d2a4a", "#a78bfa", "#fbcfe8"], "pan", "fade",
                {"brightness": 0.02, "contrast": 0.95, "saturation": 0.9}, False, 6,
                _sub(48, "FBCFE8", words=5), "calm", 0.16, rate="-5%", zoom_speed=0.0006),
    "cinematico": _st("Cinemático", "Barras pretas 2.39:1, teal & orange, épico.",
                      ["#0e2a35", "#1f6f7a", "#f29b4b"], "zoom_out", "fade",
                      {"brightness": 0, "contrast": 1.12, "saturation": 1.1}, True, 4,
                      _sub(50), "epic", 0.15, letterbox=True),
    "shorts": _st("Shorts Viral", "Vertical, palavra por palavra no centro, ritmo alto.",
                  ["#111111", "#ff0050", "#00f2ea"], "zoom_in", "cut",
                  {"brightness": 0.02, "contrast": 1.12, "saturation": 1.25}, False, 0,
                  _sub(84, upper=True, pos="center", words=1, highlight="00F2EA"), "upbeat", 0.12,
                  rate="+12%", zoom_speed=0.004),
}


def all_styles():
    out = [{"key": k, "builtin": True, **v} for k, v in BUILTIN.items()]
    for r in db.q("SELECT * FROM custom_styles ORDER BY id"):
        p = db.loads(r["params"], {})
        out.append({"key": r["key"], "builtin": False, "source": r["source"], **p})
    return out


def get_style(key):
    if key in BUILTIN:
        return dict(BUILTIN[key], key=key)
    r = db.q1("SELECT * FROM custom_styles WHERE key=?", (key,))
    if r:
        return dict(db.loads(r["params"], {}), key=key)
    return dict(BUILTIN["documentario"], key="documentario")


def delete_style(key):
    db.ex("DELETE FROM custom_styles WHERE key=?", (key,))


# ------------------------------------------------------------ estilo por referência
def _probe(path):
    out = subprocess.run([tools.ffprobe(), "-v", "error", "-print_format", "json", "-show_streams",
                          "-show_format", str(path)], capture_output=True, text=True, timeout=60, **tools.no_window())
    if out.returncode != 0:
        raise ValueError("Arquivo de vídeo inválido.")
    return json.loads(out.stdout)


def analyze_reference(path, max_seconds=120):
    """Mede ritmo de cortes, brilho, saturação, formato e cores de um vídeo."""
    info = _probe(path)
    vs = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not vs:
        raise ValueError("O arquivo não tem vídeo.")
    w, h = int(vs["width"]), int(vs["height"])
    dur = float(info["format"].get("duration") or vs.get("duration") or 0)
    span = min(dur, max_seconds) or max_seconds
    # cortes de cena
    r = subprocess.run([tools.ffmpeg(), "-hide_banner", "-t", str(span), "-i", str(path), "-vf",
                        "scale=320:-2,select='gt(scene,0.32)',metadata=print", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300, encoding="utf-8", errors="replace", **tools.no_window())
    cuts = len(re.findall(r"lavfi.scene_score", r.stderr))
    # brilho e saturação médios
    r = subprocess.run([tools.ffmpeg(), "-hide_banner", "-t", str(span), "-i", str(path), "-vf",
                        "scale=160:-2,fps=1,signalstats,metadata=print", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300, encoding="utf-8", errors="replace", **tools.no_window())
    yavg = [float(x) for x in re.findall(r"signalstats.YAVG=([\d.]+)", r.stderr)]
    savg = [float(x) for x in re.findall(r"signalstats.SATAVG=([\d.]+)", r.stderr)]
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    palette = _palette(path, span)
    return {"width": w, "height": h, "duration": dur, "analyzed": span,
            "cuts_per_min": round(cuts / (span / 60), 1),
            "brightness": round(sum(yavg) / len(yavg), 1) if yavg else 110,
            "saturation": round(sum(savg) / len(savg), 1) if savg else 40,
            "vertical": h > w, "has_audio": has_audio, "palette": palette}


def _palette(path, span):
    tmp = db.REFS / "_pal.png"
    subprocess.run([tools.ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-ss", str(span / 2), "-i",
                    str(path), "-frames:v", "1", "-vf", "scale=64:-2", str(tmp)], timeout=60, **tools.no_window())
    try:
        from PIL import Image
        im = Image.open(tmp).convert("RGB").quantize(colors=3).convert("RGB")
        cols = sorted(im.getcolors(64 * 64), reverse=True)[:3]
        return ["#%02x%02x%02x" % c[1] for c in cols]
    except Exception:  # noqa: BLE001 - paleta é opcional
        return ["#111111", "#444444", "#f5c518"]


def style_from_analysis(a, name):
    cpm = a["cuts_per_min"]
    fast = cpm >= 20
    dark = a["brightness"] < 85
    vivid = a["saturation"] > 55
    st = _st(name, f"Criado a partir de referência: {cpm} cortes/min, brilho {a['brightness']}, "
                   f"saturação {a['saturation']}.",
             a["palette"],
             motion="zoom_in" if cpm > 6 else "pan",
             transition="cut" if fast else "fade",
             grade={"brightness": -0.05 if dark else 0.0, "contrast": 1.12 if dark else 1.0,
                    "saturation": 1.25 if vivid else (0.75 if a["saturation"] < 25 else 1.0)},
             vignette=dark, grain=10 if dark else 0,
             sub=_sub(78 if a["vertical"] else 56, upper=fast, pos="center" if a["vertical"] else "bottom",
                      words=2 if fast else 4),
             music="upbeat" if fast else ("dark" if dark else "calm"),
             rate="+10%" if fast else "+0%",
             zoom_speed=0.003 if fast else 0.0012)
    st["reference"] = a
    return st


def create_from_reference(path, name):
    a = analyze_reference(path)
    st = style_from_analysis(a, name or Path(path).stem)
    key = "ref_" + re.sub(r"\W+", "_", (name or Path(path).stem).lower()).strip("_")[:30]
    db.ex("INSERT INTO custom_styles(key,name,params,source,created_at) VALUES(?,?,?,?,strftime('%s')) "
          "ON CONFLICT(key) DO UPDATE SET params=excluded.params, name=excluded.name",
          (key, st["name"], json.dumps(st, ensure_ascii=False), str(path)))
    return dict(st, key=key)
