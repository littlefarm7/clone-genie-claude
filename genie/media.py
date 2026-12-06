"""Narração (edge-tts), cenas, edição com ffmpeg, legendas, música e thumbnail."""
import asyncio
import json
import random
import re
import shutil
import subprocess
import textwrap
from pathlib import Path

from . import db, tools

FPS = 25


class MediaError(Exception):
    pass


def run(cmd, cwd=None, timeout=1800):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace", **tools.no_window())
    if r.returncode != 0:
        raise MediaError(f"ffmpeg falhou: {' '.join(map(str, cmd[:6]))}...\n{r.stderr[-1500:]}")
    return r


def duration(path):
    r = subprocess.run([tools.ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "json",
                        str(path)], capture_output=True, text=True, **tools.no_window())
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except (KeyError, ValueError):
        return 0.0


def font_path(serif=False):
    return tools.font(serif)


def size_for(mold):
    res = int(db.get("resolution") or 1080)
    res = min(res, 1080) // 2 * 2
    if mold.get("format") == "short":
        return res, int(res * 16 / 9) // 2 * 2
    return int(res * 16 / 9) // 2 * 2, res


# ------------------------------------------------------------------ narração
def tts(text, voice, out_mp3, rate="+0%"):
    """Gera a narração com edge-tts. Devolve (caminho, palavras com tempos, origem)."""
    words = []
    try:
        import edge_tts

        async def go():
            com = edge_tts.Communicate(text, voice or "pt-BR-AntonioNeural", rate=rate,
                                       boundary="WordBoundary", connect_timeout=8)
            with open(out_mp3, "wb") as f:
                async for chunk in com.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        words.append({"w": chunk["text"], "start": chunk["offset"] / 1e7,
                                      "end": (chunk["offset"] + chunk["duration"]) / 1e7})
        asyncio.run(asyncio.wait_for(go(), 60))
        if Path(out_mp3).stat().st_size > 1000:
            return out_mp3, words, "edge-tts"
    except Exception:  # noqa: BLE001 - sem rede ou sem edge-tts: usa trilha muda
        pass
    secs = max(2.0, len(text.split()) / 2.6)
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"anullsrc=r=44100:cl=mono", "-t", f"{secs:.2f}", "-c:a", "libmp3lame", out_mp3])
    return out_mp3, [], "silencio"


def estimate_words(text, total):
    """Distribui o tempo das palavras pelo número de letras quando não há marcas do TTS."""
    toks = text.split()
    if not toks:
        return []
    weights = [len(t) + 2 for t in toks]
    unit = total / sum(weights)
    t, out = 0.0, []
    for tok, w in zip(toks, weights):
        out.append({"w": tok, "start": t, "end": t + w * unit})
        t += w * unit
    return out


# ------------------------------------------------------------------ cenas
def svg_to_png(svg_text, png_path, size):
    svg_path = Path(png_path).with_suffix(".svg")
    svg_path.write_text(svg_text, encoding="utf-8")
    w, h = size
    try:
        import io

        import resvg_py
        from PIL import Image
        data = resvg_py.svg_to_bytes(svg_string=svg_text, font_dirs=[str(tools.FONTS)])
        im = Image.open(io.BytesIO(bytes(data))).convert("RGB")
        r = max(w / im.width, h / im.height)
        im = im.resize((max(w, round(im.width * r)), max(h, round(im.height * r))))
        left, top = (im.width - w) // 2, (im.height - h) // 2
        im.crop((left, top, left + w, top + h)).save(png_path)
        return png_path
    except Exception:  # noqa: BLE001 - tenta os outros renderizadores
        pass
    try:
        run([tools.ffmpeg(), "-y", "-loglevel", "error", "-i", svg_path, "-vf",
             f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-frames:v", "1", png_path])
        return png_path
    except MediaError:
        pass
    try:
        import cairosvg
        cairosvg.svg2png(bytestring=svg_text.encode(), write_to=str(png_path), output_width=w, output_height=h)
        return png_path
    except Exception:  # noqa: BLE001
        from PIL import Image
        Image.new("RGB", size, (20, 24, 36)).save(png_path)
        return png_path


def _motion(style, frames, w, h, index):
    m = style.get("motion", "zoom_in")
    s = float(style.get("zoom_speed", 0.0012))
    if m == "zoom_in" and index % 2 == 1 and style.get("transition") != "cut":
        m = "zoom_out"  # alterna para dar variedade
    center = "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    if m == "zoom_in":
        z = f"z='min(zoom+{s},1.45)':{center}"
    elif m == "zoom_out":
        z = f"z='if(eq(on,0),1.4,max(zoom-{s},1.0))':{center}"
    elif m == "pan":
        d = "on" if index % 2 == 0 else f"({frames}-on)"
        z = f"z='1.2':x='(iw-iw/zoom)*{d}/{frames}':y='ih/2-(ih/zoom/2)'"
    elif m == "shake":
        z = ("z='1.12':x='iw/2-(iw/zoom/2)+sin(on*1.7)*6':"
             "y='ih/2-(ih/zoom/2)+cos(on*2.3)*5'")
    else:
        z = "z='1':x='0':y='0'"
    return f"zoompan={z}:d={frames}:s={w}x{h}:fps={FPS}"


def render_clip(png, out, seconds, style, size, index):
    w, h = size
    frames = max(1, int(round(seconds * FPS)))
    g = style.get("grade", {})
    vf = [f"scale={int(w * 1.5)}:{int(h * 1.5)}", _motion(style, frames, w, h, index),
          f"eq=brightness={g.get('brightness', 0)}:contrast={g.get('contrast', 1)}:"
          f"saturation={g.get('saturation', 1)}"]
    if style.get("vignette"):
        vf.append("vignette=PI/4.5")
    if style.get("grain"):
        vf.append(f"noise=alls={int(style['grain'])}:allf=t")
    if style.get("letterbox"):
        bar = int(h * 0.12)
        vf.append(f"drawbox=x=0:y=0:w=iw:h={bar}:color=black:t=fill,"
                  f"drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:color=black:t=fill")
    tr = style.get("transition", "fade")
    if tr == "fade":
        vf.append(f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0, seconds - 0.35):.2f}:d=0.35")
    elif tr == "flash" and index > 0:
        vf.append("fade=t=in:st=0:d=0.25:color=white")
    vf.append("format=yuv420p")
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-i", png, "-vf", ",".join(vf), "-frames:v", frames,
         "-r", FPS, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", out])
    return out


# ------------------------------------------------------------------ legendas
def ass_color(hexrgb):
    h = hexrgb.lstrip("#").upper().rjust(6, "0")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}"


