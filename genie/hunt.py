"""Caçada: encontra vídeos outliers (muito acima da média do canal) num nicho."""
import hashlib
import json
import random
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import db

API = "https://www.googleapis.com/youtube/v3/"


class HuntError(Exception):
    pass


def _get(path, **params):
    params["key"] = db.get("youtube_api_key")
    url = API + path + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="ignore")[:300]
        raise HuntError(f"YouTube API {e.code}: {body}") from e
    except urllib.error.URLError as e:
        raise HuntError(f"Sem conexão com o YouTube: {e.reason}") from e


def _iso_duration(s):
    import re
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return 0
    h, mi, se = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + se


def score(video_views, channel_views, channel_videos):
    """Quantas vezes o vídeo superou a média de views por vídeo do canal."""
    avg = channel_views / max(channel_videos, 1)
    return round(video_views / max(avg, 1), 1), int(avg)


def search(niche, days=30, min_score=3.0, max_results=50, language="", video_type="any",
           min_views=1000):
    """Busca vídeos do nicho e calcula o múltiplo de outlier de cada um."""
    niche = (niche or "").strip()
    if not niche:
        raise HuntError("Informe um nicho.")
    if db.demo() or not db.get("youtube_api_key"):
        results = demo_results(niche, days)
    else:
        results = _search_api(niche, days, max_results, language, video_type)
    results = [r for r in results if r["score"] >= float(min_score) and r["views"] >= int(min_views)]
    results.sort(key=lambda r: r["score"], reverse=True)
    hid = db.insert("hunts", {"niche": niche, "results": results,
                              "params": {"days": days, "min_score": min_score, "language": language,
                                         "video_type": video_type}})
    return {"id": hid, "niche": niche, "results": results, "demo": db.demo() or not db.get("youtube_api_key")}


def _search_api(niche, days, max_results, language, video_type):
    after = (datetime.now(timezone.utc) - timedelta(days=int(days))).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = dict(part="snippet", q=niche, type="video", order="viewCount", publishedAfter=after,
                  maxResults=min(int(max_results), 50))
    if language:
        params["relevanceLanguage"] = language.split("-")[0]
    if video_type == "short":
        params["videoDuration"] = "short"
    elif video_type == "long":
        params["videoDuration"] = "medium"
    found = _get("search", **params).get("items", [])
    ids = [i["id"]["videoId"] for i in found if i.get("id", {}).get("videoId")]
    if not ids:
        return []
    vids = _get("videos", part="snippet,statistics,contentDetails", id=",".join(ids)).get("items", [])
    ch_ids = list({v["snippet"]["channelId"] for v in vids})
    chans = {}
    for i in range(0, len(ch_ids), 50):
        for c in _get("channels", part="statistics,snippet", id=",".join(ch_ids[i:i + 50])).get("items", []):
            chans[c["id"]] = c
    out = []
    for v in vids:
        st, sn = v.get("statistics", {}), v["snippet"]
        ch = chans.get(sn["channelId"], {})
        cst = ch.get("statistics", {})
        views = int(st.get("viewCount", 0))
        s, avg = score(views, int(cst.get("viewCount", 0)), int(cst.get("videoCount", 1)))
        subs = int(cst.get("subscriberCount", 0) or 0)
        out.append({
            "video_id": v["id"], "title": sn["title"], "channel": sn["channelTitle"],
            "channel_id": sn["channelId"], "published_at": sn["publishedAt"],
            "thumb": sn["thumbnails"].get("high", sn["thumbnails"].get("default", {})).get("url"),
            "views": views, "likes": int(st.get("likeCount", 0) or 0),
            "comments": int(st.get("commentCount", 0) or 0),
            "channel_avg": avg, "channel_subs": subs, "score": s,
            "views_per_sub": round(views / max(subs, 1), 2),
            "duration": _iso_duration(v.get("contentDetails", {}).get("duration")),
            "url": f"https://www.youtube.com/watch?v={v['id']}",
        })
    return out


def demo_results(niche, days=30):
    rnd = random.Random(hashlib.md5(niche.lower().encode()).hexdigest())
    templates = ["O segredo de {n} que ninguém te contou", "Por que {n} está mudando tudo",
                 "A verdade assustadora sobre {n}", "{n}: o caso que intrigou o mundo",
                 "Eu estudei {n} por 30 dias e descobri isto", "10 fatos sobre {n} que parecem mentira",
                 "O maior erro da história de {n}", "Como {n} enganou milhões de pessoas",
                 "O fim de {n}? Especialistas explicam", "A história proibida de {n}",
                 "{n} explicado em 8 minutos", "Ninguém estava pronto para {n}"]
    channels = ["Mistérios Ocultos", "Fatos Dark", "Arquivo X BR", "Mente Curiosa", "Canal Sombra",
                "Histórias Reais", "Top Curiosidades", "Documentando"]
    out = []
    now = time.time()
    for i, t in enumerate(templates):
        avg = rnd.randint(2000, 60000)
        mult = round(rnd.choice([0.6, 1.2, 2.5, 3.4, 5.1, 7.8, 12.3, 21.0, 4.2, 9.6]), 1)
        views = int(avg * mult)
        subs = rnd.randint(3000, 400000)
        vid = hashlib.md5(f"{niche}{i}".encode()).hexdigest()[:11]
        pub = datetime.fromtimestamp(now - rnd.randint(1, int(days)) * 86400, timezone.utc)
        out.append({
            "video_id": vid, "title": t.format(n=niche), "channel": rnd.choice(channels),
            "channel_id": "demo" + vid[:6], "published_at": pub.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "thumb": "", "views": views, "likes": views // rnd.randint(20, 60),
            "comments": views // rnd.randint(200, 900), "channel_avg": avg, "channel_subs": subs,
            "score": mult, "views_per_sub": round(views / subs, 2),
            "duration": rnd.choice([45, 58, 420, 610, 780, 1200]),
            "url": f"https://www.youtube.com/watch?v={vid}", "demo": True,
        })
    return out


def history(limit=20):
    rows = db.q("SELECT id,niche,params,created_at,results FROM hunts ORDER BY id DESC LIMIT ?", (limit,))
    for r in rows:
        res = db.loads(r.pop("results"), [])
        r["count"] = len(res)
        r["top"] = res[:3]
        r["params"] = db.loads(r["params"], {})
    return rows


def get_hunt(hid):
    r = db.q1("SELECT * FROM hunts WHERE id=?", (hid,))
    if r:
        r["results"] = db.loads(r["results"], [])
        r["params"] = db.loads(r["params"], {})
    return r
