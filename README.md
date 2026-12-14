# Genie Dark

Aplicativo com interface no navegador que automatiza canais "dark" (sem rosto) do YouTube.
Foi inspirado nas funções do genieytb.com, mas o código é próprio.

## Baixar

[![Gerar aplicativo](https://github.com/littlefarm7/clone-genie-claude/actions/workflows/build-app.yml/badge.svg)](https://github.com/littlefarm7/clone-genie-claude/actions/workflows/build-app.yml)
[![Última versão](https://img.shields.io/github/v/release/littlefarm7/clone-genie-claude?label=vers%C3%A3o)](https://github.com/littlefarm7/clone-genie-claude/releases/latest)

| Sistema | Arquivo |
|---|---|
| Windows (instalador) | [GenieDark-Setup-windows.exe](https://github.com/littlefarm7/clone-genie-claude/releases/latest/download/GenieDark-Setup-windows.exe) |
| Windows (portátil) | [GenieDark-windows-portatil.zip](https://github.com/littlefarm7/clone-genie-claude/releases/latest/download/GenieDark-windows-portatil.zip) |
| Linux (AppImage) | [GenieDark-x86_64.AppImage](https://github.com/littlefarm7/clone-genie-claude/releases/latest/download/GenieDark-x86_64.AppImage) |
| Linux (tar.gz) | [GenieDark-linux.tar.gz](https://github.com/littlefarm7/clone-genie-claude/releases/latest/download/GenieDark-linux.tar.gz) |
| Mac | [GenieDark-macos.zip](https://github.com/littlefarm7/clone-genie-claude/releases/latest/download/GenieDark-macos.zip) |

Todas as versões ficam na página [Releases](https://github.com/littlefarm7/clone-genie-claude/releases).

## Instalar

1. **Windows:** rode `GenieDark-Setup-windows.exe`. O app abre numa janela própria.
   No aviso de segurança, clique em **Mais informações → Executar assim mesmo**.
2. **Linux (AppImage):** dê permissão e abra:
   ```bash
   chmod +x GenieDark-x86_64.AppImage
   ```
   ```bash
   ./GenieDark-x86_64.AppImage
   ```
   O app abre no navegador. Se pedir FUSE, use `./GenieDark-x86_64.AppImage --appimage-extract-and-run`.
3. **Mac:** instale o ffmpeg com `brew install ffmpeg`. Depois descompacte o zip e, no app,
   clique com o botão direito → **Abrir** → **Abrir**.

O ffmpeg já vem dentro do app no Windows e no Linux. Os avisos de segurança aparecem porque o app não tem
assinatura digital paga. Os uploads agendados só saem enquanto o app estiver aberto.

Seus dados (banco, vídeos, músicas) ficam na pasta do usuário:

- Windows: `%APPDATA%\GenieDark`
- Mac: `~/Library/Application Support/GenieDark`
- Linux: `~/.local/share/genie-dark`

## Publicar uma nova versão

1. Crie e envie uma tag com o número da versão:
   ```bash
   git tag v1.0.1
   ```
   ```bash
   git push origin v1.0.1
   ```
2. O workflow **Gerar aplicativo** monta os 5 arquivos e cria a Release sozinho (uns 15 minutos).

## Rodar pelo código-fonte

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

No app instalado, use o executável `genie-cli` que vem na pasta do programa no lugar de `python genie.py`.
A aba **Claude e Agentes** já mostra o comando com o caminho certo.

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
genie.py            entrada de linha de comando (web, --mcp, --demo, --app)
app.py              entrada do aplicativo com janela
genie/desktop.py    janela própria (pywebview) ou navegador
genie/tools.py      acha ffmpeg, ffprobe e fontes
packaging/          receita do PyInstaller, ícone, instalador do Windows
.github/workflows/  build automático para Windows, Mac e Linux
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
