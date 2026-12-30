"""Emplacements du programme et des données.

- depuis le code source : <projet>/donnees ;
- version portable (fichier « portable.txt » à côté du programme) : dossier « donnees » à côté du programme ;
- version installée : dossier personnel de l'utilisateur, conservé après une désinstallation.
CONCOURS_HOME impose un autre dossier (tests, essais isolés).
"""
import os
import sys
from pathlib import Path

RACINE_PROJET = Path(__file__).resolve().parent.parent  # ressources : config, docs, licences
_GELE = bool(getattr(sys, "frozen", False))  # Linux : programme produit par PyInstaller
COMPILE = _GELE or (RACINE_PROJET / "distribution.txt").is_file()  # Windows : Python officiel et dossier « programme »
DOSSIER_PROGRAMME = Path(sys.executable).resolve().parent if _GELE else RACINE_PROJET.parent if COMPILE else RACINE_PROJET


def est_portable() -> bool:
    """Version portable : fichier « portable.txt » à côté du programme (ou CHANCELIO_PORTABLE=1)."""
    return os.environ.get("CHANCELIO_PORTABLE") == "1" or (DOSSIER_PROGRAMME / "portable.txt").is_file()


def _dossier_personnel() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Chancelio"
    xdg = os.environ.get("XDG_DATA_HOME", "")
    return (Path(xdg) if os.path.isabs(xdg) else Path.home() / ".local" / "share") / "chancelio"


def dossier_donnees() -> Path:
    base = os.environ.get("CONCOURS_HOME")
    if base:
        chemin = Path(base)
    elif COMPILE and not est_portable():
        chemin = _dossier_personnel()
    else:
        chemin = DOSSIER_PROGRAMME / "donnees"
    neuf = not chemin.exists()
    chemin.mkdir(parents=True, exist_ok=True)
    if neuf and sys.platform != "win32":
        chemin.chmod(0o700)  # données personnelles : lisibles par l'utilisateur seul
    return chemin


def chemin_base() -> Path:
    return dossier_donnees() / "concours.db"


def dossier_sauvegardes() -> Path:
    d = dossier_donnees() / "sauvegardes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def dossier_journaux() -> Path:
    d = dossier_donnees() / "journaux"
    d.mkdir(parents=True, exist_ok=True)
    return d


def dossier_exports() -> Path:
    d = dossier_donnees() / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fichier_sources_defaut() -> Path:
    return RACINE_PROJET / "config" / "sources_defaut.json"
