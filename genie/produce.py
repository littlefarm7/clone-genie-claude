"""Produzir: roteiro → narração → cenas → edição → legendas → música → thumbnail → metadados."""
import json
import threading
import time
import traceback
from pathlib import Path

from . import ai, db, media, molds, styles


def _log(vid, msg):
    row = db.q1("SELECT log FROM videos WHERE id=?", (vid,))
    db.update("videos", vid, {"log": (row["log"] if row else "") + time.strftime("[%H:%M:%S] ") + msg + "\n"})


def produce(mold_id, topic, style_key=None, job_id=None, reference=None, scenes_limit=None):
    """Produz um vídeo completo e devolve o registro do vídeo."""
    media.ensure_ffmpeg()
    mold = molds.get_mold(mold_id)
    if not mold:
        raise ValueError("Molde não encontrado.")
    style = styles.get_style(style_key or mold.get("style") or "documentario")
    size = media.size_for(mold)
    vid = db.insert("videos", {"mold_id": mold["id"], "topic": topic, "status": "producing",
                               "style": style["key"]})
    folder = db.OUT / f"{vid:05d}-{media.slug(topic)}"
    folder.mkdir(parents=True, exist_ok=True)
    step = lambda p, m: (db.job_set(job_id, progress=p, message=m), _log(vid, m))  # noqa: E731
    try:
        step(0.05, "Escrevendo roteiro...")
        script = ai.write_script(topic, mold, reference)
        scenes = script["scenes"][:scenes_limit] if scenes_limit else script["scenes"]
        (folder / "roteiro.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
        db.update("videos", vid, {"script": script, "title": script["title"][:100],
                                  "description": script.get("description", ""), "tags": script.get("tags", [])})
        _log(vid, f"Roteiro: {len(scenes)} cenas (origem: {script.get('source')}).")

        clips, audios, all_words, t0 = [], [], [], 0.0
        tts_src = set()
        for i, sc in enumerate(scenes):
            frac = 0.1 + 0.65 * i / max(1, len(scenes))
            step(frac, f"Cena {i + 1}/{len(scenes)}: narração, desenho e animação")
            mp3, words, src = media.tts(sc["narration"], mold.get("voice"), folder / f"n{i:02d}.mp3",
                                        style.get("rate", "+0%"))
            tts_src.add(src)
            adur = media.duration(mp3)
            seconds = adur + 0.35
            if not words:
                words = media.estimate_words(sc["narration"], adur)
            all_words += [{"w": w["w"], "start": w["start"] + t0, "end": w["end"] + t0} for w in words]
            wav = media.fit_audio(mp3, seconds, folder / f"n{i:02d}.wav")
            svg = ai.scene_svg(sc, mold, style["palette"], size, i)
            png = media.svg_to_png(svg, folder / f"cena{i:02d}.png", size)
            clip = media.render_clip(png, folder / f"c{i:02d}.mp4", seconds, style, size, i)
            clips.append(clip)
            audios.append(wav)
            t0 += seconds
        _log(vid, f"Narração: {', '.join(sorted(tts_src))}.")

        step(0.78, "Montando vídeo e áudio...")
        media.concat(clips, folder / "video_mudo.mp4", folder)
        media.concat(audios, folder / "narracao.wav", folder)
        music, msrc = media.music_track(style.get("music", "dark"), t0, folder / "musica.wav")
        _log(vid, f"Música: {msrc}.")
        media.mix_audio(folder / "narracao.wav", music, style.get("music_vol", 0.12), folder / "audio.m4a")

        step(0.86, "Legendas...")
        media.build_subtitles(all_words, style, size, folder / "legenda.ass", folder / "legenda.srt")

        step(0.9, "Renderizando versão final...")
        final = folder / "final.mp4"
        media.final_mux(folder / "video_mudo.mp4", folder / "audio.m4a", "legenda.ass", final, folder)

        step(0.96, "Thumbnail e metadados...")
        thumb = media.thumbnail(folder / "cena00.png", script.get("thumbnail_text") or topic,
                                mold.get("thumb_style") or "impacto", folder / "thumb.jpg", style["palette"])
        slot = molds.next_slot(mold)
        for f in folder.glob("c[0-9]*.mp4"):
            f.unlink()
        for f in list(folder.glob("n[0-9]*.wav")) + list(folder.glob("*_list.txt")):
            f.unlink()
        db.update("videos", vid, {"status": "ready", "video_path": str(final), "thumb_path": str(thumb),
                                  "srt_path": str(folder / "legenda.srt"), "duration": round(t0, 1),
                                  "suggested_at": slot})
        _log(vid, f"Pronto! {t0:.0f}s. Horário sugerido: {slot}.")
        db.job_set(job_id, status="done", progress=1, message="Vídeo pronto", result={"video_id": vid})
        return get_video(vid)
    except Exception as e:  # noqa: BLE001
        db.update("videos", vid, {"status": "error"})
        _log(vid, f"ERRO: {e}")
        db.job_set(job_id, status="error", message=str(e)[:500])
        traceback.print_exc()
        raise


def produce_async(mold_id, topic, style_key=None, reference=None):
    job = db.job_new("produce", f"Produzindo: {topic}")

    def work():
        try:
            produce(mold_id, topic, style_key, job, reference)
        except Exception:  # noqa: BLE001 - erro já registrado no job
            pass
    threading.Thread(target=work, daemon=True).start()
    return job


def batch_async(mold_id, topics, style_key=None, auto_schedule=False):
    """Produz vários vídeos em sequência (um tema por linha)."""
    topics = [t.strip() for t in topics if t and t.strip()]
    if not topics:
        raise ValueError("Informe pelo menos um tema.")
    job = db.job_new("batch", f"Lote com {len(topics)} vídeos")

    def work():
        done = []
        for i, t in enumerate(topics):
            db.job_set(job, progress=i / len(topics), message=f"Vídeo {i + 1}/{len(topics)}: {t}")
            try:
                v = produce(mold_id, t, style_key)
                done.append(v["id"])
                if auto_schedule:
                    from . import scheduler
                    scheduler.enqueue(v["id"])
            except Exception as e:  # noqa: BLE001
                db.job_set(job, message=f"Falhou '{t}': {e}"[:300])
        db.job_set(job, status="done", progress=1, message=f"Lote concluído: {len(done)}/{len(topics)}",
                   result={"video_ids": done})
    threading.Thread(target=work, daemon=True).start()
    return job


def _row(v):
    if not v:
        return v
    v["tags"] = db.loads(v["tags"], [])
    v["script"] = db.loads(v["script"], {})
    for k in ("video_path", "thumb_path", "srt_path"):
        p = v.get(k)
        v[k.replace("_path", "_url")] = ("/media/" + str(Path(p).relative_to(db.OUT))) if p else None
    q = db.q1("SELECT id,status,publish_at FROM queue WHERE video_id=? ORDER BY id DESC", (v["id"],))
    v["queue"] = q
    return v


def get_video(vid):
    return _row(db.q1("SELECT * FROM videos WHERE id=?", (int(vid),)))


def list_videos(limit=100, mold_id=None):
    if mold_id:
        rows = db.q("SELECT * FROM videos WHERE mold_id=? ORDER BY id DESC LIMIT ?", (int(mold_id), limit))
    else:
        rows = db.q("SELECT * FROM videos ORDER BY id DESC LIMIT ?", (limit,))
    out = [_row(r) for r in rows]
    for r in out:
        r.pop("script", None)
    return out


def update_video(vid, data):
    allowed = {k: data[k] for k in ("title", "description", "tags", "suggested_at") if k in data}
    if isinstance(allowed.get("tags"), str):
        allowed["tags"] = [t.strip() for t in allowed["tags"].split(",") if t.strip()]
    db.update("videos", int(vid), allowed)
    return get_video(vid)


def delete_video(vid):
    v = get_video(vid)
    if v and v.get("video_path"):
        import shutil
        shutil.rmtree(Path(v["video_path"]).parent, ignore_errors=True)
    db.ex("DELETE FROM queue WHERE video_id=?", (int(vid),))
    db.ex("DELETE FROM videos WHERE id=?", (int(vid),))
