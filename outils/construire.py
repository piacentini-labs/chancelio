"""Compile Chancelio pour le système en cours et prépare ses deux versions.

Windows : installateur .exe et portable .zip    Linux : .AppImage et portable .tar.gz
Voir docs/COMPILER.md. Usage : python outils/construire.py [--sortie DOSSIER]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
RECETTES = Path(__file__).resolve().parent / "construction"
IMAGES = RACINE / "concours" / "bureau" / "images"
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RECETTES))
from composants_qt import utile  # noqa: E402
from concours import VERSION  # noqa: E402

WINDOWS = sys.platform == "win32"


def lancer(*commande, **k):
    print("›", Path(str(commande[0])).name, *[str(c) for c in commande[1:4]], flush=True)
    subprocess.run([str(c) for c in commande], check=True, **k)


def signature(fichier: Path, editeur: str):
    """Windows peut bloquer un programme non signé : on vérifie que celui de Python l'est toujours."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "$s = Get-AuthenticodeSignature $env:FICHIER; "
                        "\"$($s.Status) $($s.SignerCertificate.Subject)\""], capture_output=True, text=True,
                       env={**{k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}, "FICHIER": str(fichier)}).stdout
    if not r.startswith("Valid ") or editeur not in r:
        sys.exit(f"Signature inattendue pour {fichier.name} : {r}")


def assembler_windows(travail: Path) -> Path:
    """Python officiel, bibliothèques et code, sans rien compiler ni modifier."""
    base, d = Path(sys.base_prefix), travail / "Chancelio"
    prog, v = d / "programme", f"python{sys.version_info[0]}{sys.version_info[1]}"
    sans = shutil.ignore_patterns("__pycache__", "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages", "venv", "config-*")
    shutil.copytree(base / "Lib", prog / "python" / "Lib", ignore=sans)
    shutil.copytree(base / "DLLs", prog / "python" / "DLLs", ignore=shutil.ignore_patterns("_test*", "_ctypes_test*", "_tkinter*", "tcl*", "tk*", "*.ico"))
    shutil.copy2(base / "pythonw.exe", d / "Chancelio.exe")
    for f in (f"{v}.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(base / f, d)
    lieux = ("python\\Lib", "python\\DLLs", "", "bibliotheques")
    (d / f"{v}._pth").write_text("".join(f"programme\\{x}\n".replace("\\\n", "\n") for x in lieux) + "import site\n", encoding="ascii")
    shutil.copy2(RECETTES / "demarrage_windows.py", prog / "sitecustomize.py")
    cache = shutil.ignore_patterns("__pycache__", "interface")
    for x in ("concours", "config", "docs", "licences"):
        shutil.copytree(RACINE / x, prog / x, ignore=cache)
    shutil.copy2(RACINE / "main.pyw", prog)
    (prog / "distribution.txt").write_text(f"Chancelio {VERSION}, version Windows\n", encoding="utf-8")
    site = Path(__import__("PySide6").__file__).parent.parent
    for f in (site / "PySide6").rglob("*"):
        r = f.relative_to(site)
        inutile = {"include", "typesystems", "glue", "doc", "scripts", "__pycache__", "metatypes", "modules", "lib", "QtAsyncio"} & set(r.parts)
        if f.is_file() and not inutile and f.suffix not in (".pyi", ".lib") and utile(r.as_posix()) and (
                f.suffix != ".exe" or f.name == "QtWebEngineProcess.exe") and not f.name.startswith(("avcodec", "avformat", "avutil", "swresample", "swscale")):
            c = prog / "bibliotheques" / r
            c.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, c)
    for x in ("shiboken6", "cryptography", "cffi", "pypdf"):
        shutil.copytree(site / x, prog / "bibliotheques" / x, ignore=shutil.ignore_patterns("__pycache__", "*.pyi", "*.lib", "include"))
    for f in site.glob("_cffi_backend*.pyd"):
        shutil.copy2(f, prog / "bibliotheques")
    for x in ("cryptography", "cffi", "pypdf"):
        for f in (f for f in next(site.glob(f"{x}-*.dist-info")).rglob("LICENSE*") if f.is_file()):
            shutil.copy2(f, prog / "licences" / f"{x}-{f.name}")
    shutil.copy2(base / "LICENSE.txt", prog / "licences" / "Python-LICENSE.txt")
    lancer(sys.executable, "-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash", "-j", "4", "-s", d, prog)
    signature(d / "Chancelio.exe", "Python Software Foundation")
    return d


