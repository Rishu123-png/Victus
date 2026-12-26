# Victus.exe — PyInstaller onefile build (Windows laptop ke liye installer-style exe).
# Build:  python -m PyInstaller --clean --noconfirm victus.spec
# Output: dist/Victus.exe  (double-click chalega; data/ exe wale folder me banegi)
#
# CI me .github/workflows/release-exe.yml isi spec ko windows-latest par
# chalata hai aur Victus.exe ko GitHub Release asset bana deta hai.

from PyInstaller.utils.hooks import collect_submodules

import os

ROOT = os.path.dirname(os.path.abspath(SPEC))
SRC = os.path.join(ROOT, "src")

datas = [
    (os.path.join(SRC, "victus", "dashboard.html"), "victus"),
    (os.path.join(ROOT, "config", "models.toml"), "config"),
]

hiddenimports = collect_submodules("victus") + [
    "keyring",
    "keyring.backends.Windows.WinVaultKeyring",
    "keyring.backends.SecretService",
    "keyring.backends.macOS",
    "keyring.backends.kwallet",
    "win32ctypes.core",
    "win32ctypes.pywin32.pywintypes",
]

a = Analysis(
    # Launcher entry: cli.py ko seedha script banane se relative imports
    # ("attempted relative import with no known parent package") toot-te hain.
    [os.path.join(ROOT, "victus_exe_main.py")],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Victus",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
