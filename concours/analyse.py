"""Analyse prudente des pages et règlements : gratuité, éligibilité belge,
automatisation autorisée, obstacles nécessitant une intervention humaine,
puis détermination de la catégorie (automatisable / manuel / à vérifier).

Principe : en cas de doute, la réponse est « inconnu » et le concours part
vers l'onglet manuel. L'analyse ne devine jamais une autorisation.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date

from . import fiabilite
from .outils import extraire_date_limite, jours_restants, sans_accents

# ------------------------------------------------------------ types de lots
TYPES_LOTS = {
    "argent":        (("cheque", "virement", "cash", "argent", "euros en especes", "carte prepayee", "paypal"), 1.0),
    "smartphone":    (("smartphone", "iphone", "samsung galaxy", "google pixel", "telephone portable", "gsm"), 0.95),
    "ordinateur":    (("ordinateur", "pc portable", "pc gamer", "laptop", "macbook", "imac", "chromebook"), 0.9),
    "televiseur":    (("televiseur", "tv", "television", "videoprojecteur", "home cinema"), 0.85),
    "high-tech":     (("tablette", "ipad", "ecouteurs", "airpods", "casque audio", "casque bluetooth", "casque",
                       "montre connectee", "montre garmin", "montre sport", "garmin", "apple watch", "enceinte", "sonos",
                       "camera", "gopro", "appareil photo", "drone", "trottinette electrique", "velo electrique",
                       "lunettes connectees", "meta ray-ban", "high-tech"), 0.9),
    "jeux video":    (("playstation", "ps5", "ps6", "xbox", "nintendo", "switch", "console", "jeu video", "jeux video",
                       "steam deck"), 0.9),
    "voiture":       (("voiture", "vehicule", "automobile", "scooter", "moto", "citadine", "suv"), 0.7),
    "immobilier":    (("maison a gagner", "une maison", "appartement", "studio a gagner", "bien immobilier"), 0.3),
    "electromenager": (("machine a cafe", "machine expresso", "machine a expresso", "nespresso", "thermomix",
                        "robot cuiseur", "robot de cuisine", "robot lave-vitre", "robot aspirateur", "airfryer", "friteuse",
                        "aspirateur", "lave-vaisselle", "lave-linge", "refrigerateur", "four", "kitchenaid", "blender",
                        "dyson", "grille-pain", "bouilloire", "electromenager"), 0.75),
    "bon d'achat":   (("bon d'achat", "bons d'achat", "bon d'achats", "bons d'achats", "carte cadeau", "cartes cadeaux",
                       "carte-cadeau", "cartes-cadeaux", "e-carte", "cheque cadeau", "cheques cadeaux", "cheque-cadeau",
                       "cheques-cadeaux", "gift card", "voucher", "bon shopping", "bon de", "bons de", "shopping"), 0.6),
    "mode/luxe":     (("sac", "montre", "bijou", "bijoux", "parfum", "lunettes", "maroquinerie", "vetement", "sneaker",
                       "chaussure", "basket", "tenue", "robe", "manteau", "luxe"), 0.6),
    "billet d'avion": (("billet d'avion", "billets d'avion", "vol aller-retour", "vols aller-retour", "aller-retour"), 0.3),
    "billets/sorties": (("place", "billet", "ticket", "duo-ticket", "concert", "festival", "spectacle",
                         "match", "cinema", "entree", "pass"), 0.35),
    "voyage":        (("voyage", "sejour", "week-end", "weekend", "citytrip", "city trip", "croisiere", "nuit",
                       "hotel", "vacances", "escapade", "spa"), 0.2),
    "maison/jardin": (("canape", "meuble", "matelas", "literie", "barbecue", "poele", "casserole", "vaisselle", "bougie",
                       "decoration", "sapin", "fleurs", "jardin", "bricolage", "linge de lit"), 0.45),
    "beaute":        (("cosmetique", "maquillage", "soin", "creme", "coffret beaute", "shampoing"), 0.35),
    "alimentation":  (("chocolat", "biere", "vin", "panier gourmand", "repas", "restaurant", "box repas", "bouteille",
                       "champagne", "colis gourmand", "cafe"), 0.15),
    "livres/culture": (("livre", "bd", "roman", "magazine", "dvd", "vinyle", "album"), 0.3),
}
FACILITE_REVENTE_DEFAUT = 0.3
_RE_TYPES = {type_lot: re.compile(r"(?<![\w-])(" + "|".join(re.escape(m) for m in sorted(mots, key=len, reverse=True)) +
                                  r")(?:s|x)?(?!\w)") for type_lot, (mots, _) in TYPES_LOTS.items()}


def classer_lot(texte: str) -> tuple[str, float]:
    """Le lot est la première chose nommée : « canapé 4 places » est un canapé, pas des places.
    À position égale, l'expression la plus longue l'emporte (« montre connectée » avant « montre »)."""
    t = sans_accents(texte or "").lower()
    trouves = [(m.start(), -len(m.group(1)), type_lot) for type_lot, rx in _RE_TYPES.items() if (m := rx.search(t))]
    # une somme n'est le lot que si elle est gagnée directement (« gagnez 200 € », « 500 € à gagner »)
    montant = re.search(r"(?:^\W*|\b(?:gagne[zr]?|remporte[zr]?|gagner|jusqu'a)\s*:?\s+)\d[\d .]*\s*(?:€|euros?\b)", t)
    if montant and (not trouves or montant.start() < min(trouves)[0]) and not re.search(r"valeur|bon|carte|cheque", t[:montant.start()]):
        suite = t[montant.end():montant.end() + 40]
        type_lot = "bon d'achat" if re.match(r"\s*(de shopping|chez|a depenser|d'achats?|de courses|de reduction)", suite) else "argent"
        if type_lot != "argent" or not trouves:
            return type_lot, TYPES_LOTS[type_lot][1]
    if not trouves:
        return "autre", FACILITE_REVENTE_DEFAUT
    type_lot = min(trouves)[2]
    return type_lot, TYPES_LOTS[type_lot][1]


def facilite_revente(type_lot: str) -> float:
    return TYPES_LOTS.get(type_lot, ((), FACILITE_REVENTE_DEFAUT))[1]


# -------------------------------------------------------------- extraction
_RE_LOT = re.compile(
    r"(?:gagne[zr]?|remportez|remporter|a gagner\s*:?|lots? a gagner\s*:?|a remporter\s*:?|tentez de gagner|"
    r"pour gagner|vous offre|vous offrent|on vous offre|fait gagner|font gagner)\s+(.{3,140}?)(?:\s*[!?\n]|\.\s|\s+-\s|$)")
_RE_NB_LOTS = re.compile(r"(?<![\d,.])(\d{1,4})\s+(?:lots?|gagnants?|exemplaires|bons|places|duos|coffrets|cartes|packs)\b")


def _phrases(texte: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?;])\s+|\n+", texte) if p.strip()]


def _contient(t: str, mots) -> bool:
    return any(m in t for m in mots)


@dataclass
class Analyse:
    titre_lot: str | None = None
    valeur: float | None = None
    valeur_verifiable: bool = False
    nb_lots: int | None = None
    lot_type: str = "autre"
    date_limite: date | None = None
    gratuit: str = "inconnu"
    eligible_belgique: str = "inconnu"
    pays: list = field(default_factory=list)
    automatisation: str = "inconnue"
    captcha: bool = False
    question_creative: bool = False
    question_subsidiaire: bool = False
    question_culture: bool = False
    reseau_social: bool = False
    compte_requis: bool = False
    consentement_requis: bool = False
    achat_obligatoire: bool = False
    age_minimum: int | None = None
    nb_participations: int = 1
    periode: str = "total"
    mode_participation: str = "inconnu"
    duree_estimee_min: int = 3
    termine: bool = False
    extraits: list = field(default_factory=list)
    justifications: dict = field(default_factory=dict)
    alertes: list = field(default_factory=list)


PAYS = {
    "belgique": "Belgique", "belge": "Belgique", "benelux": "Benelux", "france": "France",
    "luxembourg": "Luxembourg", "suisse": "Suisse", "canada": "Canada", "quebec": "Québec",
    "pays-bas": "Pays-Bas", "union europeenne": "Union européenne", "monde entier": "Monde entier",
}

# Termes désignant sans ambiguïté une participation par robot
RE_AUTOMATISATION_FORT = re.compile(
    r"\b(robots?|scripts?|bots?|automates?|"
    r"(procedes?|moyens?|systemes?|outils?|logiciels?|programmes?|dispositifs?|methodes?|techniques?)\s+(\w+\s+)?automati\w*|"
    r"(participations?|inscriptions?|envois?|soumissions?|reponses?)\s+(\w+\s+)?automati\w*|"
    r"de (maniere|facon) automati\w*|(particip|inscri|jou)\w*\s+automatiquement)\b")
# Termes ambigus (« logiciel » apparaît aussi dans les clauses sur les virus) :
# retenus seulement dans une phrase qui parle de participation.
RE_AUTOMATISATION_FAIBLE = re.compile(r"\b(logiciels?|programmes? informatiques?|informatiques?)\b")
MOTS_INTERDIT = ("interdit", "prohib", "exclu", "pas autoris", "non autoris", "nulle", "annul", "disqualif",
                 "ne sera pas pris", "ne seront pas pris", "refus", "fraud", "proscrit", "pas admis",
                 "non admis", "ne sont pas accept", "n'est pas accept", "pas permis", "sanction", "elimin",
                 "invalid", "non valable", "pas valable")
MOTS_AUTORISE = ("est autorise", "sont autorise", "est permis", "sont permis", "est accepte", "sont accepte",
                 "est admis", "sont admis", "autorisons", "acceptons", "est tolere", "sont tolere")

MOTS_TERMINE = ("concours est termine", "concours termine", "jeu est termine", "jeu termine", "concours est clos",
                "jeu est clos", "concours clos", "jeu clos", "concours est cloture", "concours cloture",
                "jeu cloture", "participations sont closes", "participations sont cloturees",
                "plus possible de participer", "concours expire", "ce concours est fini", "le jeu est fini",
                "jeu-concours est termine", "action est terminee", "offre expiree", "concours est desormais clos")


_RE_RESEAU_SOCIAL = re.compile(
    r"\b(likez|liker|like (ce|cette|la|le) \w+|aimez (notre|la) page|partagez (cette|ce|notre|la) (publication|post|photo|video)|"
    r"commentez|commenter|taguez|tagguez|tag \d+ ami|identifiez? (un|une|deux|\d|vos) (ami|amie|amis|personne)|"
    r"identifiant un ami|abonnez-vous a (notre|nos) (compte|page)|suivez[- ](notre|nos) (compte|page)|"
    r"(suivre|suivez|suis|abonnez-vous a) @\w+|en commentaire)\b")


def analyser_texte(texte: str, titre: str = "", captcha_html: bool = False, nb_formulaires: int = 0,
                   ref: date | None = None) -> Analyse:
    a = Analyse()
    brut = f"{titre}\n{texte or ''}"
    t = sans_accents(brut).lower()
    t_esp = " " + re.sub(r"\s+", " ", t) + " "
    phrases = _phrases(t)

    # --- lot, valeur, nombre de lots
    for source in (sans_accents(titre).lower(), t):
        m = _RE_LOT.search(source)
        if m:
            lot = m.group(1).strip(" :-–")
            # récupérer la casse d'origine si possible
            idx = sans_accents(brut).lower().find(lot)
            a.titre_lot = (brut[idx:idx + len(lot)] if idx >= 0 else lot)[:200]
            break
    v = fiabilite.evaluer_valeur(titre, texte or "", a.titre_lot)
    if v:
        a.valeur, a.valeur_verifiable = v["valeur"], True
        a.justifications["valeur"] = v
    m = _RE_NB_LOTS.search(t)
    if m:
        a.nb_lots = int(m.group(1))
    for source in (titre, a.titre_lot, t[:400]):
        a.lot_type, _ = classer_lot(source or "")
        if a.lot_type != "autre":
            break

    a.date_limite = extraire_date_limite(brut, ref)

    # --- gratuité
    # (le réseau social est détecté plus bas, mais sert d'indice ici)
    a.reseau_social = bool(_RE_RESEAU_SOCIAL.search(t))
    g = fiabilite.evaluer_gratuite(brut, a.reseau_social)
    a.gratuit = g["valeur"]
    a.achat_obligatoire = a.gratuit == "non"
    a.justifications["gratuit"] = g
    if a.gratuit == "non":
        a.extraits.append("Achat, frais ou abonnement : « " + g["extrait"] + " »")
    elif " / " in g["extrait"]:
        a.extraits.append("Gratuité ambiguë : mention gratuite ET mention d'achat/frais.")

    # --- éligibilité belge
    for cle, nom in PAYS.items():
        if cle in t_esp and nom not in a.pays:
            a.pays.append(nom)
    b = fiabilite.evaluer_belgique(brut)
    a.eligible_belgique = b["valeur"]
    a.justifications["eligible_belgique"] = b
    if b["valeur"] == "non":
        a.extraits.append("Belgique exclue ou autre pays : « " + b["extrait"] + " »")
    a.alertes = fiabilite.reperer_alertes(brut)

    # --- automatisation (au niveau de la phrase)
    autorise = interdit = mention = False
    for p in phrases:
        pe = " " + p + " "
        fort = RE_AUTOMATISATION_FORT.search(pe)
        faible = RE_AUTOMATISATION_FAIBLE.search(pe)
        if not fort and not (faible and re.search(r"particip|inscri|formulaire", pe)):
            continue
        mention = True
        if _contient(pe, MOTS_INTERDIT) or re.search(r"\bne\b[^.]{0,30}\bpas\b", pe):
            interdit = True
            a.extraits.append("Automatisation : « " + p[:220] + " »")
        elif _contient(pe, MOTS_AUTORISE):
            autorise = True
            a.extraits.append("Automatisation : « " + p[:220] + " »")
    if interdit and autorise:
        a.automatisation = "ambigue"
    elif interdit:
        a.automatisation = "interdite"
    elif autorise:
        a.automatisation = "autorisee"
    elif mention:
        a.automatisation = "ambigue"

    # --- obstacles humains
    a.captcha = captcha_html or _contient(t_esp, ("captcha", "je ne suis pas un robot", "verification humaine"))
    a.question_creative = _contient(t_esp, ("reponse creative", "racontez", "decrivez", "expliquez-nous", "expliquez nous",
                                            "en quelques mots", "slogan", "la plus originale", "les plus originales",
                                            "envoyez votre photo", "postez une photo", "partagez votre photo",
                                            "dessin", "jury", "meilleure reponse", "meilleures reponses",
                                            "concours photo", "creez", "imaginez")) or bool(re.search(r"en \d+ mots", t))
    a.question_subsidiaire = _contient(t_esp, ("question subsidiaire", "departager", "departage",
                                               "combien de participants", "combien de bonnes reponses",
                                               "estimez le nombre"))
    a.question_culture = _contient(t_esp, ("repondez a la question", "repondre a la question", "trouvez la bonne reponse",
                                           "bonne reponse", "quiz", "devinette", "question :", "questionnaire",
                                           "repondre correctement"))
    a.compte_requis = bool(re.search(
        r"(connectez-vous|identifiez-vous|creez (un|votre) compte|inscrivez-vous sur le site)[^.]{0,40}pour (participer|jouer)|"
        r"compte (client )?obligatoire|vous devez (etre|vous) (connecte|inscrit|identifie)|reserve aux (membres|clients inscrits)|"
        r"necessite (un|la creation d'un) compte", t))
    a.consentement_requis = _contient(t_esp, ("j'accepte", "consentement", "j'autorise", "rgpd", "opt-in", "optin",
                                              "en cochant", "cocher la case", "j'ai lu et accepte",
                                              "politique de confidentialite", "donnees personnelles"))
    m = re.search(r"(\d{2})\s*ans (?:minimum|et plus|revolus|accomplis)", t)
    if m:
        a.age_minimum = int(m.group(1))
    elif _contient(t_esp, (" majeure ", " majeur ", " majeures ", " majeurs ", "personne majeure", "plus de 18 ans")):
        a.age_minimum = 18

    # --- fréquence autorisée
    m = re.search(r"(\d+|une|un)\s+(?:seule\s+)?participations?\s+par\s+(jour|personne|foyer|semaine|adresse|e-mail|email)", t)
    if m:
        n = 1 if m.group(1) in ("une", "un") else int(m.group(1))
        a.nb_participations = max(1, min(n, 50))
        a.periode = {"jour": "jour", "semaine": "semaine"}.get(m.group(2), "total")
    elif _contient(t_esp, ("participer chaque jour", "participez chaque jour", "participer tous les jours", "participez tous les jours",
                          "rejouez chaque jour", "rejouer chaque jour")):
        a.periode = "jour"

    # --- mode de participation
    if a.reseau_social:
        a.mode_participation = "reseau_social"
    elif nb_formulaires:
        a.mode_participation = "formulaire"
    elif re.search(r"(par|via) (sms|texto)|envoyez (le mot|un sms)", t):
        a.mode_participation = "sms"
    elif re.search(r"envoyez[^.]{0,40}(e-?mail|courriel)|par (e-?mail|courriel) a", t):
        a.mode_participation = "email"
    elif re.search(r"par courrier|carte postale|par la poste|cachet de la poste", t):
        a.mode_participation = "courrier"
    elif nb_formulaires or _contient(t_esp, ("formulaire", "remplissez", "completez")):
        a.mode_participation = "formulaire"

    duree = 3
    if a.question_creative:
        duree += 7
    if a.question_culture or a.question_subsidiaire:
        duree += 2
    if a.reseau_social:
        duree += 2
    if a.compte_requis:
        duree += 4
    if a.captcha:
        duree += 1
    if a.mode_participation == "courrier":
        duree += 15
    a.duree_estimee_min = duree

    a.termine = _contient(t_esp, MOTS_TERMINE)
    return a


def analyser_concours(texte_page: str, titre: str = "", texte_reglement: str = "", captcha_html: bool = False,
                      nb_formulaires: int = 0, ref: date | None = None) -> Analyse:
    """Combine l'analyse de la page et celle du règlement.

    Les obstacles pratiques (question, réseau social, compte, mode d'envoi...) sont lus sur
    la page de participation uniquement : un règlement mentionne souvent « par courrier »
    ou « connectez-vous » pour d'autres raisons (réclamations, données personnelles).
    Pour la gratuité et les pays, le règlement fait foi dès qu'il se prononce ; la page complète.
    """
    a = analyser_texte(texte_page, titre, captcha_html, nb_formulaires, ref)
    fiche = fiabilite.lire_fiche(texte_page, ref)
    if fiche.get("belgique") and a.eligible_belgique == "inconnu":
        a.eligible_belgique = "oui"
        a.justifications["eligible_belgique"] = fiabilite.justification("oui", "sure", "Ouvert à : " + fiche["belgique"], "fiche")
    if fiche.get("date_limite"):
        a.date_limite = fiche["date_limite"]
    if fiche.get("valeur") and a.justifications.get("valeur", {}).get("origine") != "titre":
        a.valeur, a.valeur_verifiable = fiche["valeur"], True
        a.justifications["valeur"] = fiabilite.justification(a.valeur, "sure", "Valeur du prix", "fiche")
    origine_date = "fiche" if fiche.get("date_limite") else "page"
    if texte_reglement:
        r = analyser_texte(texte_reglement, "", False, 0, ref)
        for cle in ("gratuit", "eligible_belgique"):
            if getattr(r, cle) != "inconnu":
                setattr(a, cle, getattr(r, cle))
                a.justifications[cle] = dict(r.justifications[cle], origine="reglement")
        a.achat_obligatoire = a.gratuit == "non"
        tout = analyser_texte(texte_page + "\n" + texte_reglement, titre, captcha_html, nb_formulaires, ref)
        a.automatisation = tout.automatisation
        a.pays, a.extraits, a.alertes = tout.pays, tout.extraits, tout.alertes
        a.age_minimum = r.age_minimum or a.age_minimum
        if r.nb_participations != 1 or r.periode != "total":
            a.nb_participations, a.periode = r.nb_participations, r.periode
        if a.date_limite is None and r.date_limite:
            a.date_limite, origine_date = r.date_limite, "reglement"
        if a.valeur is None and r.valeur is not None:
            a.valeur, a.valeur_verifiable = r.valeur, r.valeur_verifiable
            a.justifications["valeur"] = dict(r.justifications["valeur"], origine="reglement")
        a.nb_lots = a.nb_lots or r.nb_lots
        a.question_subsidiaire = a.question_subsidiaire or "question subsidiaire" in sans_accents(texte_reglement).lower()
    if a.date_limite:
        a.justifications["date_limite"] = fiabilite.justification(a.date_limite.isoformat(), "sure", "", origine_date)
    return a


def empreinte_texte(texte: str) -> str:
    normal = re.sub(r"\s+", " ", sans_accents(texte or "").lower()).strip()
    # retirer chiffres changeants courants (compteurs, horodatages)
    normal = re.sub(r"\b\d{1,2}:\d{2}(:\d{2})?\b", "", normal)
    return hashlib.sha256(normal.encode("utf-8")).hexdigest()


# --------------------------------------------------------- catégorisation

LIBELLES_MOTIFS = {
    "reglement_non_verifie": "Règlement à lire et à vérifier par vous",
    "eligibilite_inconnue": "Éligibilité des résidents belges non confirmée",
    "gratuite_inconnue": "Gratuité non confirmée",
    "automatisation_interdite": "Le règlement interdit la participation automatisée",
    "automatisation_ambigue": "Règlement ambigu sur l'automatisation",
    "automatisation_non_autorisee": "Automatisation non autorisée explicitement : participation manuelle",
    "methode_non_definie": "Méthode de participation automatisée non définie",
    "captcha": "Captcha / vérification humaine",
    "question_creative": "Réponse créative demandée",
    "question_culture": "Question de culture générale",
    "question_subsidiaire": "Question subsidiaire",
    "consentement": "Consentement explicite requis",
    "robots_interdit": "Le site interdit les robots (robots.txt)",
    "reseau_social": "Participation via un réseau social",
    "compte_requis": "Connexion à un compte requise",
    "reglement_modifie": "Le règlement a changé depuis votre vérification",
    "formulaire_non_reconnu": "Formulaire nécessitant une vérification humaine",
    "page_inaccessible": "Page inaccessible lors de la dernière vérification",
    "participation_a_verifier": "Participation automatique à vérifier",
    "mode_hors_ligne": "Participation par e-mail, SMS ou courrier",
}

ETAPES_MOTIFS = {
    "reglement_non_verifie": ["Lire le règlement complet{reglement}.",
                              "Vérifier : gratuit, ouvert aux résidents belges, nombre de participations, date limite.",
                              "Reporter ces informations dans la fiche (bouton « Modifier la fiche »)."],
    "eligibilite_inconnue": ["Confirmer dans le règlement que les résidents belges peuvent participer."],
    "gratuite_inconnue": ["Confirmer qu'aucun achat, SMS ou appel surtaxé n'est exigé."],
    "automatisation_interdite": ["Participer vous-même : le règlement interdit les participations automatisées."],
    "automatisation_ambigue": ["Lire le passage du règlement sur l'automatisation ; en cas de doute, participer vous-même."],
    "automatisation_non_autorisee": ["Participer vous-même via le formulaire de l'organisateur."],
    "methode_non_definie": ["Choisir la méthode de participation dans la fiche ou participer vous-même."],
    "captcha": ["Résoudre vous-même la vérification « je ne suis pas un robot »."],
    "question_creative": ["Rédiger la réponse créative demandée."],
    "question_culture": ["Répondre à la question posée."],
    "question_subsidiaire": ["Estimer la réponse à la question subsidiaire."],
    "consentement": ["Lire les cases de consentement et ne cocher que celles que vous acceptez."],
    "robots_interdit": ["Le site refuse les robots : effectuer toute la participation à la main."],
    "reseau_social": ["Participer depuis votre propre compte du réseau social indiqué (like, partage, commentaire)."],
    "compte_requis": ["Vous connecter à votre compte personnel sur le site de l'organisateur (un seul compte, à votre nom)."],
    "reglement_modifie": ["Relire le règlement : il a été modifié depuis votre dernière vérification."],
    "formulaire_non_reconnu": ["Remplir le formulaire vous-même avec vos vraies coordonnées."],
    "page_inaccessible": ["Vérifier si la page fonctionne dans votre navigateur ; sinon marquer comme traité."],
    "participation_a_verifier": ["Vérifier dans votre boîte mail ou sur le site si la participation a bien été prise en compte."],
    "mode_hors_ligne": ["Envoyer la participation par le canal indiqué (e-mail, SMS gratuit ou courrier)."],
}

MOTIFS_BLOQUANTS = ("automatisation_interdite", "automatisation_ambigue", "captcha", "question_creative",
                    "question_culture", "question_subsidiaire", "consentement", "robots_interdit",
                    "reseau_social", "compte_requis", "mode_hors_ligne", "reglement_modifie",
                    "formulaire_non_reconnu", "page_inaccessible", "participation_a_verifier")


def determiner_categorie(concours: dict, conditions: dict | None) -> tuple[str, str, list[str]]:
    """Retourne (categorie, statut, codes_motifs).

    categorie : 'automatisable' | 'manuel' | 'a_verifier'
    statut    : statut du concours éventuellement corrigé ('non_eligible' si payant ou hors Belgique)
    """
    cond = conditions or {}
    statut = concours.get("statut") or "actif"
    codes: list[str] = []

    if concours.get("gratuit") == "non" or cond.get("achat_obligatoire"):
        return "manuel", ("non_eligible" if statut == "actif" else statut), ["gratuite_inconnue"]
    if concours.get("eligible_belgique") == "non":
        return "manuel", ("non_eligible" if statut == "actif" else statut), ["eligibilite_inconnue"]
    if statut == "non_eligible":
        statut = "actif"  # les informations ont été corrigées

    auto = cond.get("automatisation") or "inconnue"
    if auto == "interdite":
        codes.append("automatisation_interdite")
    elif auto == "ambigue":
        codes.append("automatisation_ambigue")
    if cond.get("robots_interdit"):
        codes.append("robots_interdit")
    if cond.get("captcha"):
        codes.append("captcha")
    if cond.get("question_creative"):
        codes.append("question_creative")
    if cond.get("question_culture"):
        codes.append("question_culture")
    if cond.get("question_subsidiaire"):
        codes.append("question_subsidiaire")
    if cond.get("reseau_social") or concours.get("mode_participation") == "reseau_social":
        codes.append("reseau_social")
    if cond.get("compte_requis"):
        codes.append("compte_requis")
    if concours.get("mode_participation") in ("email", "sms", "courrier"):
        codes.append("mode_hors_ligne")
    if cond.get("consentement_requis") and not cond.get("consentement_donne"):
        codes.append("consentement")
    # motifs ajoutés par le moteur de participation ou une actualisation
    supplementaires = cond.get("motifs_supplementaires") or []
    if isinstance(supplementaires, str):
        try:
            supplementaires = json.loads(supplementaires)
        except ValueError:
            supplementaires = []
    for code in supplementaires:
        if code not in codes:
            codes.append(code)

    verifie = bool(cond.get("verifie_par_utilisateur"))
    if not verifie:
        codes.insert(0, "reglement_non_verifie")
    if concours.get("eligible_belgique") != "oui":
        codes.append("eligibilite_inconnue")
    if concours.get("gratuit") != "oui":
        codes.append("gratuite_inconnue")

    if any(c in MOTIFS_BLOQUANTS for c in codes):
        return "manuel", statut, codes
    if codes:
        return "a_verifier", statut, codes
    if auto == "autorisee":
        if cond.get("methode_autorisee") == "formulaire_http":
            return "automatisable", statut, []
        return "manuel", statut, ["methode_non_definie"]
    return "manuel", statut, ["automatisation_non_autorisee"]


def construire_etapes(codes: list[str], url_reglement: str | None = None) -> list[str]:
    etapes = ["Ouvrir le concours (bouton « Ouvrir le concours »)."]
    for code in codes:
        for e in ETAPES_MOTIFS.get(code, []):
            e = e.format(reglement=f" ({url_reglement})" if url_reglement else "")
            if e not in etapes:
                etapes.append(e)
    if not any(c in codes for c in ("formulaire_non_reconnu", "reseau_social", "mode_hors_ligne")):
        etapes.append("Remplir le formulaire avec vos vraies coordonnées (une seule identité : la vôtre).")
    etapes.append("Valider puis conserver l'e-mail ou la page de confirmation.")
    etapes.append("Cliquer sur « J'ai participé » pour enregistrer la participation (avec la référence si disponible).")
    return etapes


def libelle_motifs(codes: list[str]) -> str:
    return " ; ".join(LIBELLES_MOTIFS.get(c, c) for c in codes)


def priorite_tache(score: float, date_limite, ref: date | None = None) -> int:
    j = jours_restants(date_limite, ref)
    if (j is not None and 0 <= j <= 3) or score >= 70:
        return 1
    if score < 40 and (j is None or j > 14):
        return 3
    return 2
