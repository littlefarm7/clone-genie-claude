# Genie Dark

Aplicativo com interface no navegador que automatiza canais "dark" (sem rosto) do YouTube.
Foi inspirado nas funções do genieytb.com, mas o código é próprio.

## Como instalar

1. Instale o **Python 3.10+** e o **ffmpeg** (com libass e librsvg, que vêm na maioria das versões).
2. Instale as bibliotecas:
   ```bash
   pip install -r requirements.txt
   ```
3. Abra o app:
   ```bash
   python genie.py
   ```
4. Acesse `http://localhost:8765`. O **assistente de primeiros passos** (7 etapas) abre sozinho.

Para testar sem nenhuma chave, use o modo demonstração:

```bash
python genie.py --demo
```

## Abas e funções

1. **Caçada**: busca vídeos do nicho com muito mais views que a média do canal (outliers).
   - Cálculo: `views do vídeo ÷ (views totais do canal ÷ nº de vídeos do canal)`.
   - Filtros: período, múltiplo mínimo, idioma, Shorts/longos e views mínimas.
   - Botão **Usar tema** leva o vídeo para a aba Produzir.
2. **Moldes**: guarda o perfil de cada canal: nicho, tom, idioma, estilo, thumbnail, produto, voz, canal e horários.
3. **Produzir**: roteiro, narração (edge-tts), edição com ffmpeg, legendas, música, thumbnail, título, descrição, tags e horário.
   - Também produz em **lote** (um tema por linha), com agendamento automático opcional.
   - Arquivos gerados em `data/output/<vídeo>/`: `final.mp4`, `thumb.jpg`, `legenda.srt`, `roteiro.json`.
4. **Fila**: upload agendado em vários canais pela API oficial do YouTube (OAuth).
   - A fila é verificada a cada 10 minutos.
   - O vídeo sobe 2 horas antes (ajustável) como privado com `publishAt`, e o YouTube publica na hora marcada.
   - Envia também a thumbnail e a legenda.
5. **Painel**: views, inscritos e AdSense por canal (YouTube Analytics), mais vendas e parcerias lançadas à mão.
6. **Estilos**: 14 estilos de edição prontos. Também cria um estilo a partir de um vídeo de referência
   (mede cortes por minuto, brilho, saturação, formato e cores).
7. **Claude e Agentes**:
   - Piloto automático com a chave da Anthropic: caça temas, escreve, desenha cenas em SVG, produz e agenda todo dia.
   - Servidor MCP (`--mcp`) com 20 ferramentas para Claude Code, Codex, Antigravity, Gemini CLI, OpenCode, Cursor e Claude Desktop.
     A aba mostra a configuração pronta de cada um, com botão de copiar.
8. **Assistente de primeiros passos** (7 etapas) e **modo demonstração**, que funciona sem chaves.

## Chaves (todas opcionais)

| Chave | Para quê | Onde conseguir |
|---|---|---|
| Anthropic | Roteiros, temas e cenas SVG pelo Claude | console.anthropic.com |
| YouTube Data API | Caçada com dados reais | Google Cloud → Credenciais → Chave de API |
| Google OAuth (Client ID + Secret) | Upload e estatísticas dos seus canais | Google Cloud → Credenciais → ID do cliente OAuth (Aplicativo da Web) |

No OAuth, cadastre o redirecionamento `http://localhost:8765/oauth/callback` e ative
**YouTube Data API v3** e **YouTube Analytics API**.

Sem chave da Anthropic, o app usa geradores offline de roteiro e de cenas. Sem rede, a narração vira uma faixa muda
(o resto do vídeo é produzido normalmente).

## Música

Coloque arquivos `.mp3`, `.wav`, `.m4a` ou `.ogg` em `data/music/`. Use o humor no nome
(`dark`, `calm`, `epic`, `upbeat`) para o estilo escolher a faixa certa. Sem arquivos, o app sintetiza uma trilha ambiente.

## Servidor MCP

```bash
python genie.py --mcp
```

Exemplo para o Claude Code:

```bash
claude mcp add genie -- python /caminho/para/genie.py --mcp
```

Ferramentas: `hunt_outliers`, `list_molds`, `create_mold`, `update_mold`, `write_script`, `produce_video`,
`produce_batch`, `get_job`, `list_videos`, `get_video`, `schedule_video`, `list_queue`, `cancel_queue_item`,
`process_queue_now`, `list_channels`, `dashboard_summary`, `add_income`, `list_styles`,
`create_style_from_reference`, `run_autopilot`.

## Testes

```bash
python -m unittest discover tests
```

## Estrutura

```
genie.py            entrada (web, --mcp, --demo)
genie/db.py         banco SQLite e configurações
genie/hunt.py       Caçada (outliers)
genie/molds.py      Moldes e horários
genie/ai.py         Claude (SDK oficial) + geradores offline
genie/media.py      edge-tts, cenas SVG, ffmpeg, legendas, música, thumbnail
genie/produce.py    pipeline de produção e lote
genie/styles.py     14 estilos + estilo por referência
genie/youtube.py    OAuth, upload, legenda, estatísticas
genie/scheduler.py  Fila (a cada 10 min)
genie/dashboard.py  Painel
genie/autopilot.py  Piloto automático
genie/mcp_server.py Servidor MCP (20 ferramentas)
genie/server.py     API web
web/                interface (HTML, CSS, JS)
```
