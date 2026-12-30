"""Libellés affichés et lecture des saisies, communs aux interfaces."""
from __future__ import annotations

from .depot import ErreurMetier
from .outils import date_depuis_iso, parse_date_fr

LIBELLES = {
    "categorie": {"automatisable": "Automatisation autorisée", "manuel": "Manuel", "a_verifier": "À vérifier"},
    "statut": {"actif": "Actif", "expire": "Expiré", "termine": "Terminé", "inaccessible": "Inaccessible",
               "non_eligible": "Non éligible"},
    "participation": {"en_attente": "En attente", "confirmee": "Confirmée", "gagnee": "Gagnée", "perdue": "Perdue",
                      "annulee": "Annulée", "a_verifier": "À vérifier", "echec": "Échec"},
    "lot": {"a_recevoir": "À recevoir", "recu": "Reçu", "a_vendre": "À vendre", "en_vente": "En vente",
            "vendu": "Vendu", "conserve": "Conservé"},
    "automatisation": {"autorisee": "Autorisée (explicitement)", "interdite": "Interdite", "ambigue": "Ambiguë",
                       "inconnue": "Inconnue"},
    "tri": {"oui": "Oui", "non": "Non", "inconnu": "Inconnu"},
    "mode": {"formulaire": "Formulaire web", "reseau_social": "Réseau social", "email": "E-mail", "sms": "SMS",
             "courrier": "Courrier", "inconnu": "Inconnu"},
    "periode": {"total": "au total", "jour": "par jour", "semaine": "par semaine"},
    "priorite": {1: "Haute", 2: "Normale", 3: "Basse"},
}


def libelle(groupe: str, valeur) -> str:
    return LIBELLES.get(groupe, {}).get(valeur, "" if valeur is None else str(valeur))


def cle_depuis_libelle(groupe: str, texte: str):
    for k, v in LIBELLES.get(groupe, {}).items():
        if v == texte:
            return k
    return texte


def date_saisie(texte: str, obligatoire=False) -> str | None:
    texte = (texte or "").strip()
    if not texte:
        if obligatoire:
            raise ErreurMetier("Date obligatoire.")
        return None
    d = date_depuis_iso(texte) if len(texte) == 10 and texte[4] == "-" else parse_date_fr(texte)
    if d is None:
        raise ErreurMetier(f"Date non reconnue : « {texte} » (format JJ/MM/AAAA).")
    return d.isoformat()


def montant_affiche(v) -> str:
    """2200.0 -> « 2200 » ; 12.5 -> « 12,50 » (format de saisie accepté en retour)."""
    if v is None or v == "":
        return ""
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:.2f}".replace(".", ",")


def entier_saisie(texte, nom, minimum=None):
    texte = (str(texte) if texte is not None else "").strip()
    if not texte:
        return None
    try:
        v = int(texte)
    except ValueError:
        raise ErreurMetier(f"« {nom} » doit être un nombre entier.")
    if minimum is not None and v < minimum:
        raise ErreurMetier(f"« {nom} » doit être au moins {minimum}.")
    return v
