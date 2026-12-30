"""Journalisation fichier sans secrets (adresses e-mail, mots de passe, jetons masqués)."""
from __future__ import annotations

import logging
import re
import threading
from logging.handlers import RotatingFileHandler

from . import chemins

_valeurs_sensibles: set[str] = set()
_verrou = threading.Lock()

_MOTIFS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[e-mail masqué]"),
    (re.compile(r"(?i)(pass(word)?|mot_de_passe|mdp|token|jeton|api[_-]?key|cle_api|secret|cookie|session|authorization)"
                r"(\s*[=:]\s*|\"\s*:\s*\")([^\s&\"',;]+)"), r"\1\3[masqué]"),
    (re.compile(r"(?i)bearer\s+[\w.\-]+"), "Bearer [masqué]"),
]


def enregistrer_valeurs_sensibles(valeurs) -> None:
    """Ajoute des valeurs (ex. nom, téléphone du profil) à masquer dans les journaux."""
    with _verrou:
        for v in valeurs:
            if v and isinstance(v, str) and len(v.strip()) >= 3:
                _valeurs_sensibles.add(v.strip())


def masquer(texte: str) -> str:
    if not texte:
        return texte
    texte = str(texte)
    with _verrou:
        sensibles = sorted(_valeurs_sensibles, key=len, reverse=True)
    for v in sensibles:
        texte = texte.replace(v, "[donnée personnelle masquée]")
    for motif, remplacement in _MOTIFS:
        texte = motif.sub(remplacement, texte)
    return texte


class FiltreSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = masquer(message)
        record.args = ()
        return True


_configure = False


def configurer() -> logging.Logger:
    global _configure
    log = logging.getLogger("concours")
    if _configure:
        return log
    log.setLevel(logging.INFO)
    gestionnaire = RotatingFileHandler(chemins.dossier_journaux() / "application.log",
                                       maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    gestionnaire.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s : %(message)s"))
    gestionnaire.addFilter(FiltreSecrets())
    log.addHandler(gestionnaire)
    _configure = True
    return log


def logger(nom: str = "concours") -> logging.Logger:
    configurer()
    return logging.getLogger(nom if nom.startswith("concours") else f"concours.{nom}")
