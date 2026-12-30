"""Lecture du texte d'un règlement au format PDF (bibliothèque pypdf, facultative)."""
from __future__ import annotations

import io
import logging

PAGES_MAX = 40


def texte_pdf(contenu: bytes) -> str:
    """Texte du document, ou chaîne vide si le PDF est illisible, chiffré ou composé d'images."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        lecteur = PdfReader(io.BytesIO(contenu))
        return "\n".join((page.extract_text() or "") for page in lecteur.pages[:PAGES_MAX]).strip()
    except Exception:  # pypdf lève des erreurs variées sur les fichiers abîmés
        return ""
