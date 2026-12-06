"""Chamadas ao Claude (SDK oficial da Anthropic) com geradores offline para o modo demonstração."""
import hashlib
import json
import random
import re

from . import db

SYSTEM = ("Você é roteirista e diretor de arte de canais 'dark' (sem rosto) do YouTube. "
          "Escreve roteiros com gancho forte nos primeiros 5 segundos, ritmo alto e retenção.")


class AIError(Exception):
    pass


def available():
    return bool(db.get("anthropic_key")) and not db.demo()


def ask(prompt, system=SYSTEM, max_tokens=16000, effort="medium"):
    """Envia um prompt ao Claude e devolve o texto da resposta."""
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise AIError("Instale o pacote 'anthropic' (pip install anthropic).") from e
    client = anthropic.Anthropic(api_key=db.get("anthropic_key"))
    model = db.get("claude_model") or "claude-opus-5-5"
    params = dict(model=model, max_tokens=max_tokens, system=system,
                  messages=[{"role": "user", "content": prompt}],
                  output_config={"effort": effort})
    try:
        # Fallback no servidor caso o pedido seja recusado pelos classificadores.
        with client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"],
                                         fallbacks="default", **params) as s:
            resp = s.get_final_message()
    except anthropic.BadRequestError:
        with client.messages.stream(**params) as s:
            resp = s.get_final_message()
    except anthropic.AuthenticationError as e:
        raise AIError("Chave da Anthropic inválida.") from e
    except anthropic.RateLimitError as e:
        raise AIError("Limite de uso da Anthropic atingido. Tente mais tarde.") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Erro da API Anthropic: {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise AIError("Sem conexão com a API da Anthropic.") from e
    if resp.stop_reason == "refusal":
        raise AIError("O Claude recusou este pedido.")
    return "".join(b.text for b in resp.content if b.type == "text")


def ask_json(prompt, **kw):
    text = ask(prompt + "\n\nResponda SOMENTE com JSON válido, sem texto antes ou depois.", **kw)
    m = re.search(r"\{.*\}|\[.*\]", text, re.S)
    if not m:
        raise AIError("Resposta do Claude sem JSON.")
    return json.loads(m.group(0))


# ------------------------------------------------------------------ roteiro
def _scene_count(mold):
    minutes = float(mold.get("duration_min") or 3)
    if mold.get("format") == "short":
        return 6
    return max(5, min(40, int(minutes * 3)))


def write_script(topic, mold, reference=None):
    """Gera roteiro completo: título, cenas, descrição, tags e texto da thumbnail."""
    n = _scene_count(mold)
    words = int(float(mold.get("duration_min") or 3) * 150) if mold.get("format") != "short" else 130
    if available():
        prompt = f"""Crie um vídeo para um canal dark do YouTube.
Tema: {topic}
Nicho: {mold.get('niche')}
Tom: {mold.get('tone')}
Idioma: {mold.get('language')}
Formato: {'Shorts vertical (até 60s)' if mold.get('format') == 'short' else 'vídeo longo horizontal'}
Tamanho da narração: cerca de {words} palavras, divididas em {n} cenas.
Produto/afiliado para citar no fim e na descrição (se houver): {mold.get('product') or 'nenhum'}
{('Vídeo de referência (outlier): ' + reference) if reference else ''}

Formato JSON:
{{"title": "título com curiosidade, até 70 caracteres",
  "thumbnail_text": "2 a 4 palavras fortes",
  "scenes": [{{"narration": "texto falado", "visual": "descrição visual curta da cena"}}],
  "description": "descrição SEO com 3 parágrafos e chamadas",
  "tags": ["15 tags"]}}"""
        try:
            data = ask_json(prompt)
            scenes = [sc for sc in data.get("scenes") or [] if isinstance(sc, dict) and sc.get("narration")]
            if not scenes or not data.get("title"):
                raise AIError("roteiro incompleto")
            data["scenes"] = [{"narration": sc["narration"], "visual": sc.get("visual") or sc["narration"]}
                              for sc in scenes]
            data.setdefault("thumbnail_text", topic)
            data.setdefault("description", "")
            data["tags"] = [str(t) for t in data.get("tags") or []]
            data["source"] = "claude"
            return data
        except (AIError, ValueError, KeyError, TypeError) as e:
            data = offline_script(topic, mold, n)
            data["source"] = f"offline (Claude falhou: {e})"
            return data
    return offline_script(topic, mold, n)


HOOKS = ["Você não vai acreditar no que aconteceu com {t}.",
         "Quase ninguém sabe a verdade sobre {t}.",
         "Isto mudou tudo o que sabemos sobre {t}.",
         "Existe um segredo por trás de {t}, e hoje você vai descobrir."]
BODY = ["Tudo começou de um jeito simples, mas os detalhes escondiam algo maior.",
        "Os registros mostram um padrão que poucos perceberam na época.",
        "Especialistas passaram anos tentando explicar este ponto.",
        "E foi aqui que a história tomou um rumo inesperado.",
        "Os números impressionam: cada dado aponta para a mesma direção.",
        "Mas existe um detalhe que muda completamente a interpretação.",
        "Quem viveu aquilo nunca mais esqueceu o que viu.",
        "Hoje, novas descobertas ajudam a montar o quebra-cabeça.",
        "A pergunta que fica é simples: por que ninguém falou disso antes?"]
END = "Se você gostou, inscreva-se e ative o sininho para a próxima história."


def offline_script(topic, mold, n=None):
    n = n or _scene_count(mold)
    rnd = random.Random(hashlib.md5(topic.encode()).hexdigest())
    scenes = [{"narration": rnd.choice(HOOKS).format(t=topic), "visual": f"abertura: {topic}"}]
    for i in range(n - 2):
        scenes.append({"narration": BODY[i % len(BODY)], "visual": f"cena {i + 2} sobre {topic}"})
    end = END
    if mold.get("product"):
        end = f"Recomendação do canal: {mold['product']}. Link na descrição. " + END
    scenes.append({"narration": end, "visual": "encerramento com chamada para inscrição"})
    title = f"{topic.strip().capitalize()}: a verdade que ninguém conta"[:95]
    tags = [w for w in re.findall(r"\w{4,}", f"{topic} {mold.get('niche', '')}".lower())][:8]
    tags += ["curiosidades", "documentário", "história", "fatos", "mistério", "canal dark"]
    desc = (f"{title}\n\nNeste vídeo você descobre os detalhes de {topic}.\n\n"
            + (f"Produto recomendado: {mold['product']}\n\n" if mold.get("product") else "")
            + "Inscreva-se para mais vídeos.\n\n#" + " #".join(t.replace(" ", "") for t in tags[:5]))
    words = topic.upper().split()
    return {"title": title, "thumbnail_text": " ".join(words[:3]) or "VERDADE",
            "scenes": scenes, "description": desc, "tags": list(dict.fromkeys(tags)),
            "source": "offline"}


# ------------------------------------------------------------------ cenas SVG
def scene_svg(scene, mold, palette, size, index=0):
    """Desenha uma cena em SVG (Claude se houver chave; senão um modelo gerado)."""
    w, h = size
    if available():
        prompt = f"""Desenhe uma ilustração SVG para uma cena de vídeo.
Cena: {scene.get('visual')}
Narração: {scene.get('narration')}
Tom do canal: {mold.get('tone')}. Paleta: {', '.join(palette)}.
Regras: viewBox="0 0 {w} {h}", width="{w}" height="{h}", sem imagens externas, sem texto longo
(no máximo 3 palavras), formas vetoriais ricas, gradientes, profundidade, estilo flat cinematográfico.
Devolva apenas o código <svg>...</svg>."""
        try:
            text = ask(prompt, max_tokens=12000, effort="low")
            m = re.search(r"<svg.*?</svg>", text, re.S)
            if m:
                return m.group(0)
        except AIError:
            pass
    return offline_svg(scene, palette, size, index)


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def offline_svg(scene, palette, size, index=0):
    w, h = size
    rnd = random.Random(f"{scene.get('narration')}{index}")
    c1, c2, c3 = (palette + ["#111", "#444", "#f5c518"])[:3]
    shapes = []
    for _ in range(14):
        kind = rnd.choice(["circle", "rect", "poly"])
        op = rnd.uniform(0.08, 0.35)
        col = rnd.choice([c2, c3, "#ffffff"])
        if kind == "circle":
            shapes.append(f'<circle cx="{rnd.randint(0, w)}" cy="{rnd.randint(0, h)}" '
                          f'r="{rnd.randint(h // 20, h // 3)}" fill="{col}" opacity="{op:.2f}"/>')
        elif kind == "rect":
            shapes.append(f'<rect x="{rnd.randint(0, w)}" y="{rnd.randint(0, h)}" width="{rnd.randint(40, w // 3)}" '
                          f'height="{rnd.randint(40, h // 3)}" fill="{col}" opacity="{op:.2f}" '
                          f'transform="rotate({rnd.randint(-30, 30)})"/>')
        else:
            pts = " ".join(f"{rnd.randint(0, w)},{rnd.randint(0, h)}" for _ in range(3))
            shapes.append(f'<polygon points="{pts}" fill="{col}" opacity="{op:.2f}"/>')
    # silhueta de horizonte e um "sol/lua" para dar profundidade
    hill = " ".join(f"{x},{int(h * 0.72 + rnd.randint(-h // 12, h // 12))}" for x in range(0, w + 1, w // 8))
    words = [x for x in re.findall(r"\w{4,}", scene.get("visual", ""))][:2]
    label = _esc(" ".join(words).upper())
    fs = int(min(w, h) * 0.07)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c1}"/>
<stop offset="1" stop-color="{c2}"/></linearGradient>
<radialGradient id="s"><stop offset="0" stop-color="{c3}"/><stop offset="1" stop-color="{c3}" stop-opacity="0"/></radialGradient></defs>
<rect width="{w}" height="{h}" fill="url(#g)"/>{''.join(shapes)}
<circle cx="{int(w * rnd.uniform(0.2, 0.8))}" cy="{int(h * 0.35)}" r="{int(min(w, h) * 0.22)}" fill="url(#s)"/>
<polygon points="0,{h} {hill} {w},{h}" fill="#000" opacity="0.55"/>
<text x="{w // 2}" y="{int(h * 0.16)}" font-family="DejaVu Sans" font-weight="bold" font-size="{fs}"
 fill="#fff" opacity="0.18" text-anchor="middle">{label}</text></svg>'''


# ------------------------------------------------------------------ temas
def pick_topics(mold, outliers, count=1):
    """Escolhe temas novos a partir dos outliers da caçada."""
    if available() and outliers:
        lst = "\n".join(f"- {o['title']} ({o['views']} views, {o['score']}x)" for o in outliers[:15])
        prompt = (f"Nicho: {mold.get('niche')}. Tom: {mold.get('tone')}. Idioma: {mold.get('language')}.\n"
                  f"Vídeos outliers do nicho:\n{lst}\n\nCrie {count} temas NOVOS e originais, inspirados no "
                  f"que fez esses vídeos explodirem, sem copiar títulos. JSON: {{\"topics\": [\"...\"]}}")
        try:
            return ask_json(prompt, effort="low")["topics"][:count]
        except (AIError, KeyError, ValueError):
            pass
    niche = mold.get("niche") or (outliers[0]["title"] if outliers else "curiosidades")
    rnd = random.Random()
    variants = ["O lado oculto de {n}", "A história real por trás de {n}", "O que ninguém conta sobre {n}",
                "5 fatos chocantes sobre {n}", "O maior mistério de {n}", "{n}: o caso que mudou tudo",
                "Por que {n} assusta até especialistas", "A verdade esquecida sobre {n}"]
    rnd.shuffle(variants)
    out = [variants[i % len(variants)].format(n=niche) for i in range(count)]
    return out
