"""Reconnaissance des champs d'un formulaire et décision de préremplissage.

Règle générale : au moindre doute, le champ est laissé à l'utilisateur. Rien n'est
inventé, aucune case n'est cochée, aucune question ne reçoit de réponse.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from .outils import sans_accents

LIBELLES = {
    "civilite": "Civilité", "prenom": "Prénom", "nom": "Nom", "nom_complet": "Prénom et nom", "email": "E-mail",
    "telephone": "Téléphone", "adresse": "Adresse", "rue": "Rue", "numero": "Numéro", "boite": "Boîte",
    "code_postal": "Code postal", "ville": "Localité", "pays": "Pays", "date_naissance": "Date de naissance",
    "jour": "Jour de naissance", "mois": "Mois de naissance", "annee": "Année de naissance",
}
AUTOCOMPLETE = {
    "honorific-prefix": "civilite", "sex": "civilite", "given-name": "prenom", "family-name": "nom", "name": "nom_complet",
    "email": "email", "tel": "telephone", "tel-national": "telephone", "street-address": "adresse",
    "address-line1": "adresse", "postal-code": "code_postal", "address-level2": "ville", "country": "pays",
    "country-name": "pays", "bday": "date_naissance", "bday-day": "jour", "bday-month": "mois", "bday-year": "annee",
}
MOTS_CONSENTEMENT = ("reglement", "conditions", "cgu", "terms", "accepte", "consent", "rgpd", "gdpr", "privacy",
                     "confidentialite", "accord", "agree", "voorwaarden", "akkoord")
MOTS_MARKETING = ("newsletter", "offre", "partenaire", "marketing", "optin", "opt in", "promo", "commercial",
                  "publicite", "sms", "actualites", "nieuwsbrief", "aanbieding", "partners", "bons plans", "nouveautes")

# Champs qui parlent de quelqu'un ou de quelque chose d'autre que le participant
_AUTRE = re.compile(r"\b(societe|entreprise|company|bedrijf|organisation|organization|magasin|winkel|ami|amis|amie|friend|vriend"
                    r"|parrain\w*|filleul\w*|enfant|conjoint|pseudo\w*|user ?name|nom d utilisateur|login|instagram|facebook|tiktok"
                    r"|tva|vat|btw|iban|promo|coupon|ticket|client|klant\w*|carte|card|urgence|complement|line ?2|adresse ?2|ip)\b")
_QUESTION = re.compile(r"\b(quel|quelle|quels|quelles|combien|qui|ou se|comment|pourquoi|quand|welke?|hoeveel|wie|waar|wat|which|what|how)\b")
_DE_SOI = re.compile(r"\b(votre|vos|ton|ta|tes|mon|ma|uw|jouw|je|your|my|mijn)\b")

_REGLES = [  # l'ordre compte
    ("email", r"\b(e ?mail\w*|courriel|mail|adresse electronique)\b"),
    ("telephone", r"\b(tel|telephone|telefoon\w*|phone\w*|gsm|mobile|mobiel|portable)\b"),
    ("jour", r"\b(jour|day|dag)\b.*\b(naissance|birth|geboorte)\b|\b(naissance|birth|geboorte)\b.*\b(jour|day|dag|jj|dd)$"),
    ("mois", r"\b(mois|month|maand)\b.*\b(naissance|birth|geboorte)\b|\b(naissance|birth|geboorte)\b.*\b(mois|month|maand|mm)$"),
    ("annee", r"\b(annee|year|jaar)\b.*\b(naissance|birth|geboorte)\b|\b(naissance|birth|geboorte)\b.*\b(annee|year|jaar|aaaa|yyyy)$"),
    ("date_naissance", r"\b(naissance|date ?naiss\w*|birth\w*|dob|geboorte\w*|ne\(?e?\)? le)\b"),
    ("nom_complet", r"\b(noms? (et |& |/ )?prenoms?|prenoms? (et |& |/ )?noms?|nom complet|full ?name|volledige naam"
                    r"|voornaam (en )?(achter)?naam|naam (en )?voornaam)\b"),
    ("prenom", r"\b(prenoms?|first ?name|fname|given ?name|voornaam|forename)\b"),
    ("nom", r"\b(nom|last ?name|lname|surname|family ?name|achternaam|familienaam)\b"),
    ("nom?", r"^(your |full |uw |je )?(name|naam)$"),
    ("code_postal", r"\b(code ?postal|postal ?code|post ?code|postnummer|zip ?code|zip|cp|npa)\b"),
    ("rue", r"\b(rue|street\w*|straat\w*)\b"),
    ("numero", r"^(n|no|nr|num|numero|number|huisnummer|huisnr|house ?number|street ?number|numero de (rue|maison|la maison))$"),
    ("boite", r"^(boite|bte|bus|box|busnummer|boite postale|n(umero)? de boite)$"),
    ("adresse", r"\b(adresse|address|adres)( ?(line )?1)?\b"),
    ("ville", r"\b(ville|city|localite|commune|town|gemeente|stad|woonplaats)\b"),
    ("pays", r"^(pays|country|land)\b|\bpays de residence\b"),
    ("civilite", r"\b(civil|civilite|salutation|gender|genre|sexe|aanspreking|aanhef|geslacht)\b|^(titre|title)$"),
]
_REGLES = [(c, re.compile(m)) for c, m in _REGLES]

_CIVILITES = {"m": {"monsieur", "m", "mr", "homme", "man", "male", "masculin", "de heer", "dhr", "heer", "h"},
              "f": {"madame", "mme", "mrs", "ms", "femme", "female", "feminin", "mevrouw", "mevr", "vrouw", "woman", "f", "v"}}
_PAYS = {"belgique", "belgie", "belgium", "belgien", "be", "bel"}
_MOIS = [("janvier", "januari", "january", "jan"), ("fevrier", "februari", "february", "fev", "feb"),
         ("mars", "maart", "march", "mar", "mrt"), ("avril", "april", "avr", "apr"), ("mai", "mei", "may"),
         ("juin", "juni", "june", "jun"), ("juillet", "juli", "july", "juil", "jul"), ("aout", "augustus", "august", "aug"),
         ("septembre", "september", "sept", "sep"), ("octobre", "oktober", "october", "oct", "okt"),
         ("novembre", "november", "nov"), ("decembre", "december", "dec")]


def normaliser(texte: str | None) -> str:
    """« firstName », « first_name » et « First name * » donnent « first name »."""
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", texte or "")
    return re.sub(r"[^a-z0-9]+", " ", sans_accents(t).lower()).strip()


@dataclass
class Champ:
    """Champ tel que vu dans la page (navigateur ou HTML)."""
    index: int = 0
    nom: str = ""
    identifiant: str = ""
    type: str = "text"
    libelle: str = ""
    placeholder: str = ""
    autocomplete: str = ""
    requis: bool = False
    visible: bool = True
    modifiable: bool = True
    valeur: str = ""
    coche: bool = False
    options: list = None          # [(valeur, texte)]
    longueur_max: int = 0
    touche: bool = False          # choix déjà fait par l'utilisateur dans la page


@dataclass
class Decision:
    champ: Champ
    action: str                   # remplir | decocher | laisser
    sorte: str                    # profil | accord | marketing | question | fichier | compte | inconnu
    valeur: str = ""
    message: str = ""
    cle: str = ""

    @property
    def titre(self) -> str:
        c = self.champ
        if c.type == "radio" and not c.libelle and c.options:
            return " / ".join(str(o[1]) for o in c.options)[:140]
        return (c.libelle or c.placeholder or c.nom or c.identifiant or "champ sans nom").strip()[:140]


def reconnaitre(champ) -> str | None:
    """Information du profil demandée par ce champ, ou None s'il y a un doute."""
    auto = (getattr(champ, "autocomplete", "") or "").lower().split()
    libelle = normaliser(champ.libelle)
    placeholder = normaliser(champ.placeholder)
    technique = [normaliser(champ.nom), normaliser(champ.identifiant)]
    if _AUTRE.search(" | ".join([libelle, placeholder])) or any(_AUTRE.search(t) for t in technique):
        if champ.type not in ("email", "tel") or _AUTRE.search(libelle + " | " + placeholder):
            return None
    if _QUESTION.search(libelle) and not _DE_SOI.search(libelle):
        return None
    if len(libelle.split()) > 14:
        return None
    if auto and auto[-1] in AUTOCOMPLETE:
        return AUTOCOMPLETE[auto[-1]]
    if champ.type == "email":
        return "email"
    for texte in (libelle, placeholder, *technique):
        if not texte:
            continue
        for cle, motif in _REGLES:
            if motif.search(texte):
                return cle
    if champ.type == "tel":  # en dernier : ce type sert aussi à des dates et à des codes postaux
        return "telephone"
    return "civilite" if _choix_de_civilite(champ) else None


