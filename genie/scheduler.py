"""Fila: upload agendado em vários canais, verificada a cada 10 minutos."""
import threading
import time
import traceback
from datetime import datetime, timedelta

from . import db, molds, produce, youtube

_thread = None
_wake = threading.Event()
state = {"last_check": None, "next_check": None, "running": False}


def enqueue(video_id, channel_id=None, publish_at=None, privacy="public"):
    v = produce.get_video(video_id)
    if not v or v["status"] != "ready":
        raise ValueError("O vídeo precisa estar pronto para entrar na fila.")
    mold = molds.get_mold(v["mold_id"]) if v.get("mold_id") else None
    channel_id = channel_id or (mold or {}).get("channel_id")
    if not channel_id:
        ch = db.q1("SELECT id FROM channels ORDER BY id LIMIT 1")
        if not ch:
            raise ValueError("Conecte um canal (ou crie um canal demo) antes de agendar.")
        channel_id = ch["id"]
    publish_at = publish_at or v.get("suggested_at") or (molds.next_slot(mold) if mold else None)
    if not publish_at:
        publish_at = (datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    datetime.strptime(publish_at, "%Y-%m-%d %H:%M")  # valida o formato
    db.ex("UPDATE queue SET status='canceled' WHERE video_id=? AND status IN ('pending','error')", (video_id,))
    qid = db.insert("queue", {"video_id": int(video_id), "channel_id": int(channel_id),
                              "publish_at": publish_at, "privacy": privacy, "updated_at": time.time()})
    return get_item(qid)


def get_item(qid):
    return db.q1("SELECT q.*, v.title, v.thumb_path, c.title AS channel_title FROM queue q "
                 "LEFT JOIN videos v ON v.id=q.video_id LEFT JOIN channels c ON c.id=q.channel_id "
                 "WHERE q.id=?", (qid,))


def list_queue(include_done=True):
    sql = ("SELECT q.*, v.title, v.thumb_path, c.title AS channel_title FROM queue q "
           "LEFT JOIN videos v ON v.id=q.video_id LEFT JOIN channels c ON c.id=q.channel_id ")
    if not include_done:
        sql += "WHERE q.status IN ('pending','uploading','error') "
    return db.q(sql + "ORDER BY q.publish_at")


def cancel(qid):
    db.update("queue", int(qid), {"status": "canceled", "updated_at": time.time()})


def reschedule(qid, publish_at, channel_id=None):
    datetime.strptime(publish_at, "%Y-%m-%d %H:%M")
    data = {"publish_at": publish_at, "status": "pending", "error": None, "updated_at": time.time()}
    if channel_id:
        data["channel_id"] = int(channel_id)
    db.update("queue", int(qid), data)
    return get_item(qid)


def due_items(now=None):
    now = now or datetime.now()
    lead = timedelta(hours=float(db.get("upload_lead_hours") or 2))
    out = []
    for it in db.q("SELECT * FROM queue WHERE status IN ('pending','error') AND attempts < 5"):
        when = datetime.strptime(it["publish_at"], "%Y-%m-%d %H:%M")
        if when - lead <= now:
            out.append(it)
    return out


def process(now=None):
    """Envia tudo que está na hora. Devolve um resumo."""
    done, failed = 0, 0
    for it in due_items(now):
        ch = db.q1("SELECT * FROM channels WHERE id=?", (it["channel_id"],))
        v = produce.get_video(it["video_id"])
        if not ch or not v:
            db.update("queue", it["id"], {"status": "error", "error": "Canal ou vídeo removido.",
                                          "attempts": 99})
            failed += 1
            continue
        # reserva o item de forma atômica (evita envio duplicado entre processos)
        with db._lock:
            cur = db.conn().execute("UPDATE queue SET status='uploading', updated_at=? WHERE id=? "
                                    "AND status IN ('pending','error')", (time.time(), it["id"]))
            db.conn().commit()
        if cur.rowcount != 1:
            continue
        try:
            yt_id = youtube.upload(ch, v, it["publish_at"], it.get("privacy") or "public")
            db.update("queue", it["id"], {"status": "done", "yt_video_id": yt_id, "error": None,
                                          "updated_at": time.time()})
            done += 1
        except Exception as e:  # noqa: BLE001
            db.update("queue", it["id"], {"status": "error", "error": str(e)[:500],
                                          "attempts": it["attempts"] + 1, "updated_at": time.time()})
            failed += 1
    state["last_check"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {"uploaded": done, "failed": failed}


def _loop():
    while True:
        state["running"] = True
        try:
            process()
            from . import autopilot
            autopilot.tick()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        state["running"] = False
        mins = float(db.get("queue_interval_min") or 10)
        state["next_check"] = (datetime.now() + timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M:%S")
        _wake.wait(mins * 60)
        _wake.clear()


def recover_stale():
    """Itens presos em 'enviando' (app fechado no meio do upload) viram erro para revisão manual."""
    db.ex("UPDATE queue SET status='error', attempts=99, error=? WHERE status='uploading' AND updated_at < ?",
          ("Upload interrompido. Confira no YouTube Studio e remarque se precisar.", time.time() - 3600))


def start():
    global _thread
    if _thread is None:
        recover_stale()
        _thread = threading.Thread(target=_loop, daemon=True, name="genie-fila")
        _thread.start()


def wake():
    _wake.set()
