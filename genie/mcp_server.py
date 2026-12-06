"""Servidor MCP (stdio, JSON-RPC 2.0) com 20 ferramentas do Genie Dark.

Uso: python genie.py --mcp
Funciona com Claude Code, Codex, Antigravity, Gemini CLI, OpenCode, Cursor e Claude Desktop.
"""
import json
import sys
import traceback
from pathlib import Path

from . import ai, autopilot, dashboard, db, hunt, molds, produce, scheduler, styles, youtube

PROTOCOL = "2025-06-18"
ROOT = Path(__file__).resolve().parent.parent


def S(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or []}


STR, NUM, INT, BOOL = {"type": "string"}, {"type": "number"}, {"type": "integer"}, {"type": "boolean"}
MOLD_PROPS = {"name": STR, "niche": STR, "tone": STR, "language": STR, "style": STR, "thumb_style": STR,
              "product": STR, "voice": STR, "channel_id": INT, "format": {"type": "string", "enum": ["long", "short"]},
              "duration_min": NUM, "schedule_times": {"type": "array", "items": STR},
              "autopilot": INT, "videos_per_day": INT, "notes": STR}


def _job(jid):
    j = db.q1("SELECT * FROM jobs WHERE id=?", (int(jid),))
    if j:
        j["result"] = db.loads(j["result"], j["result"])
    return j


TOOLS = [
    ("hunt_outliers", "Caça vídeos outliers (views muito acima da média do canal) num nicho.",
     S({"niche": STR, "days": INT, "min_score": NUM, "language": STR,
        "video_type": {"type": "string", "enum": ["any", "short", "long"]}}, ["niche"]),
     lambda a: hunt.search(a["niche"], a.get("days", 30), a.get("min_score", 3), language=a.get("language", ""),
                           video_type=a.get("video_type", "any"))),
    ("list_molds", "Lista os moldes (perfis de canal).", S(), lambda a: molds.list_molds()),
    ("create_mold", "Cria um molde: nicho, tom, idioma, estilo, thumbnail, produto, voz, canal e horários.",
     S(MOLD_PROPS, ["name", "niche"]), lambda a: molds.create_mold(a)),
    ("update_mold", "Altera campos de um molde.", S(dict(MOLD_PROPS, id=INT), ["id"]),
     lambda a: molds.update_mold(a["id"], a)),
    ("write_script", "Escreve só o roteiro (título, cenas, descrição, tags) de um tema para um molde.",
     S({"mold_id": INT, "topic": STR}, ["mold_id", "topic"]),
     lambda a: ai.write_script(a["topic"], molds.get_mold(a["mold_id"]))),
    ("produce_video", "Produz um vídeo completo (roteiro, narração, cenas, edição, legenda, música, thumbnail). "
                      "Roda em segundo plano: devolve job_id para acompanhar com get_job.",
     S({"mold_id": INT, "topic": STR, "style": STR}, ["mold_id", "topic"]),
     lambda a: {"job_id": produce.produce_async(a["mold_id"], a["topic"], a.get("style"))}),
    ("produce_batch", "Produz vários vídeos em lote (um tema por item) e opcionalmente agenda.",
     S({"mold_id": INT, "topics": {"type": "array", "items": STR}, "style": STR, "auto_schedule": BOOL},
       ["mold_id", "topics"]),
     lambda a: {"job_id": produce.batch_async(a["mold_id"], a["topics"], a.get("style"),
                                              a.get("auto_schedule", False))}),
    ("get_job", "Mostra progresso de uma produção ou lote.", S({"job_id": INT}, ["job_id"]),
     lambda a: _job(a["job_id"])),
    ("list_videos", "Lista vídeos produzidos.", S({"mold_id": INT, "limit": INT}),
     lambda a: produce.list_videos(a.get("limit", 50), a.get("mold_id"))),
    ("get_video", "Detalhes de um vídeo, com roteiro e log.", S({"video_id": INT}, ["video_id"]),
     lambda a: produce.get_video(a["video_id"])),
    ("schedule_video", "Coloca um vídeo pronto na fila de upload (horário 'YYYY-MM-DD HH:MM').",
     S({"video_id": INT, "channel_id": INT, "publish_at": STR,
        "privacy": {"type": "string", "enum": ["public", "unlisted", "private"]}}, ["video_id"]),
     lambda a: scheduler.enqueue(a["video_id"], a.get("channel_id"), a.get("publish_at"),
                                 a.get("privacy", "public"))),
    ("list_queue", "Lista a fila de uploads.", S({"include_done": BOOL}),
     lambda a: scheduler.list_queue(a.get("include_done", True))),
    ("cancel_queue_item", "Cancela um item da fila.", S({"queue_id": INT}, ["queue_id"]),
     lambda a: (scheduler.cancel(a["queue_id"]), {"ok": True})[1]),
    ("process_queue_now", "Verifica a fila agora e envia o que está na hora.", S(),
     lambda a: scheduler.process()),
    ("list_channels", "Lista os canais do YouTube conectados.", S(), lambda a: youtube.list_channels()),
    ("dashboard_summary", "Resumo do painel: views, inscritos, AdSense, vendas e parcerias.",
     S({"days": INT, "refresh": BOOL}),
     lambda a: (dashboard.refresh(a.get("days", 30)) if a.get("refresh") else None,
                dashboard.summary(a.get("days", 30)))[1]),
    ("add_income", "Lança uma venda ou parceria no painel.",
     S({"kind": {"type": "string", "enum": ["venda", "parceria"]}, "amount": NUM, "description": STR,
        "channel_id": INT, "day": STR}, ["kind", "amount"]),
     lambda a: {"id": dashboard.add_income(a["kind"], a["amount"], a.get("description", ""),
                                           a.get("channel_id"), a.get("day"))}),
    ("list_styles", "Lista os 14 estilos de edição e os estilos criados por referência.", S(),
     lambda a: [{"key": s["key"], "name": s["name"], "desc": s["desc"]} for s in styles.all_styles()]),
    ("create_style_from_reference", "Cria um estilo de edição analisando um vídeo de referência (caminho local).",
     S({"path": STR, "name": STR}, ["path"]),
     lambda a: styles.create_from_reference(a["path"], a.get("name"))),
    ("run_autopilot", "Roda o piloto automático agora para um molde: caça temas, produz e agenda.",
     S({"mold_id": INT, "count": INT}, ["mold_id"]),
     lambda a: {"run_id": autopilot.run_async(a["mold_id"], a.get("count"))}),
]
assert len(TOOLS) == 20, len(TOOLS)
HANDLERS = {t[0]: t[3] for t in TOOLS}