def _choix_de_civilite(champ) -> bool:
    """Liste sans titre clair, mais dont tous les choix sont « Madame », « Monsieur » ou neutres."""
    if champ.type not in ("radio", "select", "select-one") or normaliser(champ.libelle):
        return False
    textes = {normaliser(o[1]) for o in getattr(champ, "options", None) or [] if isinstance(o, (list, tuple))}
    connus = [g & textes for g in _CIVILITES.values()]
    neutres = {"", "autre", "other", "x", "choisir", "civilite", "selectionner", "selectionnez", "non precise"}
    return all(connus) and textes <= set().union(*_CIVILITES.values()) | neutres


def lire_naissance(texte: str) -> date | None:
    """Date JJ/MM/AAAA (ou AAAA-MM-JJ) réelle et passée ; aucune interprétation."""
    m = re.fullmatch(r"(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4})", texte.strip())
    i = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", texte.strip())
    if not (m or i):
        return None
    try:
        d = date(int(m[3]), int(m[2]), int(m[1])) if m else date(int(i[1]), int(i[2]), int(i[3]))
    except ValueError:
        return None
    return d if date(1900, 1, 1) <= d < date.today() else None


def valeurs(profil: dict) -> dict:
    """Profil enrichi des formes demandées par les formulaires, sans rien inventer."""
    v = {k: str(x).strip() for k, x in (profil or {}).items() if x and str(x).strip()}
    if v.get("prenom") and v.get("nom"):
        v["nom_complet"] = f"{v['prenom']} {v['nom']}"
    m = re.fullmatch(r"(?P<rue>\D.*?)[\s,]+(?P<num>\d+\s?[a-zA-Z]?(?:[-/]\d+)?)(?:[\s,]*(?:bte|boite|boîte|bus|b\.)\s*(?P<boite>\w+))?",
                     v.get("adresse", ""), re.I)
    if m:
        v["rue"], v["numero"] = m["rue"].strip(" ,"), m["num"].strip()
        if m["boite"]:
            v["boite"] = m["boite"]
    d = lire_naissance(v.get("date_naissance", ""))
    if d:
        v.update(jour=f"{d.day:02d}", mois=f"{d.month:02d}", annee=str(d.year), date_iso=d.isoformat())
    return v


