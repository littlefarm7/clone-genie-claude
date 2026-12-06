"""Entrada do aplicativo de desktop (janela própria). Use genie.py para a linha de comando."""
import sys

if __name__ == "__main__":
    if "--mcp" in sys.argv:
        from genie import db, mcp_server
        db.conn()
        mcp_server.serve()
    else:
        from genie import desktop
        desktop.run()
