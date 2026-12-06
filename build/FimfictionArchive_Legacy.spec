# PyInstaller spec - legacy build (Python 3.8 + PySide2/Qt 5.15), Windows 7 SP1+.
# Build:  pyinstaller --noconfirm --clean build/FimfictionArchive.spec
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
NAME = "FAG_Legacy"
EXCLUDES = ["tkinter", "PySide2.Qt3DCore", "PySide2.Qt3DRender", "PySide2.Qt3DExtras", "PySide2.Qt3DInput",
            "PySide2.Qt3DLogic", "PySide2.Qt3DAnimation", "PySide2.QtCharts", "PySide2.QtDataVisualization",
            "PySide2.QtMultimedia", "PySide2.QtMultimediaWidgets", "PySide2.QtBluetooth", "PySide2.QtNfc",
            "PySide2.QtSensors", "PySide2.QtSerialPort", "PySide2.QtSql", "PySide2.QtTest", "PySide2.QtDesigner",
            "PySide2.QtHelp", "PySide2.QtGraphs", "PySide2.QtQuick3D", "PySide2.QtPdf", "PySide2.QtPdfWidgets",
            "PySide2.QtSpatialAudio", "PySide2.QtTextToSpeech", "PySide2.QtLocation", "PySide2.QtRemoteObjects",
            "PySide2.QtScxml", "PySide2.QtStateMachine", "PySide2.QtHttpServer", "PySide2.QtWebSockets",
            "PySide2.QtCanvasPainter", "PySide6", "pytest", "tests"]
a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(os.path.join(ROOT, "assets"), "assets")],
    hiddenimports=["PySide2.QtSvg", "PySide2.QtNetwork", "PySide2.QtWebEngineCore", "PySide2.QtWebEngineWidgets",
                   "certifi", "bs4", "pycdlib"],
    hookspath=[], runtime_hooks=[], excludes=EXCLUDES, noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name=NAME, debug=False, strip=False, upx=False, console=False,
          icon=os.path.join(ROOT, "assets", "icons", "app.ico"),
          version=os.path.join(SPECPATH, "version_info.txt"))