def valeur_pour(champ, cle: str, v: dict, presents: set) -> str:
    """Valeur à écrire, selon les autres champs présents (rue seule, rue et numéro…)."""
    if cle in ("adresse", "rue"):
        if "numero" in presents:
            return v.get("rue", "")
        if "boite" in presents:
            return f"{v['rue']} {v['numero']}" if v.get("rue") else ""
        return v.get("adresse", "")
    if cle == "date_naissance":
        return _date_pour(champ, v)
    return v.get(cle, "")


def _date_pour(champ, v: dict) -> str:
    if "date_iso" not in v:
        return ""
    a, m, j = v["date_iso"].split("-")
    if champ.type == "date":
        return v["date_iso"]
    modele = sans_accents(f"{champ.placeholder} {champ.libelle}").lower()
    if re.search(r"(aaaa|yyyy|jjjj)\s*-\s*mm\s*-\s*(jj|dd)", modele):
        return v["date_iso"]
    if re.search(r"mm\s*/\s*(jj|dd)\s*/\s*(aaaa|yyyy)", modele):
        return f"{m}/{j}/{a}"
    sep = re.search(r"(?:jj|dd)\s*([-./ ])\s*mm", modele)
    return (sep.group(1) if sep else "/").join((j, m, a))


def choisir_option(cle: str, valeur: str, options) -> str | None:
    """Valeur de l'option correspondant au profil ; None si aucune n'est certaine."""
    voulu = normaliser(valeur)
    if not voulu:
        return None

    def convient(texte: str) -> bool:
        t = normaliser(texte)
        if not t:
            return False
        if t == voulu:
            return True
        if cle == "civilite":
            return any(t in g and voulu in g for g in _CIVILITES.values())
        if cle == "pays":
            return t in _PAYS and voulu in _PAYS
        if cle in ("jour", "mois", "annee") and t.isdigit() and voulu.isdigit():
            return int(t) == int(voulu)
        return cle == "mois" and voulu.isdigit() and t in _MOIS[int(voulu) - 1]

    options = [(str(o[0]), str(o[1])) for o in options or []]
    # le texte affiché prime : la valeur interne « 0 » peut désigner janvier
    for position in (1, 0):
        trouvees = [o[0] for o in options if convient(o[position])]
        if len(set(trouvees)) == 1:
            return trouvees[0]
        if trouvees:
            return None
    return None


def _est_vide(champ) -> bool:
    return champ.type in ("select", "select-one", "radio") or not (champ.valeur or "").strip()