def _t(s):
    s = max(0.0, s)
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def _srt_t(s):
    ms = int(round(s * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"


def build_subtitles(words, style, size, ass_path, srt_path):
    """Cria legenda ASS (queimada no vídeo, com palavra destacada) e SRT (para o YouTube)."""
    st = style.get("sub", {})
    w, h = size
    n = max(1, int(st.get("words", 4)))
    scale = h / 1080 if w > h else w / 1080
    fs = int(st.get("size", 56) * scale)
    align = 5 if st.get("pos") == "center" else 2
    border = 3 if st.get("box") else 1
    back = "&H99000000" if st.get("box") else "&H64000000"
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{st.get('font', 'DejaVu Sans')},{fs},{ass_color(st.get('color', 'FFFFFF'))},&H000000FF,{ass_color(st.get('outline', '000000'))},{back},-1,0,0,0,100,100,0,0,{border},{max(2, int(fs / 14))},1,{align},60,60,{int(h * 0.08)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    hl = ass_color(st.get("highlight", "FFD400"))
    events, srt, cues = [], [], []
    chunks = [words[i:i + n] for i in range(0, len(words), n)]
    for ci, ch in enumerate(chunks):
        toks = [(x["w"].upper() if st.get("upper") else x["w"]) for x in ch]
        toks = [t.replace("{", "(").replace("}", ")") for t in toks]
        nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else ch[-1]["end"] + 0.4
        end_chunk = min(nxt, ch[-1]["end"] + 0.6)
        srt.append(f"{len(srt) + 1}\n{_srt_t(ch[0]['start'])} --> {_srt_t(end_chunk)}\n{' '.join(toks)}\n")
        for wi, word in enumerate(ch):
            start = word["start"]
            end = ch[wi + 1]["start"] if wi + 1 < len(ch) else end_chunk
            if n == 1:
                text = "{\\fscx115\\fscy115\\t(0,120,\\fscx100\\fscy100)}" + toks[0]
            else:
                text = " ".join(("{\\c" + hl + "&}" + t + "{\\r}") if j == wi else t for j, t in enumerate(toks))
            events.append(f"Dialogue: 0,{_t(start)},{_t(end)},Default,,0,0,0,,{text}")
            cues.append({"start": start, "end": end, "toks": toks, "hi": wi if n > 1 else -1})
    Path(ass_path).write_text(head + "\n".join(events) + "\n", encoding="utf-8")
    Path(srt_path).write_text("\n".join(srt), encoding="utf-8")
    Path(ass_path).with_suffix(".cues.json").write_text(
        json.dumps({"size": list(size), "sub": st, "cues": cues}, ensure_ascii=False), encoding="utf-8")
    return ass_path, srt_path


# ------------------------------------------------------------------ música
CHORDS = {
    "dark": [55.0, 82.41, 110.0, 130.81],
    "calm": [130.81, 164.81, 196.0, 246.94],
    "epic": [73.42, 110.0, 146.83, 174.61, 220.0],
    "upbeat": [130.81, 164.81, 196.0, 261.63],
}


def music_track(mood, seconds, out):
    """Usa uma música da pasta data/music (com o humor no nome) ou sintetiza uma trilha ambiente."""
    files = [p for p in db.MUSIC.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")]
    pick = [p for p in files if mood in p.stem.lower()] or files
    if pick:
        src = random.choice(pick)
        run([tools.ffmpeg(), "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", src, "-t", f"{seconds:.2f}",
             "-af", f"afade=t=in:d=2,afade=t=out:st={max(0, seconds - 3):.2f}:d=3", "-ar", "44100", "-ac", "2",
             out])
        return out, src.name
    freqs = CHORDS.get(mood, CHORDS["dark"])
    parts = [f"{0.6 / len(freqs):.3f}*sin(2*PI*{f}*t)*(0.65+0.35*sin(2*PI*{0.05 + i * 0.03:.2f}*t))"
             for i, f in enumerate(freqs)]
    expr = "+".join(parts)
    if mood == "upbeat":
        expr = f"({expr})*(0.55+0.45*gt(sin(2*PI*2*t),0))"
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"aevalsrc='{expr}':s=44100:d={seconds:.2f}", "-af",
         f"lowpass=f=1800,aecho=0.8:0.7:120|240:0.3|0.2,afade=t=in:d=3,"
         f"afade=t=out:st={max(0, seconds - 3):.2f}:d=3", "-ac", "2", out])
    return out, f"trilha sintetizada ({mood})"


def mix_audio(narration, music, vol, out):
    fmt = "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo"
    fc = (f"[1:a]{fmt},volume={vol}[m];[0:a]{fmt},asplit=2[n1][n2];"
          f"[m][n1]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[duck];"
          f"[n2][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-i", narration, "-i", music, "-filter_complex", fc,
         "-map", "[a]", "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k", out])
    return out


# ------------------------------------------------------------------ thumbnail
def thumbnail(base_png, text, kind, out, palette=None):
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
    W, H = 1280, 720
    im = Image.open(base_png).convert("RGB")
    r = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * r) + 1, int(im.height * r) + 1))
    left, top = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((left, top, left + W, top + H))
    fp = font_path()
    text = (text or "").upper().strip() or "ASSISTA"
    lines = textwrap.wrap(text, 12)[:3]
    size = 150 if len(lines) == 1 else (120 if len(lines) == 2 else 96)
    font = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
    if kind == "misterio":
        im = ImageEnhance.Brightness(im).enhance(0.45)
        fill, stroke, glow = (255, 255, 255), (0, 0, 0), (220, 0, 0)
    elif kind == "clean":
        fill, stroke, glow = (20, 20, 20), (255, 255, 255), None
    elif kind == "neon":
        im = ImageEnhance.Brightness(im).enhance(0.55)
        fill, stroke, glow = (230, 255, 255), (0, 40, 60), (0, 229, 255)
    else:
        im = ImageEnhance.Contrast(im).enhance(1.3)
        fill, stroke, glow = (255, 212, 0), (0, 0, 0), None
    d = ImageDraw.Draw(im)
    line_h = int(size * 1.08)
    y = H - 60 - line_h * len(lines)
    if kind == "clean":
        d.rectangle([0, y - 30, W, H], fill=(255, 255, 255))
    if glow:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(layer)
        for i, ln in enumerate(lines):
            gd.text((60, y + i * line_h), ln, font=font, fill=glow + (255,))
        layer = layer.filter(ImageFilter.GaussianBlur(18))
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
        d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        d.text((60, y + i * line_h), ln, font=font, fill=fill, stroke_width=max(4, size // 14),
               stroke_fill=stroke)
    if palette:
        d.rectangle([0, 0, W, 14], fill=palette[-1])
    im.save(out, quality=92)
    return out


def ensure_ffmpeg():
    if not tools.has_ffmpeg():
        raise MediaError("ffmpeg não encontrado. Instale o ffmpeg e tente de novo.")


def concat(files, out, cwd):
    lst = Path(cwd) / (Path(out).stem + "_list.txt")
    lst.write_text("".join(f"file '{Path(f).name}'\n" for f in files))
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy",
         Path(out).name], cwd=cwd)
    return out


