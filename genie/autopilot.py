"""Piloto automático: todo dia caça temas, escreve, desenha cenas, produz e agenda."""
import threading
import time
from datetime import date, datetime

from . import ai, db, hunt, molds, produce, scheduler

_lock = threading.Lock()


def _log(run_id, msg):
    row = db.q1("SELECT log FROM agent_runs WHERE id=?", (run_id,))
    db.update("agent_runs", run_id, {"log": (row["log"] or "") + time.strftime("[%H:%M:%S] ") + msg + "\n"})


def _new_run(mold_id):
    return db.insert("agent_runs", {"mold_id": int(mold_id), "day": date.today().isoformat(),
                                    "status": "waiting", "log": ""})


def run_mold(mold_id, count=None, rid=None):
    """Executa um ciclo completo para um molde. Devolve o id da execução."""
    mold = molds.get_mold(mold_id)
    if not mold:
        raise ValueError("Molde não encontrado.")
    count = int(count or mold.get("videos_per_day") or 1)
    rid = rid or _new_run(mold["id"])
    db.update("agent_runs", rid, {"status": "running"})
    try:
        if not ai.available():
            _log(rid, "Sem chave da Anthropic (ou modo demonstração): usando geradores offline.")
        _log(rid, f"Caçando outliers no nicho '{mold['niche']}'...")
        res = hunt.search(mold.get("niche") or mold["name"], days=30, min_score=2,
                          language=mold.get("language") or "")
        _log(rid, f"{len(res['results'])} outliers encontrados.")
        topics = ai.pick_topics(mold, res["results"], count)
        _log(rid, "Temas: " + " | ".join(topics))
        for i, t in enumerate(topics):
            ref = res["results"][i]["title"] if i < len(res["results"]) else None
            _log(rid, f"Produzindo: {t}")
            v = produce.produce(mold["id"], t, reference=ref)
            try:
                item = scheduler.enqueue(v["id"])
                _log(rid, f"Agendado para {item['publish_at']} em '{item['channel_title']}'.")
            except ValueError as e:
                _log(rid, f"Vídeo pronto, mas não agendado: {e}")
        db.update("agent_runs", rid, {"status": "done"})
    except Exception as e:  # noqa: BLE001
        _log(rid, f"ERRO: {e}")
        db.update("agent_runs", rid, {"status": "error"})
    return rid


def run_async(mold_id, count=None):
    if not molds.get_mold(mold_id):
        raise ValueError("Molde não encontrado.")
    rid = _new_run(mold_id)

    def work():
        with _lock:
            run_mold(mold_id, count, rid)
    threading.Thread(target=work, daemon=True).start()
    return rid


def tick(now=None):
    """Chamado pela fila a cada verificação: roda os moldes com piloto ligado uma vez por dia."""
    if db.get("autopilot_enabled") != "1":
        return []
    now = now or datetime.now()
    hh, mm = (int(x) for x in (db.get("autopilot_hour") or "06:00").split(":"))
    if (now.hour, now.minute) < (hh, mm):
        return []
    started = []
    for m in molds.list_molds():
        if not m.get("autopilot"):
            continue
        if db.q1("SELECT id FROM agent_runs WHERE mold_id=? AND day=?", (m["id"], now.date().isoformat())):
            continue
        run_async(m["id"])
        started.append(m["id"])
    return started


def runs(limit=30):
    return db.q("SELECT r.*, m.name AS mold_name FROM agent_runs r LEFT JOIN molds m ON m.id=r.mold_id "
                "ORDER BY r.id DESC LIMIT ?", (limit,))
