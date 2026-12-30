"""Moteur de classement (score d'intérêt sur 100).

Le score mesure l'INTÉRÊT d'un concours (lot revendable, gratuité, accès
belge, règlement clair...). Ce n'est PAS une probabilité de gain : celle-ci
n'est affichée que si le nombre de lots ET de participants sont connus.
"""
from __future__ import annotations

import json
import math
from datetime import date

from .analyse import facilite_revente
from .outils import jours_restants

POIDS = {
    "revente": 25,
    "gratuit": 15,
    "belgique": 15,
    "reglement": 10,
    "valeur_verifiable": 10,
    "date_limite": 10,
    "temps": 10,
    "source": 5,
}


def calculer_score(c: dict, cond: dict | None = None, fiabilite_source: int | None = None,
                   ref: date | None = None) -> tuple[float, dict]:
    cond = cond or {}
    detail = {}

    # Lot utile et facile à revendre : facilité × valeur (échelle log, plafond ~1500 €)
    facilite = facilite_revente(c.get("lot_type") or "autre")
    valeur = c.get("valeur_estimee")
    if valeur:
        f_valeur = min(1.0, math.log10(1 + float(valeur)) / math.log10(1501))
    else:
        f_valeur = 0.35  # valeur inconnue : ni bonus ni pénalité forte
    detail["revente"] = round(POIDS["revente"] * facilite * (0.4 + 0.6 * f_valeur), 1)

    detail["gratuit"] = {"oui": 15, "inconnu": 5, "non": 0}[c.get("gratuit") or "inconnu"]
    detail["belgique"] = {"oui": 15, "inconnu": 6, "non": 0}[c.get("eligible_belgique") or "inconnu"]
    justifs = cond.get("justifications") or {}
    for cle, poste in (("gratuit", "gratuit"), ("eligible_belgique", "belgique")):
        if (c.get(cle) or "inconnu") == "inconnu" and (justifs.get(cle) or {}).get("confiance") == "probable":
            detail[poste] = 10  # indice favorable, à confirmer

    if cond.get("verifie_par_utilisateur"):
        detail["reglement"] = 10
    elif cond.get("automatisation") in ("autorisee", "interdite") or cond.get("url_reglement"):
        detail["reglement"] = 6
    elif cond.get("automatisation") == "ambigue":
        detail["reglement"] = 3
    else:
        detail["reglement"] = 2

    detail["valeur_verifiable"] = 10 if c.get("valeur_verifiable") and valeur else 0

    j = jours_restants(c.get("date_limite"), ref)
    if j is None:
        detail["date_limite"] = 3
    elif j < 0:
        detail["date_limite"] = 0
    elif j <= 3:
        detail["date_limite"] = 10
    elif j <= 7:
        detail["date_limite"] = 8
    elif j <= 30:
        detail["date_limite"] = 5
    else:
        detail["date_limite"] = 3

    duree = c.get("duree_estimee_min")
    if duree is None:
        detail["temps"] = 5
    elif duree <= 2:
        detail["temps"] = 10
    elif duree <= 5:
        detail["temps"] = 7
    elif duree <= 15:
        detail["temps"] = 4
    else:
        detail["temps"] = 1

    fiab = fiabilite_source if fiabilite_source is not None else 50
    detail["source"] = round(POIDS["source"] * max(0, min(100, fiab)) / 100, 1)

    total = sum(detail.values())
    statut = c.get("statut") or "actif"
    if statut in ("expire", "termine", "non_eligible"):
        total = 0.0
        detail["note"] = "Concours expiré, terminé ou non éligible : score ramené à 0."
    elif statut == "inaccessible":
        total *= 0.5
        detail["note"] = "Page inaccessible : score divisé par deux."
    return round(total, 1), detail


def niveau_confiance(c: dict, cond: dict | None, fiabilite_source: int | None) -> str:
    """Confiance dans les informations (pas dans les chances de gain)."""
    cond = cond or {}
    points = 0
    if cond.get("verifie_par_utilisateur"):
        points += 3
    if cond.get("url_reglement"):
        points += 1
    if c.get("valeur_verifiable"):
        points += 1
    if c.get("date_limite"):
        points += 1
    if (fiabilite_source or 0) >= 60:
        points += 1
    if c.get("eligible_belgique") == "oui" and c.get("gratuit") == "oui":
        points += 1
    return "haute" if points >= 5 else "moyenne" if points >= 3 else "basse"


def probabilite_texte(c: dict) -> str:
    lots = c.get("nb_lots")
    participants = c.get("nb_participants_connu")
    if lots and participants:
        p = min(1.0, lots / participants)
        return f"≈ {p:.2%} ({lots} lot(s) / {participants} participants déclarés)"
    return "Probabilité inconnue"


def detail_vers_texte(detail_json) -> str:
    if not detail_json:
        return ""
    d = json.loads(detail_json) if isinstance(detail_json, str) else detail_json
    noms = {"revente": "Revente", "gratuit": "Gratuité", "belgique": "Accès Belgique", "reglement": "Règlement",
            "valeur_verifiable": "Valeur vérifiable", "date_limite": "Date limite", "temps": "Temps requis",
            "source": "Fiabilité source"}
    parts = [f"{noms[k]} {v}/{POIDS[k]}" for k, v in d.items() if k in POIDS]
    if d.get("note"):
        parts.append(d["note"])
    return " · ".join(parts)
