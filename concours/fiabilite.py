"""Lecture fiable d'une page de concours.

Chaque information importante est accompagnée d'une justification : valeur retenue,
niveau de confiance et phrase qui l'établit. Une information absente reste « inconnu ».

Confiance : « sure » (écrit noir sur blanc), « probable » (indice, à confirmer).
"""
from __future__ import annotations

import re
from datetime import date

from .outils import extraire_montants, sans_accents, trouver_dates


def normaliser(texte: str) -> str:
    return sans_accents(texte or "").lower()


def phrases(texte: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?;])\s+|\n+", texte) if p.strip()]


def justification(valeur, confiance: str, extrait: str = "", origine: str = "page") -> dict:
    return {"valeur": valeur, "confiance": confiance, "extrait": re.sub(r"\s+", " ", extrait).strip()[:240],
            "origine": origine}


# --------------------------------------------------------------- Belgique

_BELGIQUE = re.compile(r"\b(belgique|belges?|benelux|toutes les provinces|union europeenne|"
                       r"espace economique europeen|monde entier|tous (les )?pays|toute l'europe)\b")
_AUTRES_PAYS = re.compile(r"\b(france|francais(es)?|dom[- ]tom|corse|suisses?|canada|canadiens?|quebec|"
                          r"luxembourg(eois)?|pays-bas|allemagne|monaco)\b")
_RESIDENCE = re.compile(r"\b(resid\w*|domicili\w*|habitants?|habitant|habitez|eligib\w*|majeur\w*|"
                        r"ouverte?s? (a|au|aux|en)|accessibles? (a|au|aux|en)|reserv\w* (a|au|aux)|"
                        r"valables? en|personnes? physiques?|uniquement en)\b")
# clauses juridiques citant la Belgique sans parler des participants
_CLAUSE_JURIDIQUE = re.compile(r"\b(legislations?|lois?|droit|tribuna\w+|juridictions?|donnees (a caractere )?personnel\w*|"
                               r"autorite de protection|registre|siege social|tva|bce)\b")
_EXCLUSION = re.compile(r"(\bhors|\bsauf|excepte|exclusion de|l'exception de|n'est pas ouvert \w+)( la| le| les)?"
                        r"( residents? de la| residents?)? (belgique|belges?)\b|\b(belgique|belges?) (est |sont )?exclue?s?\b")
_CONCOURS_BELGE = re.compile(r"\b(concours|jeu|tirage)( \w+){0,3} (belge|en belgique)\b")


def evaluer_belgique(texte: str, origine: str = "page") -> dict:
    """Un résident belge peut-il participer ? Le mot « Belgique » seul ne suffit jamais."""
    oui = non = indice = None
    for p in phrases(normaliser(texte)):
        if _EXCLUSION.search(p):
            return justification("non", "sure", p, origine)
        if _CLAUSE_JURIDIQUE.search(p) and not re.search(r"\b(resid\w*|domicili\w*|majeur\w*|ouverts?)\b", p):
            continue
        belge = _BELGIQUE.search(p)
        if belge and _RESIDENCE.search(p):
            oui = oui or p
        elif not belge and _AUTRES_PAYS.search(p) and _RESIDENCE.search(p):
            non = non or p
        elif _CONCOURS_BELGE.search(p):
            indice = indice or p
    if oui and non:
        return justification("inconnu", "probable", f"{oui} / {non}", origine)
    if oui:
        return justification("oui", "sure", oui, origine)
    if non:
        return justification("non", "sure", non, origine)
    if indice:
        return justification("inconnu", "probable", indice, origine)
    return justification("inconnu", "aucune", "", origine)


# --------------------------------------------------------------- gratuité

_GRATUIT_FORT = re.compile(
    r"(sans|aucune?)( aucune?)? (obligation|condition) d'achat|\bsans achat|\baucun achat|achat (n'est )?(pas|non) (requis|obligatoire|necessaire)|"
    r"\b(jeu|concours|jeu-concours|tirage|participation|inscription|formulaire|loterie|tombola)\b[^.]{0,60}\bgratuit|"
    r"\bgratuit(e|ement)?\b[^.]{0,40}\b(particip|inscri|jou(er|ez)|concours|jeu\b)|participez gratuitement|sans aucune obligation")
