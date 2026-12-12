"""Add the version and Markdown document types to the PyInstaller app's Info.plist, so Finder
offers mdview for .md files.   python patch_plist.py mdview.app/Contents/Info.plist 1.2.3"""
import plistlib
import sys

path, version = sys.argv[1], sys.argv[2]
with open(path, "rb") as f:
    info = plistlib.load(f)
info.update({
    "CFBundleName": "mdview",
    "CFBundleDisplayName": "mdview",
    "CFBundleShortVersionString": version,
    "CFBundleVersion": version,
    "NSHighResolutionCapable": True,
    "NSRequiresAquaSystemAppearance": False,   # follow the system's dark mode
    "LSMinimumSystemVersion": "12.0",
    "CFBundleDocumentTypes": [{
        "CFBundleTypeName": "Markdown document",
        "CFBundleTypeRole": "Editor",
        "LSHandlerRank": "Alternate",
        "LSItemContentTypes": ["net.daringfireball.markdown"],
        "CFBundleTypeExtensions": ["md", "markdown", "mdown"],
    }],
})
with open(path, "wb") as f:
    plistlib.dump(info, f)
print("patched", path)
