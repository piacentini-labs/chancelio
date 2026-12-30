# Recette PyInstaller des versions Linux, lancée par outils/construire.py
import sys
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, SPECPATH)
from composants_qt import utile

RACINE = Path(SPECPATH).parent.parent
donnees = [(str(RACINE / "config"), "config"), (str(RACINE / "docs"), "docs"), (str(RACINE / "licences"), "licences"),
           (str(RACINE / "concours" / "bureau" / "images" / "chancelio.svg"), "concours/bureau/images"),
           (str(RACINE / "concours" / "bureau" / "page.js"), "concours/bureau")]
trousseau = ["keyring.backends.SecretService", "keyring.backends.kwallet", "keyring.backends.chainer"] if find_spec("keyring") else []

a = Analysis([str(RACINE / "main.pyw")], pathex=[str(RACINE)], datas=donnees, hiddenimports=trousseau,
             excludes=["tkinter", "concours.interface", "PIL", "fontTools", "fpdf", "numpy"])
a.datas = [x for x in a.datas if utile(x[0])]
a.binaries = [x for x in a.binaries if utile(x[0])]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="chancelio", console=False, upx=False)
COLLECT(exe, a.binaries, a.datas, name="Chancelio", upx=False)
