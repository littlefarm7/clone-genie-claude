"""Modo demonstração: dados de exemplo para testar tudo sem chaves."""
from datetime import date, timedelta

from . import dashboard, db, molds, youtube


def seed():
    db.put("demo", "1")
    if not db.q1("SELECT id FROM channels WHERE demo=1"):
        youtube.add_demo_channel("Mistérios Sem Rosto (demo)")
        youtube.add_demo_channel("Finanças em 60s (demo)")
    chans = db.q("SELECT id FROM channels WHERE demo=1 ORDER BY id")
    if not molds.list_molds():
        molds.create_mold({"name": "Mistérios", "niche": "mistérios não resolvidos", "tone": "sombrio e intrigante",
                           "language": "pt-BR", "style": "misterio", "thumb_style": "misterio",
                           "voice": "pt-BR-AntonioNeural", "channel_id": chans[0]["id"],
                           "schedule_times": ["12:00", "19:00"], "format": "long", "duration_min": 1,
                           "product": "Livro 'Casos Arquivados' (link de afiliado)"})
        molds.create_mold({"name": "Finanças Shorts", "niche": "educação financeira", "tone": "direto e animado",
                           "language": "pt-BR", "style": "shorts", "thumb_style": "impacto",
                           "voice": "pt-BR-FranciscaNeural", "channel_id": chans[-1]["id"],
                           "schedule_times": ["09:00", "13:00", "20:00"], "format": "short", "duration_min": 0.75,
                           "product": "Planilha de orçamento"})
    dashboard.refresh(30)
    if not db.q1("SELECT id FROM incomes"):
        today = date.today()
        dashboard.add_income("venda", 197.0, "Venda do e-book (Hotmart)", chans[0]["id"],
                             (today - timedelta(days=3)).isoformat())
        dashboard.add_income("parceria", 850.0, "Publi com app de investimentos", chans[-1]["id"],
                             (today - timedelta(days=9)).isoformat())
        dashboard.add_income("venda", 47.9, "Planilha de orçamento", chans[-1]["id"], today.isoformat())
    return {"channels": len(chans), "molds": len(molds.list_molds())}
