# PyInstaller spec — build with build.ps1
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [("assets", "assets"), ("samples", "samples")], [], []
# Packages that ship data files / native libs PyInstaller does not find on its own
# (espeak-ng DLL + voice data, kokoro config, phonemizer/language data).
for pkg in ("kokoro_onnx", "espeakng_loader", "phonemizer", "customtkinter"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "pandas", "scipy", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TranscriptSimulator",
    icon="assets/app.ico",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TranscriptSimulator")