_NEGATIONS = re.compile(r"((sans|aucune?)( aucune?)? (obligation|condition) d'achat|\bsans achat( obligatoire)?|\baucun achat[^.]{0,40}|"
                        r"achat (n'est )?(pas|non) (requis|obligatoire|necessaire)|n'est (soumise?|subordonnee?) a aucune? [^.]{0,40}achat)")
_PAYANT = re.compile(
    r"achat obligatoire|obligation d'achat|preuves? d'achat|ticket de caisse|codes?-? ?barres?\b|avec achat|pour tout achat|"
    r"\bdes l'achat|lors de l'achat|(sms|appel|numero) surtaxe|frais de participation|participation payante|"
    r"\b090[0-6]\b|euros? par sms|€ ?/ ?(sms|appel|min)|eur/sms|\ben achetant\b|achetez\b[^.]{0,60}\b(gagn|particip)")
_ABONNES = re.compile(r"(reserve|exclusi\w+|uniquement)[^.\n]{0,40}\babonne|pour (nos|les) abonne|concours[^.\n]{0,20}\babonne\(")


def evaluer_gratuite(texte: str, reseau_social: bool = False, origine: str = "page") -> dict:
    gratuit = payant = None
    for p in phrases(normaliser(texte)):
        if _GRATUIT_FORT.search(p):
            gratuit = gratuit or p
        if _PAYANT.search(_NEGATIONS.sub(" ", p)) or _ABONNES.search(p):
            payant = payant or p
    if gratuit and payant:
        return justification("inconnu", "probable", f"{gratuit} / {payant}", origine)
    if payant:
        return justification("non", "sure", payant, origine)
    if gratuit:
        return justification("oui", "sure", gratuit, origine)
    if reseau_social:
        return justification("inconnu", "probable", "Participation sur un réseau social, aucun achat mentionné.", origine)
    return justification("inconnu", "aucune", "", origine)


# ----------------------------------------------------------------- valeur

_MONTANT = r"((?:€\s*)?\d[\d .\u00a0\u202f]*(?:,\d{1,2})?\s*(?:€|eur(?:os?)?\b))"
_VALEUR = re.compile(r"(?:d'une valeur|valeur|valant)[^0-9€\n]{0,40}" + _MONTANT)


def evaluer_valeur(titre: str, texte: str, lot: str | None = None) -> dict | None:
    """Valeur annoncée. Le titre l'emporte, puis la première « valeur de… » du texte.
    On ne retient jamais le plus gros montant de la page : il appartient souvent à un autre concours."""
    t, corps = normaliser(titre), normaliser(texte)
    for source, contenu in (("titre", t), ("page", corps)):
        m = _VALEUR.search(contenu)
        if m and (v := extraire_montants(m.group(1))):
            return justification(v[0], "sure", contenu[max(0, m.start() - 40):m.end() + 20], source)
        if source == "titre" and (v := extraire_montants(contenu)):
            return justification(v[0], "sure", contenu, source)
    if lot and (v := extraire_montants(normaliser(lot))):
        return justification(v[0], "sure", lot, "page")
    return None


# -------------------------------------------------- fiche des sites relais

_ETIQUETTES = {"date limite": "date_limite", "valeur du prix": "valeur", "valeur": "valeur", "ouvert a": "zone",
               "organisateur": "organisateur", "age minimum": "age", "frequence": "frequence"}
_LIGNE_FICHE = re.compile(r"^\W*(" + "|".join(sorted(_ETIQUETTES, key=len, reverse=True)) + r")\s*:?\s+(\S.{0,80})$")