def tool_list():
    return [{"name": n, "description": d, "inputSchema": s} for n, d, s, _ in TOOLS]


def handle(msg):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "genie-dark", "version": "1.0.0"},
                  "instructions": "Ferramentas para automatizar canais dark do YouTube: caçar outliers, "
                                  "moldes, produzir vídeos, agendar uploads, painel e piloto automático."}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in HANDLERS:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"Ferramenta desconhecida: {name}"}}
        try:
            out = HANDLERS[name](args)
            result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, default=str)}],
                      "isError": False}
        except Exception as e:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            result = {"content": [{"type": "text", "text": f"Erro: {e}"}], "isError": True}
    elif method == "ping":
        result = {}
    elif mid is None:
        return None  # notificação (ex.: notifications/initialized)
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Método não suportado: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=sys.stdin, stdout=sys.stdout):
    db.conn()
    scheduler.start()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32700, "message": "JSON inválido"}}) + "\n")
            stdout.flush()
            continue
        msgs = msg if isinstance(msg, list) else [msg]
        outs = [o for o in (handle(m) for m in msgs) if o is not None]
        if outs:
            stdout.write(json.dumps(outs if isinstance(msg, list) else outs[0], ensure_ascii=False) + "\n")
            stdout.flush()


def client_configs():
    """Trechos de configuração prontos para cada cliente MCP."""
    import os
    if os.environ.get("APPIMAGE"):
        # AppImage: a pasta interna muda a cada abertura; o arquivo .AppImage é fixo
        py, script, args = os.environ["APPIMAGE"], None, ["--mcp"]
    elif getattr(sys, "frozen", False):
        # app instalado: usa o executável de linha de comando que vem junto
        exe = Path(sys.executable).with_name("genie-cli" + (".exe" if sys.platform == "win32" else ""))
        py, script, args = str(exe), None, ["--mcp"]
    else:
        py = sys.executable or "python3"
        script = str(ROOT / "genie.py")
        args = [script, "--mcp"]
    cmd_line = f'"{py}" ' + " ".join(f'"{a}"' if a != "--mcp" else a for a in args)
    toml_args = ", ".join(f'"{a}"' for a in args).replace("\\", "\\\\")
    std = {"mcpServers": {"genie": {"command": py, "args": args}}}
    j = lambda o: json.dumps(o, indent=2, ensure_ascii=False)  # noqa: E731
    return [
        {"client": "Claude Code", "where": "Terminal", "text": f"claude mcp add genie -- {cmd_line}"},
        {"client": "Codex", "where": "~/.codex/config.toml",
         "text": f'[mcp_servers.genie]\ncommand = "{py.replace(chr(92), chr(92) * 2)}"\nargs = [{toml_args}]'},
        {"client": "Antigravity", "where": "Agent panel → MCP Servers → Manage → View raw config (mcp_config.json)",
         "text": j(std)},
        {"client": "Gemini CLI", "where": "~/.gemini/settings.json", "text": j(std)},
        {"client": "OpenCode", "where": "opencode.json",
         "text": j({"$schema": "https://opencode.ai/config.json",
                    "mcp": {"genie": {"type": "local", "command": [py, *args], "enabled": True}}})},
        {"client": "Cursor", "where": "~/.cursor/mcp.json", "text": j(std)},
        {"client": "Claude Desktop", "where": "Settings → Developer → Edit Config (claude_desktop_config.json)",
         "text": j(std)},
    ]