def compiler_linux(travail: Path) -> Path:
    lancer(sys.executable, "-m", "PyInstaller", RECETTES / "chancelio.spec", "--noconfirm", "--log-level", "WARN", "--distpath",
           travail / "dist", "--workpath", travail / "pyinstaller", cwd=travail)
    return travail / "dist" / "Chancelio"


def portable(programme: Path, travail: Path) -> Path:
    p = travail / "portable" / "Chancelio"
    shutil.copytree(programme, p, symlinks=True)
    (p / "portable.txt").write_text("Les données restent dans le dossier « donnees », à côté du programme.\n", encoding="utf-8")
    shutil.copy2(RECETTES / "LISEZ-MOI.txt", p)
    return p


def installateur(programme: Path, sortie: Path):
    lieux = [os.environ.get(v, "") + r"\Inno Setup 6\ISCC.exe" for v in ("ProgramFiles(x86)", "ProgramFiles")]
    lieux += [os.environ.get("LOCALAPPDATA", "") + r"\Programs\Inno Setup 6\ISCC.exe"]
    iscc = next((x for x in lieux if Path(x).is_file()), None)
    if not iscc:
        sys.exit("Inno Setup 6 est introuvable : https://jrsoftware.org/isdl.php")
    lancer(iscc, "/Q", f"/DVersion={VERSION}", f"/DSource={programme}", f"/DSortie={sortie}", RECETTES / "windows.iss")


def appimage(programme: Path, travail: Path, sortie: Path):
    """Une AppImage est un petit démarreur suivi d'une image squashfs du programme."""
    demarreur = os.environ.get("CHANCELIO_DEMARREUR_APPIMAGE")
    if not demarreur or not Path(demarreur).is_file():
        sys.exit("Indique le démarreur AppImage dans CHANCELIO_DEMARREUR_APPIMAGE (voir docs/COMPILER.md).")
    d = travail / "AppDir"
    shutil.copytree(programme, d / "usr" / "bin", symlinks=True)
    shutil.copy2(RECETTES / "chancelio.desktop", d)
    shutil.copy2(IMAGES / "chancelio.png", d)
    shutil.copy2(IMAGES / "chancelio.png", d / ".DirIcon")
    (d / "AppRun").write_text('#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/bin/chancelio" "$@"\n', encoding="utf-8")
    (d / "AppRun").chmod(0o755)
    image = travail / "image.squashfs"
    lancer("mksquashfs", d, image, "-root-owned", "-noappend", "-comp", os.environ.get("CHANCELIO_COMPRESSION", "gzip"), "-quiet", "-no-progress")
    f = sortie / f"Chancelio-{VERSION}-Linux-x86_64.AppImage"
    with open(f, "wb") as s:
        for morceau in (Path(demarreur), image):
            with open(morceau, "rb") as e:
                shutil.copyfileobj(e, s)
    f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--sortie", type=Path, default=RACINE.parent / "Distributions" / VERSION)
    sortie = a.parse_args().sortie.resolve()
    sortie.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="chancelio-") as t:
        travail = Path(t)
        programme = assembler_windows(travail) if WINDOWS else compiler_linux(travail)
        p = portable(programme, travail)
        if WINDOWS:
            with zipfile.ZipFile(sortie / f"Chancelio-{VERSION}-Windows-portable.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for f in sorted(p.rglob("*")):
                    if f.is_file():
                        z.write(f, f.relative_to(p.parent))
            installateur(programme, sortie)
        else:
            with tarfile.open(sortie / f"Chancelio-{VERSION}-Linux-x86_64-portable.tar.gz", "w:gz", compresslevel=6) as z:
                z.add(p, "Chancelio", filter=lambda i: i.replace(uid=0, gid=0, uname="root", gname="root", deep=False))
            appimage(programme, travail, sortie)
    fichiers = sorted(f for f in sortie.iterdir() if f.name.startswith("Chancelio-"))
    with open(sortie / "SHA256SUMS.txt", "w", encoding="utf-8", newline="\n") as s:
        for f in fichiers:
            with open(f, "rb") as b:
                s.write(f"{hashlib.file_digest(b, 'sha256').hexdigest()}  {f.name}\n")
            print(f"{f.name} : {f.stat().st_size / 1e6:.0f} Mo")


if __name__ == "__main__":
    main()