def lire_fiche(texte: str, ref: date | None = None) -> dict:
    """Résumé « étiquette valeur » affiché par certains sites relais. Vide s'il n'y en a pas."""
    lignes = [l.strip() for l in (texte or "").splitlines() if l.strip()][:60]
    trouve: dict[str, str] = {}
    for i, ligne in enumerate(lignes):
        n = normaliser(ligne)
        m = _LIGNE_FICHE.match(n)
        if m:
            brut = ligne[len(ligne) - len(m.group(2)):] if len(n) == len(ligne) else m.group(2)
            trouve.setdefault(_ETIQUETTES[m.group(1)], brut.strip())
        elif n.strip(" :") in _ETIQUETTES and i + 1 < len(lignes):
            trouve.setdefault(_ETIQUETTES[n.strip(" :")], lignes[i + 1])
    # une seule étiquette peut être une coïncidence de mise en page
    if len(trouve) < 2:
        return {}
    res: dict = {}
    if d := trouver_dates(trouve.get("date_limite", ""), ref):
        res["date_limite"] = d[0][1]
    if v := extraire_montants(trouve.get("valeur", "")):
        res["valeur"] = v[0]
    zone = normaliser(trouve.get("zone", ""))
    if _BELGIQUE.search(zone) or re.search(r"wallonie|bruxelles|flandre", zone):
        res["belgique"] = trouve["zone"]
    if len(trouve.get("organisateur", "")) >= 2:
        res["organisateur"] = trouve["organisateur"][:80]
    return res


# ----------------------------------------------------------- organisateur

_MOT = r"(?:[\w&'\-]|\.(?=\w))+"
_ORGANISATEUR = re.compile(
    r"(?i:organise(?:e)? par|la societe|l'entreprise|la s\.?a\.?|la sprl|la srl|la bv|l'asbl)\s+(?:(?i:la societe|l'asbl)\s+)?"
    rf"((?=[A-Z0-9]){_MOT}(?:\s+(?=[A-Z0-9&]){_MOT}){{0,5}})")
_PAS_UN_NOM = {"organisatrice", "organisateur", "se", "ne", "dont", "qui", "est"}
_COMPTE_SOCIAL = re.compile(r"https?://(?:www\.)?(?:instagram|facebook|tiktok)\.com/@?([\w.\-]{3,40})/", re.I)


def trouver_organisateur(texte: str, url_participation: str | None = None) -> str | None:
    for m in _ORGANISATEUR.finditer(sans_accents(texte or "")):
        nom = m.group(1).strip(" .,-'")
        if 2 <= len(nom) <= 60 and nom.split()[0].lower() not in _PAS_UN_NOM:
            return nom
    m = _COMPTE_SOCIAL.match(url_participation or "")
    if m and m.group(1).lower() not in ("p", "reel", "groups", "photo", "watch", "share", "events", "permalink.php"):
        return "@" + m.group(1)
    return None


# ---------------------------------------------------------------- alertes

ALERTES = {
    "partage_donnees": "Vos données seraient transmises à des partenaires commerciaux",
    "abonnes": "Réservé aux abonnés",
    "paiement": "Demande une carte bancaire ou des frais",
    "sans_reglement": "Aucun règlement trouvé",
    "organisateur_inconnu": "Organisateur non identifié",
    "evenement_passe": "L'événement à gagner est déjà passé",
    "ancien": "Publié il y a longtemps, sans date de fin",
}
_PARTAGE = re.compile(r"(transmi\w+|partag\w+|communiqu\w+|ced\w+|utilis\w+)[^.]{0,80}\b(partenaires|sponsors|annonceurs)\b|"
                      r"\b(partenaires|sponsors)\b[^.]{0,80}(contacter|prospection|offres commerciales)")
_PAIEMENT = re.compile(r"(numero de |votre |par )carte (bancaire|de credit)|frais (de port|d'envoi|de dossier|de livraison)"
                       r"[^.]{0,30}(a (la |votre )?charge|payer|regler)")


def evenement_passe(titre: str, texte: str, publie_le: date | None, aujourd_hui: date) -> bool:
    """Des places pour un concert déjà passé : le concours est fini même si la page ne le dit pas."""
    dates = [d for _, d in trouver_dates(f"{titre}\n{(texte or '')[:1500]}", publie_le) if not publie_le or d > publie_le]
    return bool(dates) and max(dates) < aujourd_hui


def reperer_alertes(texte: str) -> list[str]:
    t = normaliser(texte)
    return [code for code, motif in (("partage_donnees", _PARTAGE), ("abonnes", _ABONNES), ("paiement", _PAIEMENT))
            if motif.search(t)]