def fit_audio(src, seconds, out):
    """Ajusta uma faixa para durar exatamente `seconds` (completa com silêncio)."""
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-i", src, "-af", f"apad,atrim=0:{seconds:.3f}",
         "-ar", "44100", "-ac", "1", out])
    return out


def _fonts_here(cwd):
    """Copia as fontes para dentro da pasta do vídeo (o filtro de legenda não aceita bem caminhos com 'C:')."""
    dst = Path(cwd) / "fonts"
    dst.mkdir(exist_ok=True)
    for f in tools.FONTS.glob("*.ttf"):
        if not (dst / f.name).exists():
            shutil.copy(f, dst / f.name)
    return "fonts"


def _rgb(hexrgb):
    h = hexrgb.lstrip("#").rjust(6, "0")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _caption_image(toks, hi, sub, size, path):
    """Desenha uma legenda (com a palavra falada destacada) em PNG transparente."""
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    scale = h / 1080 if w > h else w / 1080
    fs = max(12, int(sub.get("size", 56) * scale))
    font = ImageFont.truetype(tools.font(sub.get("font", "").endswith("Serif")) or tools.font(), fs)
    stroke = max(2, fs // 14)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    space = d.textlength(" ", font=font)
    lines, cur, cur_w = [], [], 0.0
    for i, t in enumerate(toks):  # quebra de linha pela largura
        tw = d.textlength(t, font=font)
        if cur and cur_w + space + tw > w * 0.86:
            lines.append(cur)
            cur, cur_w = [], 0.0
        cur.append((i, t, tw))
        cur_w += (space if len(cur) > 1 else 0) + tw
    if cur:
        lines.append(cur)
    lh = int(fs * 1.25)
    total = lh * len(lines)
    y = (h - total) // 2 if sub.get("pos") == "center" else h - int(h * 0.08) - total
    color, hl, outline = _rgb(sub.get("color", "FFFFFF")), _rgb(sub.get("highlight", "FFD400")), \
        _rgb(sub.get("outline", "000000"))
    for line in lines:
        lw = sum(tw for _, _, tw in line) + space * (len(line) - 1)
        x = (w - lw) / 2
        if sub.get("box"):
            d.rectangle([x - fs * .3, y - fs * .1, x + lw + fs * .3, y + lh], fill=(0, 0, 0, 150))
        for i, t, tw in line:
            d.text((x, y), t, font=font, fill=hl if i == hi else color, stroke_width=stroke, stroke_fill=outline)
            x += tw + space
        y += lh
    im.save(path)


def render_captions(cues_json, cwd):
    """Cria um vídeo transparente só com as legendas (usado quando o ffmpeg não tem libass)."""
    data = json.loads(Path(cues_json).read_text(encoding="utf-8"))
    size, sub, cues = tuple(data["size"]), data["sub"], data["cues"]
    cap_dir = Path(cwd) / "caps"
    cap_dir.mkdir(exist_ok=True)
    from PIL import Image
    Image.new("RGBA", size, (0, 0, 0, 0)).save(cap_dir / "vazio.png")
    lines, t = [], 0.0
    for i, c in enumerate(cues):
        if c["start"] > t + 0.001:
            lines += ["file 'caps/vazio.png'", f"duration {c['start'] - t:.3f}"]
        name = f"caps/c{i:05d}.png"
        _caption_image(c["toks"], c["hi"], sub, size, Path(cwd) / name)
        dur = max(0.04, c["end"] - max(c["start"], t))
        lines += [f"file '{name}'", f"duration {dur:.3f}"]
        t = max(c["start"], t) + dur
    lines += ["file 'caps/vazio.png'", "duration 1.000", "file 'caps/vazio.png'"]
    (Path(cwd) / "caps.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "caps.txt",
         "-vf", f"fps={FPS},format=rgba", "-c:v", "png", "legenda_overlay.mov"], cwd=cwd)
    shutil.rmtree(cap_dir, ignore_errors=True)
    (Path(cwd) / "caps.txt").unlink()
    return "legenda_overlay.mov"


def final_mux(video, audio, ass_name, out, cwd):
    if not tools.has_filter("subtitles"):
        overlay = render_captions(Path(cwd) / Path(ass_name).with_suffix(".cues.json"), cwd)
        run([tools.ffmpeg(), "-y", "-loglevel", "error", "-i", Path(video).name, "-i", overlay,
             "-i", Path(audio).name, "-filter_complex",
             "[0:v][1:v]overlay=0:0:eof_action=pass:format=auto,format=yuv420p[v]",
             "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-c:a", "copy", "-shortest", "-movflags", "+faststart", Path(out).name], cwd=cwd)
        (Path(cwd) / overlay).unlink(missing_ok=True)
        return out
    fdir = _fonts_here(cwd)
    run([tools.ffmpeg(), "-y", "-loglevel", "error", "-i", Path(video).name, "-i", Path(audio).name,
         "-vf", f"subtitles={ass_name}:fontsdir={fdir}", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset",
         "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
         "-movflags", "+faststart", Path(out).name], cwd=cwd)
    return out


def slug(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "video").encode("ascii", "ignore").decode()
    s = re.sub(r"[^\w\s-]", "", (s or "video").lower())
    return re.sub(r"[\s_-]+", "-", s).strip("-")[:40] or "video"

