"""Remove the parts of a PyInstaller + PySide6 bundle that mdview never uses (Qt 3D, Charts,
Multimedia, QML plugins, translations, ...), which PySide6's hooks pull in with QtWebEngine.
Works on the Windows, macOS and Linux layouts.   python prune_bundle.py dist/mdview[.app]"""
import os
import re
import shutil
import sys

# QtPdf is the viewer. WebEngine writes PDFs itself. Keep QtPrintSupport and
# the printsupport plugins for native printing. The frozen smoke test checks both APIs.
UNUSED = re.compile(r"^(lib)?(Py)?Qt6?(3D|Charts|DataVisualization|Graphs|Location|Multimedia|Quick3D|Pdf|Sensors|"
                    r"SerialPort|SerialBus|Bluetooth|Nfc|RemoteObjects|Scxml|StateMachine|TextToSpeech|"
                    r"VirtualKeyboard|Lottie|SpatialAudio|HttpServer|Designer|UiTools|ShaderTools|Labs|WebView)",
                    re.I)
UNUSED_DIRS = {"qml", "sceneparsers", "geometryloaders", "renderers", "renderplugins", "multimedia", "sensors",
               "qmltooling", "designer", "virtualkeyboard"}

root = sys.argv[1]
freed = 0


def size(p):
    if os.path.isdir(p) and not os.path.islink(p):
        return sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(p) for f in fs
                   if not os.path.islink(os.path.join(a, f)))
    return os.path.getsize(p) if os.path.exists(p) else 0


def drop(p):
    global freed
    freed += size(p)
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    else:
        os.remove(p)


for top, dirs, files in os.walk(root, topdown=True):
    for d in list(dirs):
        p = os.path.join(top, d)
        if (d in UNUSED_DIRS and "PySide6" in p) or UNUSED.match(d):
            drop(p)
            dirs.remove(d)
    for f in files:
        p = os.path.join(top, f)
        if os.path.islink(p) and not os.path.exists(p):
            os.remove(p)
            continue
        if UNUSED.match(f):
            drop(p)
        elif f.endswith(".qm") and "translations" in top:   # Qt's own UI translations: mdview is English
            drop(p)
        elif top.endswith("qtwebengine_locales") and f != "en-US.pak":
            drop(p)
        elif f == "qtwebengine_devtools_resources.pak":
            drop(p)
print("pruned %.0f MB from %s" % (freed / 1e6, root))