def decider(champs: list, profil: dict) -> list[Decision]:
    """Décide, pour chaque champ visible, ce qui est rempli et ce qui reste à l'utilisateur."""
    v = valeurs(profil)
    utiles = [c for c in champs if c.type not in ("hidden", "submit", "button", "reset", "image", "search")]
    # Un champ invisible est souvent un piège à robots : ni rempli, ni signalé.
    utiles = [c for c in utiles if c.visible]
    cles = {c.index: reconnaitre(c) for c in utiles if c.type not in ("checkbox", "file", "password", "textarea")}
    # « Jour / Mois / Année » sans autre précision : seulement si les trois sont présents
    seuls = {}
    for c in utiles:
        if c.index in cles and cles[c.index] is None:
            t = normaliser(c.libelle) or normaliser(c.placeholder) or normaliser(c.nom)
            for cle, mots in (("jour", ("jour", "jj", "day", "dd", "dag")), ("mois", ("mois", "mm", "month", "maand")),
                              ("annee", ("annee", "aaaa", "year", "yyyy", "jaar", "jjjj"))):
                if t in mots:
                    seuls.setdefault(cle, []).append(c.index)
    if len(seuls) == 3 and all(len(x) == 1 for x in seuls.values()):
        cles.update({x[0]: cle for cle, x in seuls.items()})
    presents = set(cles.values())
    decisions, radios = [], set()
    for c in utiles:
        texte = normaliser(f"{c.libelle} {c.nom} {c.identifiant}")
        if c.type == "password":
            decisions.append(Decision(c, "laisser", "compte", message="Mot de passe : à saisir toi-même."))
        elif c.type == "file":
            decisions.append(Decision(c, "laisser", "fichier", message="Fichier à joindre toi-même."))
        elif c.type == "checkbox":
            decisions.append(_decider_case(c, texte))
        elif c.type == "textarea":
            decisions.append(Decision(c, "laisser", "question", message="Réponse libre : à écrire toi-même."))
        else:
            cle = cles[c.index]
            if cle == "nom?":
                cle = "nom" if "prenom" in presents else "nom_complet"
            if c.type == "radio":
                if c.nom and c.nom in radios:
                    continue
                radios.add(c.nom)
            decisions.append(_decider_champ(c, cle, v, presents))
    return decisions


def _decider_case(c, texte: str) -> Decision:
    accord = any(m in texte for m in MOTS_CONSENTEMENT)
    marketing = any(re.search(rf"\b{m}", texte) for m in MOTS_MARKETING)
    reglement = any(m in texte for m in ("reglement", "conditions", "cgu", "voorwaarden", "terms"))
    if marketing and not reglement and not c.requis:
        if c.coche and c.modifiable:
            return Decision(c, "decocher", "marketing", message="Publicité facultative : case décochée.")
        return Decision(c, "laisser", "marketing", message="Publicité facultative : laissée vide.")
    if marketing:
        return Decision(c, "laisser", "accord", message="Accord obligatoire mêlé à de la publicité : lis avant de cocher.")
    if accord:
        return Decision(c, "laisser", "accord", message="À lire et à cocher toi-même.")
    return Decision(c, "laisser", "question", message="Case à décider toi-même.")


def _decider_champ(c, cle: str | None, v: dict, presents: set) -> Decision:
    choix = c.type in ("select", "select-one", "radio", "select-multiple")
    if cle is None:
        return Decision(c, "laisser", "question" if choix else "inconnu",
                        message="Question : à toi de répondre." if choix else "Champ non reconnu : à remplir toi-même.")
    valeur = valeur_pour(c, cle, v, presents)
    if not valeur:
        texte = "pas de boîte dans ton adresse" if cle == "boite" else "absent de ton profil"
        return Decision(c, "laisser", "inconnu", message=f"{LIBELLES[cle]} : {texte}.", cle=cle)
    if c.touche:
        return Decision(c, "laisser", "profil", message="Choix déjà fait : non modifié.", cle=cle)
    if not c.modifiable:
        return Decision(c, "laisser", "inconnu", message="Champ verrouillé par la page.", cle=cle)
    if choix:
        option = choisir_option(cle, valeur, c.options)
        if option is None:
            return Decision(c, "laisser", "inconnu", message=f"{LIBELLES[cle]} : choix à faire toi-même.", cle=cle)
        valeur = option
    elif c.type in ("number", "range") and not valeur.isdigit():
        return Decision(c, "laisser", "inconnu", message=f"{LIBELLES[cle]} : format non accepté.", cle=cle)
    elif c.longueur_max and 0 < c.longueur_max < len(valeur):
        return Decision(c, "laisser", "inconnu", message=f"{LIBELLES[cle]} : trop long pour ce champ.", cle=cle)
    if not _est_vide(c):
        return Decision(c, "laisser", "profil", message="Déjà rempli : non modifié.", cle=cle)
    return Decision(c, "remplir", "profil", valeur, f"{LIBELLES[cle]} de ton profil.", cle)
