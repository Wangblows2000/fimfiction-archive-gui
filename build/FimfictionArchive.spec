# PyInstaller spec - modern build (PySide6 + QtWebEngine), single-file exe.
# Build:  pyinstaller --noconfirm --clean build/FimfictionArchive.spec
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
NAME = os.environ.get("FFA_EXE_NAME", "FAG")
EXCLUDES = ["tkinter", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DExtras", "PySide6.Qt3DInput",
            "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation", "PySide6.QtCharts", "PySide6.QtDataVisualization",
            "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtBluetooth", "PySide6.QtNfc",
            "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner",
            "PySide6.QtHelp", "PySide6.QtGraphs", "PySide6.QtQuick3D", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
            "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech", "PySide6.QtLocation", "PySide6.QtRemoteObjects",
            "PySide6.QtScxml", "PySide6.QtStateMachine", "PySide6.QtHttpServer", "PySide6.QtWebSockets",
            "PySide6.QtCanvasPainter", "PySide2", "pytest", "tests"]
a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(os.path.join(ROOT, "assets"), "assets")],
    hiddenimports=["PySide6.QtSvg", "PySide6.QtNetwork", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
                   "certifi", "bs4", "pycdlib"],
    hookspath=[], runtime_hooks=[], excludes=EXCLUDES, noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name=NAME, debug=False, strip=False, upx=False, console=False,
          icon=os.path.join(ROOT, "assets", "icons", "app.ico"),
          version=os.path.join(SPECPATH, "version_info.txt"))
