"""Servidor web (API JSON + interface no navegador)."""
import json
import mimetypes
import re
import shutil
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import (ai, autopilot, dashboard, db, demo, hunt, mcp_server, molds, produce, scheduler, styles,
               tools, youtube)

DESKTOP = {"on": False, "window": False}

ROUTES = []


def route(method, pattern):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn))
        return fn
    return deco


class HTTPError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


# ------------------------------------------------------------------ geral
@route("GET", "/api/status")
def status(h, body, qs):
    import shutil as sh
    try:
        import edge_tts  # noqa: F401
        tts = True
    except ImportError:
        tts = False
    return {"settings": db.all_settings(), "demo": db.demo(), "claude": ai.available(),
            "ffmpeg": tools.has_ffmpeg(), "edge_tts": tts, "scheduler": scheduler.state,
            "desktop": DESKTOP["on"], "native_window": DESKTOP["window"], "data_dir": str(db.DATA),
            "counts": {"molds": len(molds.list_molds()), "channels": len(youtube.list_channels()),
                       "videos": db.q1("SELECT COUNT(*) n FROM videos")["n"],
                       "queue": db.q1("SELECT COUNT(*) n FROM queue WHERE status='pending'")["n"]}}


@route("POST", "/api/settings")
def save_settings(h, body, qs):
    for k, v in (body or {}).items():
        if k not in db.DEFAULTS and k != "resolution":
            continue
        if k in db.SECRET_KEYS and (v is None or str(v).startswith("•")):
            continue  # valor mascarado: não sobrescrever
        db.put(k, v)
    scheduler.wake()
    return db.all_settings()


@route("POST", "/api/demo/seed")
def seed(h, body, qs):
    return demo.seed()


@route("GET", "/api/meta")
def meta(h, body, qs):
    return {"voices": molds.VOICES, "thumb_styles": molds.THUMB_STYLES,
            "styles": [{"key": s["key"], "name": s["name"]} for s in styles.all_styles()]}


@route("POST", "/api/test/claude")
def test_claude(h, body, qs):
    if not db.get("anthropic_key"):
        raise HTTPError(400, "Cadastre a chave da Anthropic primeiro.")
    try:
        old = db.get("demo")
        db.put("demo", "0")
        txt = ai.ask("Responda apenas: OK", max_tokens=200, effort="low")
    finally:
        db.put("demo", old)
    return {"ok": True, "reply": txt[:100]}


# ------------------------------------------------------------------ sistema (app de desktop)
def open_path(target):
    """Abre um endereço ou uma pasta com o programa padrão do sistema."""
    import os
    import subprocess
    import sys
    import webbrowser
    t = str(target)
    if t.startswith(("http://", "https://")):
        webbrowser.open(t)
    elif sys.platform == "win32":
        os.startfile(t)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", t])
    else:
        subprocess.Popen(["xdg-open", t])


@route("POST", "/api/system/open_url")
def sys_open_url(h, body, qs):
    url = str(body.get("url") or "")
    if not url.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        raise HTTPError(400, "Endereço não permitido.")
    open_path(url)
    return {"ok": True}


@route("POST", "/api/system/open_folder")
def sys_open_folder(h, body, qs):
    target = db.DATA
    if body.get("video_id"):
        v = produce.get_video(int(body["video_id"]))
        if v and v.get("video_path"):
            target = Path(v["video_path"]).parent
    elif body.get("which") == "music":
        target = db.MUSIC
    open_path(target)
    return {"ok": True, "path": str(target)}


@route("POST", "/api/system/quit")
def sys_quit(h, body, qs):
    import os
    import threading
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return {"ok": True}


# ------------------------------------------------------------------ caçada
@route("POST", "/api/hunt")
def do_hunt(h, body, qs):
    try:
        return hunt.search(body.get("niche"), int(body.get("days") or 30), float(body.get("min_score") or 3),
                           int(body.get("max_results") or 50), body.get("language") or "",
                           body.get("video_type") or "any", int(body.get("min_views") or 1000))
    except hunt.HuntError as e:
        raise HTTPError(400, str(e)) from e


@route("GET", "/api/hunts")
def hunts(h, body, qs):
    return hunt.history()


@route("GET", r"/api/hunts/(\d+)")
def hunt_get(h, body, qs, hid):
    return hunt.get_hunt(int(hid))


# ------------------------------------------------------------------ moldes
@route("GET", "/api/molds")
def molds_list(h, body, qs):
    return molds.list_molds()


@route("POST", "/api/molds")
def molds_new(h, body, qs):
    return molds.create_mold(body)


@route("PUT", r"/api/molds/(\d+)")
def molds_upd(h, body, qs, mid):
    return molds.update_mold(mid, body)


@route("DELETE", r"/api/molds/(\d+)")
def molds_del(h, body, qs, mid):
    molds.delete_mold(mid)
    return {"ok": True}


