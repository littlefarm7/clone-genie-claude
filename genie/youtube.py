"""API oficial do YouTube: OAuth, upload agendado, thumbnail, legenda e estatísticas."""
import hashlib
import json
import secrets
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import db

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3/"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.force-ssl",
          "https://www.googleapis.com/auth/yt-analytics.readonly",
          "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"]

_states = {}


class YTError(Exception):
    pass


def _req(url, data=None, headers=None, method=None, raw=False, timeout=60):
    headers = dict(headers or {})
    body = data
    if isinstance(data, dict):
        body = json.dumps(data).encode()
        headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r if raw else json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise YTError(f"Google {e.code}: {e.read().decode(errors='ignore')[:400]}") from e
    except urllib.error.URLError as e:
        raise YTError(f"Sem conexão com o Google: {e.reason}") from e


# ------------------------------------------------------------------ OAuth
def auth_url(redirect_uri):
    cid = db.get("google_client_id")
    if not cid or not db.get("google_client_secret"):
        raise YTError("Cadastre o Client ID e o Client Secret do Google em Configurações.")
    state = secrets.token_urlsafe(16)
    _states[state] = (redirect_uri, time.time())
    return AUTH + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent select_account",
        "include_granted_scopes": "true", "state": state})


def handle_callback(code, state):
    if state not in _states:
        raise YTError("Estado OAuth inválido. Tente conectar de novo.")
    redirect_uri, _ = _states.pop(state)
    tok = _req(TOKEN, urllib.parse.urlencode({
        "code": code, "client_id": db.get("google_client_id"),
        "client_secret": db.get("google_client_secret"), "redirect_uri": redirect_uri,
        "grant_type": "authorization_code"}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    me = _req(API + "channels?part=snippet,statistics&mine=true",
              headers={"Authorization": f"Bearer {tok['access_token']}"})
    items = me.get("items") or []
    if not items:
        raise YTError("Esta conta Google não tem canal no YouTube.")
    ch = items[0]
    existing = db.q1("SELECT id FROM channels WHERE yt_channel_id=?", (ch["id"],))
    data = {"title": ch["snippet"]["title"], "yt_channel_id": ch["id"],
            "thumb": ch["snippet"]["thumbnails"].get("default", {}).get("url"), "token_json": tok, "demo": 0}
    if existing:
        if "refresh_token" not in tok:
            old = db.loads(db.q1("SELECT token_json FROM channels WHERE id=?", (existing["id"],))["token_json"], {})
            tok["refresh_token"] = old.get("refresh_token")
            data["token_json"] = tok
        db.update("channels", existing["id"], data)
        return existing["id"]
    return db.insert("channels", data)


def _token(channel):
    tok = db.loads(channel["token_json"], {})
    if tok.get("expires_at", 0) > time.time():
        return tok["access_token"]
    if not tok.get("refresh_token"):
        raise YTError(f"Canal '{channel['title']}' precisa ser reconectado.")
    new = _req(TOKEN, urllib.parse.urlencode({
        "client_id": db.get("google_client_id"), "client_secret": db.get("google_client_secret"),
        "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})
    tok.update(new)
    tok["expires_at"] = time.time() + int(new.get("expires_in", 3600)) - 60
    db.update("channels", channel["id"], {"token_json": tok})
    return tok["access_token"]


def _auth(channel):
    return {"Authorization": f"Bearer {_token(channel)}"}


# ------------------------------------------------------------------ canais
def list_channels():
    rows = db.q("SELECT id,title,yt_channel_id,thumb,demo,created_at FROM channels ORDER BY id")
    return rows


def add_demo_channel(title):
    return db.insert("channels", {"title": title, "yt_channel_id": "UCdemo" + uuid.uuid4().hex[:16],
                                  "token_json": {}, "demo": 1})


def remove_channel(cid):
    db.ex("DELETE FROM channels WHERE id=?", (int(cid),))


# ------------------------------------------------------------------ upload
def to_rfc3339(local_str):
    """'YYYY-MM-DD HH:MM' (hora local) → RFC3339 UTC."""
    dt = datetime.strptime(local_str, "%Y-%m-%d %H:%M").astimezone()
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def upload(channel, video, publish_at=None, privacy="public"):
    """Envia o vídeo por upload resumível. Se publish_at for futuro, o YouTube publica no horário."""
    if channel.get("demo") or db.demo():
        time.sleep(0.5)
        return "demo_" + hashlib.md5(f"{video['id']}{time.time()}".encode()).hexdigest()[:11]
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": True}
    if publish_at:
        when = datetime.strptime(publish_at, "%Y-%m-%d %H:%M")
        if when > datetime.now() + timedelta(minutes=15):
            status["privacyStatus"] = "private"
            status["publishAt"] = to_rfc3339(publish_at)
    tags = video.get("tags") or []
    meta = {"snippet": {"title": (video.get("title") or video["topic"])[:100],
                        "description": (video.get("description") or "")[:4900],
                        "tags": tags[:30], "categoryId": "27"},
            "status": status}
    path = Path(video["video_path"])
    size = path.stat().st_size
    headers = dict(_auth(channel), **{"X-Upload-Content-Type": "video/mp4",
                                      "X-Upload-Content-Length": str(size)})
    r = _req(UPLOAD + "videos?uploadType=resumable&part=snippet,status", meta, headers, "POST", raw=True)
    location = r.headers["Location"]
    chunk = 8 * 1024 * 1024
    sent = 0
    result = None
    with open(path, "rb") as f:
        while sent < size:
            data = f.read(chunk)
            end = sent + len(data) - 1
            req = urllib.request.Request(location, data=data, method="PUT", headers={
                **_auth(channel), "Content-Length": str(len(data)),
                "Content-Range": f"bytes {sent}-{end}/{size}"})
            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    result = json.loads(resp.read())
            except urllib.error.HTTPError as e:
                if e.code != 308:
                    raise YTError(f"Upload falhou {e.code}: {e.read().decode(errors='ignore')[:300]}") from e
            sent = end + 1
    if not result or "id" not in result:
        raise YTError("Upload terminou sem ID do vídeo.")
    yt_id = result["id"]
    if video.get("thumb_path") and Path(video["thumb_path"]).exists():
        try:
            _req(UPLOAD + f"thumbnails/set?videoId={yt_id}", Path(video["thumb_path"]).read_bytes(),
                 dict(_auth(channel), **{"Content-Type": "image/jpeg"}), "POST")
        except YTError:
            pass  # canais não verificados não podem usar thumbnail personalizada
    if video.get("srt_path") and Path(video["srt_path"]).exists():
        try:
            _caption(channel, yt_id, Path(video["srt_path"]))
        except YTError:
            pass
    return yt_id


def _caption(channel, yt_id, srt):
    boundary = "genie" + uuid.uuid4().hex
    meta = json.dumps({"snippet": {"videoId": yt_id, "language": "pt", "name": "Legenda"}})
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + srt.read_bytes() + \
        f"\r\n--{boundary}--".encode()
    _req(UPLOAD + "captions?uploadType=multipart&part=snippet", body,
         dict(_auth(channel), **{"Content-Type": f"multipart/related; boundary={boundary}"}), "POST")


# ------------------------------------------------------------------ estatísticas
def fetch_stats(channel, days=30):
    """Salva views, inscritos e receita (AdSense) diários do canal."""
    if channel.get("demo") or db.demo():
        return _demo_stats(channel, days)
    end = date.today()
    start = end - timedelta(days=days)
    head = _auth(channel)
    ch = _req(API + "channels?part=statistics&mine=true", headers=head)["items"][0]["statistics"]
    subs_total = int(ch.get("subscriberCount", 0))
    rows = []
    try:
        rep = _req(ANALYTICS + "?" + urllib.parse.urlencode({
            "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
            "metrics": "views,subscribersGained,subscribersLost,estimatedRevenue", "dimensions": "day",
            "sort": "day"}), headers=head)
        rows = rep.get("rows") or []
    except YTError:
        rep = _req(ANALYTICS + "?" + urllib.parse.urlencode({
            "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
            "metrics": "views,subscribersGained,subscribersLost", "dimensions": "day", "sort": "day"}),
            headers=head)
        rows = [r + [0] for r in rep.get("rows") or []]
    net = sum(r[2] - r[3] for r in rows)
    subs = subs_total - net
    for d, views, gained, lost, rev in rows:
        subs += gained - lost
        _save(channel["id"], d, views, subs, rev)
    return len(rows)


def _save(cid, day, views, subs, rev):
    db.ex("INSERT INTO stats(channel_id,day,views,subs,revenue) VALUES(?,?,?,?,?) "
          "ON CONFLICT(channel_id,day) DO UPDATE SET views=excluded.views, subs=excluded.subs, "
          "revenue=excluded.revenue", (cid, day, int(views), int(subs), float(rev)))


def _demo_stats(channel, days):
    import random
    rnd = random.Random(channel["id"] * 7919)
    base = rnd.randint(800, 9000)
    subs = rnd.randint(1000, 50000)
    rpm = rnd.uniform(0.6, 3.5)
    for i in range(days, -1, -1):
        d = (date.today() - timedelta(days=i)).isoformat()
        views = int(base * (1 + (days - i) / days * rnd.uniform(0.2, 1.2)) * rnd.uniform(0.7, 1.3))
        subs += int(views * rnd.uniform(0.002, 0.01))
        _save(channel["id"], d, views, subs, round(views / 1000 * rpm, 2))
    return days + 1
