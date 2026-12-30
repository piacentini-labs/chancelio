"""Emplacements des données locales.

Par défaut tout est rangé dans <projet>/donnees. La variable d'environnement
CONCOURS_HOME permet d'utiliser un autre dossier (tests, essais isolés).
"""
import os
from pathlib import Path

RACINE_PROJET = Path(__file__).resolve().parent.parent


def est_portable() -> bool:
    """Version portable : fichier « portable.txt » à côté du programme (ou CHANCELIO_PORTABLE=1)."""
    return os.environ.get("CHANCELIO_PORTABLE") == "1" or (RACINE_PROJET / "portable.txt").is_file()


def dossier_donnees() -> Path:
    base = os.environ.get("CONCOURS_HOME")
    chemin = Path(base) if base else RACINE_PROJET / "donnees"
    chemin.mkdir(parents=True, exist_ok=True)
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