@route("GET", r"/api/molds/(\d+)/next_slot")
def molds_slot(h, body, qs, mid):
    return {"slot": molds.next_slot(molds.get_mold(mid))}


# ------------------------------------------------------------------ produzir
@route("POST", "/api/script")
def script(h, body, qs):
    m = molds.get_mold(body.get("mold_id"))
    if not m:
        raise HTTPError(400, "Escolha um molde.")
    return ai.write_script(body.get("topic") or m["niche"], m, body.get("reference"))


@route("POST", "/api/produce")
def do_produce(h, body, qs):
    if not body.get("mold_id") or not body.get("topic"):
        raise HTTPError(400, "Escolha um molde e escreva um tema.")
    return {"job_id": produce.produce_async(int(body["mold_id"]), body["topic"], body.get("style") or None,
                                            body.get("reference"))}


@route("POST", "/api/batch")
def do_batch(h, body, qs):
    topics = body.get("topics")
    if isinstance(topics, str):
        topics = topics.splitlines()
    return {"job_id": produce.batch_async(int(body["mold_id"]), topics, body.get("style") or None,
                                          bool(body.get("auto_schedule")))}


@route("GET", "/api/jobs")
def jobs(h, body, qs):
    return db.q("SELECT * FROM jobs ORDER BY id DESC LIMIT 30")


@route("GET", r"/api/jobs/(\d+)")
def job(h, body, qs, jid):
    j = db.q1("SELECT * FROM jobs WHERE id=?", (int(jid),))
    if not j:
        raise HTTPError(404, "Tarefa não encontrada.")
    j["result"] = db.loads(j["result"], j["result"])
    return j


@route("GET", "/api/videos")
def videos(h, body, qs):
    return produce.list_videos(int(qs.get("limit", 100)), qs.get("mold_id"))


@route("GET", r"/api/videos/(\d+)")
def video(h, body, qs, vid):
    v = produce.get_video(vid)
    if not v:
        raise HTTPError(404, "Vídeo não encontrado.")
    return v


@route("PUT", r"/api/videos/(\d+)")
def video_upd(h, body, qs, vid):
    return produce.update_video(vid, body)


@route("DELETE", r"/api/videos/(\d+)")
def video_del(h, body, qs, vid):
    produce.delete_video(vid)
    return {"ok": True}


# ------------------------------------------------------------------ fila
@route("GET", "/api/queue")
def queue(h, body, qs):
    return {"items": scheduler.list_queue(), "state": scheduler.state,
            "interval": db.get("queue_interval_min"), "lead": db.get("upload_lead_hours")}


@route("POST", "/api/queue")
def queue_add(h, body, qs):
    return scheduler.enqueue(int(body["video_id"]), body.get("channel_id") or None, body.get("publish_at") or None,
                             body.get("privacy") or "public")


@route("PUT", r"/api/queue/(\d+)")
def queue_upd(h, body, qs, qid):
    return scheduler.reschedule(qid, body["publish_at"], body.get("channel_id"))


@route("DELETE", r"/api/queue/(\d+)")
def queue_del(h, body, qs, qid):
    scheduler.cancel(qid)
    return {"ok": True}


@route("POST", "/api/queue/run")
def queue_run(h, body, qs):
    return scheduler.process()


# ------------------------------------------------------------------ canais / OAuth
@route("GET", "/api/channels")
def channels(h, body, qs):
    return youtube.list_channels()


@route("POST", "/api/channels/demo")
def channel_demo(h, body, qs):
    return {"id": youtube.add_demo_channel(body.get("title") or "Canal demo")}


@route("DELETE", r"/api/channels/(\d+)")
def channel_del(h, body, qs, cid):
    youtube.remove_channel(cid)
    return {"ok": True}


@route("GET", "/api/oauth/start")
def oauth_start(h, body, qs):
    host = h.headers.get("Host") or f"localhost:{db.get('port')}"
    host = host.replace("127.0.0.1", "localhost")
    try:
        url = youtube.auth_url(f"http://{host}/oauth/callback")
    except youtube.YTError as e:
        raise HTTPError(400, str(e)) from e
    return {"redirect": url}


@route("GET", "/oauth/callback")
def oauth_cb(h, body, qs):
    if qs.get("error"):
        msg = f"Conexão cancelada: {qs['error']}"
    else:
        try:
            youtube.handle_callback(qs.get("code"), qs.get("state"))
            msg = "Canal conectado com sucesso!"
        except youtube.YTError as e:
            msg = f"Erro: {e}"
    h.send_html(f"<meta charset=utf-8><body style='font-family:sans-serif;background:#0d0f14;color:#eee;"
                f"padding:40px'><h2>{msg}</h2><p><a style='color:#f5c518' href='/#painel'>Voltar ao Genie Dark</a>"
                f"</p><script>setTimeout(()=>location='/#fila',2500)</script>")
    return None


# ------------------------------------------------------------------ painel
@route("GET", "/api/dashboard")
def dash(h, body, qs):
    return dashboard.summary(int(qs.get("days", 30)))


