"""Participation assistée : contrôles, ouverture de la fenêtre, enregistrement du résultat."""
from __future__ import annotations

import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

from . import chemins, journal
from .depot import ConcoursIndisponible, Depot, ErreurMetier
from .extraction import est_reseau_social
from .outils import est_expire, valider_url
from .participation_auto import Profil

log = journal.logger("assistant")

AVERTISSEMENTS = {
    "partage_donnees": "Les données peuvent être transmises à des partenaires publicitaires : lis les accords.",
    "sans_reglement": "Aucun règlement n'a été trouvé.",
    "organisateur_inconnu": "L'organisateur n'est pas identifié.",
    "abonnes": "Ce concours semble réservé aux abonnés.",
    "paiement": "Un achat ou un paiement semble demandé.",
}


def disponible() -> bool:
    try:
        return find_spec("PySide6.QtWebEngineWidgets") is not None
    except ModuleNotFoundError:
        return False


def preparer(depot: Depot, cid: int) -> dict:
    """Contrôle le concours et construit la demande transmise à la fenêtre."""
    depot.verifier_participation_possible(cid, "manuelle")
    c = depot.concours(cid)
    if est_expire(c["date_limite"]) or c["statut"] in ("expire", "termine"):
        raise ConcoursIndisponible("Ce concours est terminé.")
    if c["gratuit"] == "non":
        raise ErreurMetier("Ce concours n'est pas gratuit : Chancelio ne l'ouvre pas en participation assistée.")
    if c["eligible_belgique"] == "non":
        raise ErreurMetier("Ce concours n'est pas ouvert à la Belgique.")
    url = valider_url(c["url_participation"] or c["url"])
    if est_reseau_social(url):
        raise ErreurMetier("Ce concours se joue sur un réseau social : ouvre-le avec « Ouvrir le concours ».")
    profil = Profil(depot).lire()
    if not (profil.get("prenom") and profil.get("nom") and profil.get("email")):
        raise ErreurMetier("Complète d'abord ton profil : prénom, nom et e-mail au minimum.")
    avis = [AVERTISSEMENTS[a] for a in depot.conditions(cid).get("alertes") or [] if a in AVERTISSEMENTS]
    if c["eligible_belgique"] != "oui":
        avis.append("L'accès depuis la Belgique n'est pas confirmé : vérifie le règlement.")
    if c["gratuit"] != "oui":
        avis.append("La gratuité n'est pas confirmée : vérifie le règlement.")
    return {"url": url, "titre": c["titre"], "profil": profil, "avertissements": avis,
            "apparence": {"theme": depot.parametre("theme"), "taille": depot.parametre_int("taille_texte", 100)}}


def protection_navigateur() -> bool:
    """Sous Linux, le navigateur intégré exige l'isolation du système. Chancelio ne la désactive jamais."""
    if not sys.platform.startswith("linux"):
        return True
    try:
        if Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns").read_text().strip() == "1":
            return False
    except OSError:
        pass
    try:
        return subprocess.run(["unshare", "--user", "--map-root-user", "true"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return True  # outil absent : la fenêtre dira elle-même si elle ne peut pas s'ouvrir


def commande() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--formulaire"]
    return [sys.executable, "-X", "utf8", str(chemins.RACINE_PROJET / "main.pyw"), "--formulaire"]


def ouvrir_fenetre(demande: dict) -> dict:
    """Ouvre la fenêtre et attend sa fermeture (à appeler hors du fil de l'interface)."""
    if not protection_navigateur():
        raise ErreurMetier("Ce système bloque l'isolation du navigateur intégré. Pour ta sécurité, Chancelio ne l'ouvre pas : utilise "
                           "« Ouvrir le concours », puis « J'ai participé… ». Voir le guide, partie Dépannage.")
    p = subprocess.run(commande(), input=json.dumps(demande).encode("utf-8"), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    lignes = p.stdout.decode("utf-8", "replace").strip().splitlines()
    if p.returncode or not lignes:
        log.error("Fenêtre assistée interrompue (code %s)", p.returncode)
        raise ErreurMetier("La fenêtre de participation s'est arrêtée. Rien n'a été enregistré : si tu avais déjà envoyé "
                           "le formulaire, utilise « J'ai participé… ».")
    return json.loads(lignes[-1])


def enregistrer(depot: Depot, cid: int, resultat: dict) -> int | None:
    """Enregistre la participation ; « confirmée » seulement avec le message affiché par le site."""
    if not resultat.get("participation"):
        return None
    preuve = resultat.get("confirmation")
    if preuve:
        texte = json.dumps({"message_trouve": preuve, "domaine": resultat.get("domaine"),
                            "horodatage": resultat.get("horodatage"), "origine": "page du site"}, ensure_ascii=False)
        return depot.enregistrer_participation(cid, "manuelle", "confirmee", confirmation_recue=True, preuve=texte,
                                               notes="Participation assistée, confirmation affichée par le site.")
    return depot.enregistrer_participation(cid, "manuelle", "a_verifier",
                                           notes="Participation assistée, sans message de confirmation reconnu.")
