#!/usr/bin/env python3
"""Genie Dark — automação de canais dark do YouTube.

  python genie.py              abre a interface em http://localhost:8765
  python genie.py --port 9000  muda a porta
  python genie.py --mcp        inicia o servidor MCP (stdio) para agentes
  python genie.py --demo       liga o modo demonstração com dados de exemplo
  python genie.py --app        abre como aplicativo (janela própria)
"""
import argparse
import sys


def main(argv=None):
    p = argparse.ArgumentParser(description="Genie Dark — automação de canais dark do YouTube")
    p.add_argument("--mcp", action="store_true", help="servidor MCP via stdio")
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--demo", action="store_true", help="liga o modo demonstração")
    p.add_argument("--open", action="store_true", help="abre o navegador")
    p.add_argument("--app", action="store_true", help="abre como aplicativo (janela própria)")
    a = p.parse_args(argv)

    from genie import db
    db.conn()
    if a.demo:
        from genie import demo
        demo.seed()
    if a.mcp:
        from genie import mcp_server
        mcp_server.serve()
        return
    if a.app:
        from genie import desktop
        desktop.run()
        return
    from genie import server
    port = a.port or int(db.get("port") or 8765)
    db.put("port", port)
    server.serve(a.host, port, a.open)


if __name__ == "__main__":
    sys.exit(main())
