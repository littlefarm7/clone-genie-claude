"""Painel: views, inscritos e AdSense por canal, mais vendas e parcerias lançadas à mão."""
import time
from datetime import date, timedelta

from . import db, youtube


def refresh(days=30):
    out = {}
    for ch in db.q("SELECT * FROM channels"):
        try:
            out[ch["title"]] = youtube.fetch_stats(ch, days)
        except Exception as e:  # noqa: BLE001
            out[ch["title"]] = f"erro: {e}"
    return out


def add_income(kind, amount, description="", channel_id=None, day=None):
    if kind not in ("venda", "parceria"):
        raise ValueError("Tipo deve ser 'venda' ou 'parceria'.")
    return db.insert("incomes", {"kind": kind, "amount": float(amount), "description": description,
                                 "channel_id": int(channel_id) if channel_id else None,
                                 "day": day or date.today().isoformat()})


def delete_income(iid):
    db.ex("DELETE FROM incomes WHERE id=?", (int(iid),))


def summary(days=30):
    since = (date.today() - timedelta(days=days)).isoformat()
    channels = []
    for ch in db.q("SELECT id,title,demo FROM channels ORDER BY id"):
        rows = db.q("SELECT day,views,subs,revenue FROM stats WHERE channel_id=? AND day>=? ORDER BY day",
                    (ch["id"], since))
        inc = db.q("SELECT kind, SUM(amount) s FROM incomes WHERE channel_id=? AND day>=? GROUP BY kind",
                   (ch["id"], since))
        incd = {r["kind"]: r["s"] or 0 for r in inc}
        channels.append({
            **ch, "series": rows,
            "views": sum(r["views"] for r in rows),
            "subs": rows[-1]["subs"] if rows else 0,
            "subs_gained": (rows[-1]["subs"] - rows[0]["subs"]) if len(rows) > 1 else 0,
            "adsense": round(sum(r["revenue"] for r in rows), 2),
            "sales": round(incd.get("venda", 0), 2), "partnerships": round(incd.get("parceria", 0), 2),
            "videos": db.q1("SELECT COUNT(*) n FROM queue WHERE channel_id=? AND status='done'",
                            (ch["id"],))["n"],
        })
    incomes = db.q("SELECT i.*, c.title AS channel_title FROM incomes i LEFT JOIN channels c "
                   "ON c.id=i.channel_id ORDER BY i.day DESC, i.id DESC LIMIT 200")
    unassigned = db.q("SELECT kind, SUM(amount) s FROM incomes WHERE channel_id IS NULL AND day>=? "
                      "GROUP BY kind", (since,))
    ua = {r["kind"]: r["s"] or 0 for r in unassigned}
    totals = {
        "views": sum(c["views"] for c in channels), "subs": sum(c["subs"] for c in channels),
        "adsense": round(sum(c["adsense"] for c in channels), 2),
        "sales": round(sum(c["sales"] for c in channels) + ua.get("venda", 0), 2),
        "partnerships": round(sum(c["partnerships"] for c in channels) + ua.get("parceria", 0), 2),
    }
    totals["revenue"] = round(totals["adsense"] + totals["sales"] + totals["partnerships"], 2)
    counts = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM videos GROUP BY status")}
    qcounts = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM queue GROUP BY status")}
    return {"days": days, "channels": channels, "totals": totals, "incomes": incomes,
            "videos": counts, "queue": qcounts, "generated_at": time.time()}
