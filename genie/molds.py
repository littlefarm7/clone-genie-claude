"""Moldes: o perfil de cada canal."""
from datetime import datetime, timedelta

from . import db

FIELDS = ["name", "niche", "tone", "language", "style", "thumb_style", "product", "voice", "channel_id",
          "schedule_times", "format", "duration_min", "autopilot", "videos_per_day", "notes"]

VOICES = {
    "pt-BR": ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural"],
    "pt-PT": ["pt-PT-DuarteNeural", "pt-PT-RaquelNeural"],
    "en-US": ["en-US-GuyNeural", "en-US-AriaNeural", "en-US-ChristopherNeural", "en-US-JennyNeural"],
    "es-ES": ["es-ES-AlvaroNeural", "es-ES-ElviraNeural"],
    "es-MX": ["es-MX-JorgeNeural", "es-MX-DaliaNeural"],
    "fr-FR": ["fr-FR-HenriNeural", "fr-FR-DeniseNeural"],
    "de-DE": ["de-DE-ConradNeural", "de-DE-KatjaNeural"],
    "it-IT": ["it-IT-DiegoNeural", "it-IT-ElsaNeural"],
}

THUMB_STYLES = {
    "impacto": "Texto gigante amarelo com contorno preto",
    "misterio": "Escuro, texto branco, brilho vermelho",
    "clean": "Faixa sólida e texto limpo",
    "neon": "Texto neon com brilho",
}


def _norm(data):
    out = {k: data[k] for k in FIELDS if k in data}
    if "schedule_times" in out and isinstance(out["schedule_times"], str):
        out["schedule_times"] = [t.strip() for t in out["schedule_times"].split(",") if t.strip()]
    for k in ("autopilot", "videos_per_day", "channel_id"):
        if k in out and out[k] not in (None, ""):
            out[k] = int(out[k])
        elif k in out:
            out[k] = None
    if "duration_min" in out and out["duration_min"] not in (None, ""):
        out["duration_min"] = float(out["duration_min"])
    return out


def _row(r):
    if r:
        r["schedule_times"] = db.loads(r["schedule_times"], [])
    return r


def list_molds():
    return [_row(r) for r in db.q("SELECT * FROM molds ORDER BY id")]


def get_mold(mid):
    return _row(db.q1("SELECT * FROM molds WHERE id=?", (int(mid),)))


def create_mold(data):
    d = _norm(data)
    if not d.get("name"):
        raise ValueError("O molde precisa de um nome.")
    d.setdefault("voice", VOICES.get(d.get("language", "pt-BR"), VOICES["pt-BR"])[0])
    d.setdefault("schedule_times", ["12:00", "18:00"])
    return get_mold(db.insert("molds", d))


def update_mold(mid, data):
    db.update("molds", int(mid), _norm(data))
    return get_mold(mid)


def delete_mold(mid):
    db.ex("DELETE FROM molds WHERE id=?", (int(mid),))


def next_slot(mold, taken=None, now=None):
    """Próximo horário livre do molde (texto 'YYYY-MM-DD HH:MM', hora local)."""
    now = now or datetime.now()
    times = sorted(mold.get("schedule_times") or ["12:00"])
    if taken is None:
        taken = {r["publish_at"] for r in db.q(
            "SELECT q.publish_at FROM queue q JOIN videos v ON v.id=q.video_id "
            "WHERE v.mold_id=? AND q.status!='canceled'", (mold["id"],))} if mold.get("id") else set()
        taken |= {r["suggested_at"] for r in db.q(
            "SELECT suggested_at FROM videos WHERE mold_id=? AND suggested_at IS NOT NULL "
            "AND id NOT IN (SELECT video_id FROM queue)", (mold.get("id"),))}
    for day in range(0, 60):
        d = (now + timedelta(days=day)).date()
        for t in times:
            try:
                hh, mm = (int(x) for x in t.split(":"))
            except ValueError:
                continue
            cand = datetime(d.year, d.month, d.day, hh, mm)
            s = cand.strftime("%Y-%m-%d %H:%M")
            if cand > now + timedelta(minutes=30) and s not in taken:
                return s
    return (now + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