@route("POST", "/api/dashboard/refresh")
def dash_refresh(h, body, qs):
    return dashboard.refresh(int(body.get("days") or 30))


@route("POST", "/api/incomes")
def income_add(h, body, qs):
    return {"id": dashboard.add_income(body.get("kind"), body.get("amount") or 0, body.get("description", ""),
                                       body.get("channel_id") or None, body.get("day") or None)}


@route("DELETE", r"/api/incomes/(\d+)")
def income_del(h, body, qs, iid):
    dashboard.delete_income(iid)
    return {"ok": True}


# ------------------------------------------------------------------ estilos
@route("GET", "/api/styles")
def styles_list(h, body, qs):
    return styles.all_styles()


@route("POST", "/api/styles/reference")
def styles_ref(h, body, qs):
    name = urllib.parse.unquote(h.headers.get("X-Style-Name") or "")
    if isinstance(body, dict) and body.get("path"):
        src = Path(body["path"]).expanduser()
        if not src.exists():
            raise HTTPError(400, "Arquivo não encontrado.")
        name = body.get("name") or name
    else:
        fname = re.sub(r"[^\w.-]", "_", urllib.parse.unquote(h.headers.get("X-Filename") or "ref.mp4"))
        src = db.REFS / f"{int(time.time())}_{fname}"
        src.write_bytes(body or b"")
    try:
        return styles.create_from_reference(src, name or src.stem)
    except ValueError as e:
        raise HTTPError(400, str(e)) from e


@route("DELETE", r"/api/styles/([\w-]+)")
def styles_del(h, body, qs, key):
    styles.delete_style(key)
    return {"ok": True}


# ------------------------------------------------------------------ agentes
@route("GET", "/api/agents")
def agents(h, body, qs):
    return {"runs": autopilot.runs(), "enabled": db.get("autopilot_enabled") == "1",
            "hour": db.get("autopilot_hour"), "claude": ai.available(),
            "mcp": mcp_server.client_configs(),
            "tools": [{"name": t["name"], "description": t["description"]} for t in mcp_server.tool_list()]}


@route("POST", "/api/agents/run")
def agents_run(h, body, qs):
    try:
        return {"run_id": autopilot.run_async(int(body["mold_id"]), body.get("count"))}
    except ValueError as e:
        raise HTTPError(400, str(e)) from e


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "GenieDark/1.0"

    def log_message(self, fmt, *args):  # silencioso
        pass

    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_html(self, html, code=200):
        data = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path):
        path = Path(path)
        if not path.is_file():
            return self.send_json({"error": "Arquivo não encontrado."}, 404)
        size = path.stat().st_size
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m and size:
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def _dispatch(self, method):
        u = urllib.parse.urlparse(self.path)
        qs = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = urllib.parse.unquote(u.path)
        if method == "GET" and not path.startswith(("/api/", "/oauth/")):
            return self._static(path)
        body = None
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            raw = self.rfile.read(length)
            if "json" in (self.headers.get("Content-Type") or ""):
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self.send_json({"error": "JSON inválido."}, 400)
            else:
                body = raw
        if body is None:
            body = {}
        for m, rx, fn in ROUTES:
            if m != method:
                continue
            mt = rx.match(path)
            if mt:
                try:
                    out = fn(self, body, qs, *mt.groups())
                    if out is not None or not path.startswith("/oauth/"):
                        self.send_json(out)
                except HTTPError as e:
                    self.send_json({"error": str(e)}, e.code)
                except (ValueError, KeyError, youtube.YTError, ai.AIError) as e:
                    self.send_json({"error": str(e) or e.__class__.__name__}, 400)
                except Exception as e:  # noqa: BLE001
                    traceback.print_exc()
                    self.send_json({"error": f"Erro interno: {e}"}, 500)
                return
        self.send_json({"error": "Rota não encontrada."}, 404)

    def _static(self, path):
        if path.startswith("/media/"):
            target = (db.OUT / path[len("/media/"):]).resolve()
            if not str(target).startswith(str(db.OUT.resolve())):
                return self.send_json({"error": "Proibido."}, 403)
            return self.send_file(target)
        if path in ("/", ""):
            path = "/index.html"
        target = (db.WEB / path.lstrip("/")).resolve()
        if not str(target).startswith(str(db.WEB.resolve())) or not target.is_file():
            target = db.WEB / "index.html"
        return self.send_file(target)

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")


def make_server(host="127.0.0.1", port=8765):
    db.conn()
    scheduler.start()
    return ThreadingHTTPServer((host, port), Handler)


def serve(host="127.0.0.1", port=8765, open_browser=False):
    db.conn()
    if not tools.has_ffmpeg():
        print("AVISO: ffmpeg não encontrado. Instale para produzir vídeos.")
    scheduler.start()
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}"
    print(f"Genie Dark rodando em {url}  (Ctrl+C para sair)")
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nAté logo!")
