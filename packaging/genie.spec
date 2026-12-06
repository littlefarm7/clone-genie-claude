# Receita do PyInstaller: gera a pasta do app com dois executáveis.
#   GenieDark   -> o aplicativo com janela (sem terminal)
#   genie-cli   -> linha de comando e servidor MCP (--mcp)
# Uso: pyinstaller packaging/genie.spec --noconfirm   (rode na raiz do projeto)
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "packaging" / ("icon.ico" if sys.platform == "win32" else "icon.icns"
                                 if sys.platform == "darwin" else "icon.png"))
if not Path(ICON).exists():
    ICON = None

datas = [(str(ROOT / "web"), "web"), (str(ROOT / "genie" / "assets"), "genie/assets")]
datas += collect_data_files("certifi")
datas += collect_data_files("webview") if sys.platform != "linux" else []
binaries = []
bin_dir = ROOT / "packaging" / "bin"  # ffmpeg e ffprobe baixados pelo build
for f in bin_dir.glob("*"):
    if f.name.startswith(("ffmpeg", "ffprobe")):
        binaries.append((str(f), "bin"))

hidden = collect_submodules("genie") + collect_submodules("edge_tts") + ["resvg_py"]
if sys.platform != "linux":
    hidden += collect_submodules("webview")

common = dict(pathex=[str(ROOT)], binaries=binaries, datas=datas, hiddenimports=hidden,
              excludes=["tkinter.test", "unittest.test"], noarchive=False)

a_gui = Analysis([str(ROOT / "app.py")], **common)
a_cli = Analysis([str(ROOT / "genie.py")], **common)
pyz_gui = PYZ(a_gui.pure)
pyz_cli = PYZ(a_cli.pure)

exe_gui = EXE(pyz_gui, a_gui.scripts, [], exclude_binaries=True, name="GenieDark", console=False,
              icon=ICON, upx=False)
exe_cli = EXE(pyz_cli, a_cli.scripts, [], exclude_binaries=True, name="genie-cli", console=True,
              icon=ICON, upx=False)

coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas, exe_cli, a_cli.binaries, a_cli.datas,
               upx=False, name="GenieDark")

if sys.platform == "darwin":
    app = BUNDLE(coll, name="Genie Dark.app", icon=ICON, bundle_identifier="app.geniedark.desktop",
                 info_plist={"CFBundleShortVersionString": "1.0.0", "NSHighResolutionCapable": True,
                             "LSApplicationCategoryType": "public.app-category.video"})
