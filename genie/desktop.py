"""Abre o Genie Dark como aplicativo: janela própria (pywebview) ou, na falta dela, o navegador."""
import json
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from . import db, server

PORT = 8765  # porta fixa: o endereço de retorno do OAuth do Google depende dela


def _already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=2) as r:
            return "settings" in json.loads(r.read())
    except Exception:  # noqa: BLE001
        return False


def _port_free(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _pick_port():
    preferred = int(db.get("port") or PORT)
    if _port_free(preferred):
        return preferred
    for p in range(preferred + 1, preferred + 50):
        if _port_free(p):
            return p
    raise RuntimeError("Nenhuma porta livre para abrir o Genie Dark.")


def _show_error(msg):
    print(msg, file=sys.stderr)
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("Genie Dark", msg)
    except Exception:  # noqa: BLE001
        pass


def main():
    db.conn()
    url_port = int(db.get("port") or PORT)
    if _already_running(url_port):
        # segunda abertura: mostra o app que já está rodando
        webbrowser.open(f"http://localhost:{url_port}")
        return
    port = _pick_port()
    db.put("port", port)
    httpd = server.make_server("127.0.0.1", port)
    threading.Thread(target=httpd.serve_forever, daemon=True, name="genie-web").start()
    url = f"http://localhost:{port}"
    server.DESKTOP["on"] = True
    try:
        import webview
    except Exception:  # noqa: BLE001 - sem pywebview: usa o navegador
        webview = None
    if webview is not None:
        try:
            server.DESKTOP["window"] = True
            webview.settings["ALLOW_DOWNLOADS"] = True
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
            webview.create_window("Genie Dark", url, width=1400, height=900, min_size=(1000, 650),
                                  background_color="#0b0d12")
            webview.start()
            return  # fechou a janela: encerra o app
        except Exception as e:  # noqa: BLE001
            server.DESKTOP["window"] = False
            print(f"Janela nativa indisponível ({e}); abrindo no navegador.", file=sys.stderr)
    webbrowser.open(url)
    print(f"Genie Dark rodando em {url}. Use o botão 'Sair' no app para fechar.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def run():
    try:
        main()
    except Exception as e:  # noqa: BLE001
        _show_error(f"O Genie Dark não abriu:\n{e}")
        raise
