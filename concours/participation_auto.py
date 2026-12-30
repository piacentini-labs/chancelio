"""Participation automatisée — uniquement pour les concours dont VOUS avez vérifié
que le règlement autorise explicitement l'automatisation.

Garde-fous (tous obligatoires) :
- catégorie « automatisable », règlement vérifié, automatisation « autorisée »,
  gratuit, ouvert aux résidents belges, consentement donné si requis ;
- arrêt d'urgence, limites de participations (concours + quotidienne) ;
- robots.txt respecté ; aucun captcha, aucun champ inconnu requis, aucune connexion ;
- jamais de case marketing cochée, consentements cochés seulement si donnés ;
- la participation est enregistrée AVANT l'envoi (statut « à vérifier ») pour
  qu'un plantage ne provoque jamais de double soumission ;
- « confirmée » seulement si la réponse contient un message de confirmation.
Tout écart renvoie le concours vers l'onglet « À faire manuellement ».
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from . import journal
from .depot import (ArretUrgenceActif, ConcoursIndisponible, Depot, DoublonSoumission, ErreurMetier,
                    LimiteParticipationAtteinte, LimiteQuotidienneAtteinte)
from .extraction import Formulaire, analyser_html
from .outils import est_expire, maintenant_iso, sans_accents
from .reseau import (ArretDemande, ClientHTTP, ErreurConnexion, ErreurReseau, ErreurServeur, RobotsInterdit)
from .secrets_locaux import CoffreSecrets

log = journal.logger("participation")

CHAMPS_PROFIL = {
    "civilite": "Civilité", "prenom": "Prénom", "nom": "Nom", "email": "Adresse e-mail", "telephone": "Téléphone",
    "adresse": "Adresse (rue et numéro)", "code_postal": "Code postal", "ville": "Localité", "pays": "Pays",
    "date_naissance": "Date de naissance (JJ/MM/AAAA)",
}

CORRESPONDANCES = [  # l'ordre compte (prénom avant nom)
    ("email", ("email", "e-mail", "e_mail", "courriel", "mail")),
    ("prenom", ("prenom", "firstname", "first_name", "first-name", "fname", "givenname", "given_name")),
    ("nom", ("lastname", "last_name", "last-name", "lname", "surname", "familyname", "family_name", "nom")),
    ("telephone", ("telephone", "phone", "gsm", "mobile", "portable", "tel")),
    ("code_postal", ("codepostal", "code_postal", "postal", "postcode", "zipcode", "zip", "cp")),
    ("ville", ("ville", "city", "localite", "commune", "town", "locality")),
    ("adresse", ("adresse", "address", "street", "rue")),
    ("pays", ("pays", "country")),
    ("date_naissance", ("naissance", "birth", "dob", "birthday", "datenaiss")),
    ("civilite", ("civilite", "salutation", "gender", "genre", "title")),
]
MOTS_CONSENTEMENT = ("reglement", "conditions", "cgu", "terms", "accepte", "consent", "rgpd", "gdpr", "privacy",
                     "confidentialite", "accord", "agree")
MOTS_MARKETING = ("newsletter", "offre", "partenaire", "marketing", "optin", "opt-in", "opt_in", "promo",
                  "commercial", "publicite", "informations commerciales", "sms", "actualites")
MESSAGES_SUCCES = ("merci pour votre participation", "merci de votre participation", "votre participation a bien ete",
                   "votre participation est enregistree", "participation enregistree", "participation validee",
                   "votre participation a ete enregistree", "votre participation a ete prise en compte",
                   "merci d'avoir participe", "bonne chance", "inscription confirmee", "vous etes bien inscrit")
MESSAGES_ERREUR = ("erreur", "invalide", "champ obligatoire", "champs obligatoires", "veuillez remplir",
                   "deja participe", "deja inscrit", "n'est pas valide", "incorrect", "captcha")


@dataclass
class Plan:
    concours_id: int
    url_formulaire: str
    action: str
    methode: str
    donnees: list = field(default_factory=list)      # [(nom, valeur)]
    apercu: list = field(default_factory=list)       # [(nom, description lisible, masquée)]
    problemes: list = field(default_factory=list)    # [(code_motif, message)]
    empreinte: str = ""


@dataclass
class Resultat:
    statut: str          # confirmee | a_verifier | echec | deplace_manuel | simulation | refuse
    message: str
    participation_id: int | None = None
    plan: Plan | None = None


def _norm(*morceaux) -> str:
    return re.sub(r"[^a-z0-9_@-]+", " ", sans_accents(" ".join(m or "" for m in morceaux)).lower()).strip()


def _cle_profil(champ) -> str | None:
    texte = _norm(champ.nom, champ.identifiant, champ.libelle, champ.placeholder)
    mots = set(re.split(r"[\s_-]+", texte))
    if champ.type == "email":
        return "email"
    if champ.type == "tel":
        return "telephone"
    for cle, motifs in CORRESPONDANCES:
        for m in motifs:
            if len(m) <= 3:
                if m in mots:
                    return cle
            elif m in texte.replace(" ", "") or m in texte:
                if cle == "nom" and "prenom" in texte:
                    continue
                return cle
    if "name" in mots and not mots & {"first", "last", "user", "company"}:
        return "nom_complet"
    return None


class Profil:
    """Profil du participant, chiffré par DPAPI dans la base (jamais en clair)."""

    CLE = "profil_participant"

    def __init__(self, depot: Depot):
        self.coffre = CoffreSecrets(depot.base)

    def lire(self) -> dict:
        p = self.coffre.lire(self.CLE, {}) or {}
        journal.enregistrer_valeurs_sensibles(v for k, v in p.items() if k != "pays")
        return p

    def enregistrer(self, profil: dict):
        propre = {k: (str(v).strip() if v else "") for k, v in profil.items() if k in CHAMPS_PROFIL}
        if propre.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", propre["email"]):
            raise ErreurMetier("Adresse e-mail invalide.")
        self.coffre.definir(self.CLE, propre)
        journal.enregistrer_valeurs_sensibles(v for k, v in propre.items() if k != "pays")

    def effacer(self):
        self.coffre.supprimer(self.CLE)


class MoteurParticipation:
    def __init__(self, depot: Depot, client: ClientHTTP | None = None, profil: dict | None = None):
        self.depot = depot
        self.client = client or ClientHTTP(depot)
        self._profil = profil

    @property
    def profil(self) -> dict:
        if self._profil is None:
            self._profil = Profil(self.depot).lire()
        return self._profil

    # ------------------------------------------------------------ contrôles
    def controles_prealables(self, cid: int) -> list[tuple[str, str]]:
        c = self.depot.concours(cid)
        if c is None or c.get("supprime_le"):
            raise ConcoursIndisponible("Concours introuvable.")
        cond = self.depot.conditions(cid)
        pb = []
        if c["categorie"] != "automatisable":
            pb.append(("reglement_non_verifie", "Le concours n'est pas classé « automatisation autorisée »."))
        if not cond.get("verifie_par_utilisateur"):
            pb.append(("reglement_non_verifie", "Règlement non vérifié par vous."))
        if cond.get("automatisation") != "autorisee":
            pb.append(("automatisation_non_autorisee", "Le règlement n'autorise pas explicitement l'automatisation."))
        if cond.get("methode_autorisee") != "formulaire_http":
            pb.append(("methode_non_definie", "Méthode « formulaire web » non autorisée pour ce concours."))
        if c["gratuit"] != "oui" or cond.get("achat_obligatoire"):
            pb.append(("gratuite_inconnue", "Gratuité non confirmée."))
        if c["eligible_belgique"] != "oui":
            pb.append(("eligibilite_inconnue", "Éligibilité belge non confirmée."))
        if cond.get("consentement_requis") and not cond.get("consentement_donne"):
            pb.append(("consentement", "Consentement requis non donné."))
        if est_expire(c["date_limite"]) or c["statut"] != "actif":
            raise ConcoursIndisponible(f"Concours non actif ou expiré (statut : {c['statut']}).")
        return pb

    # -------------------------------------------------------------- plan
    def preparer(self, cid: int) -> Plan:
        c = self.depot.concours(cid)
        cond = self.depot.conditions(cid)
        url = c["url_participation"] or c["url"]
        rep = self.client.get(url, accepter=("html",))
        infos = analyser_html(rep.texte, rep.url_finale)
        plan = Plan(concours_id=cid, url_formulaire=rep.url_finale, action="", methode="post")
        if infos.captcha:
            plan.problemes.append(("captcha", "Un captcha est présent : participation manuelle obligatoire."))
            return plan
        form = self._choisir_formulaire(infos.formulaires)
        if form is None:
            plan.problemes.append(("formulaire_non_reconnu", "Aucun formulaire de participation reconnu sur la page."))
            return plan
        plan.action, plan.methode = form.action, form.methode
        consentement = bool(cond.get("consentement_donne"))
        profil = self.profil
        submit_pris = False
        radios_vus = set()
        for ch in form.champs:
            t = ch.type
            if t in ("button", "reset", "image", "file"):
                if t == "file" and ch.requis:
                    plan.problemes.append(("question_creative", f"Fichier à joindre (« {ch.libelle or ch.nom} »)."))
                continue
            if not ch.nom:
                continue
            if t == "submit":
                if not submit_pris:
                    plan.donnees.append((ch.nom, ch.valeur))
                    submit_pris = True
                continue
            if t == "hidden":
                plan.donnees.append((ch.nom, ch.valeur))
                plan.apercu.append((ch.nom, "(champ caché du formulaire)", False))
                continue
            if t == "password":
                plan.problemes.append(("compte_requis", "Le formulaire demande un mot de passe (connexion)."))
                continue
            texte = _norm(ch.nom, ch.identifiant, ch.libelle, ch.placeholder)
            if t == "checkbox":
                if any(m in texte for m in MOTS_MARKETING) and not any(m in texte for m in ("reglement", "conditions", "cgu")):
                    plan.apercu.append((ch.nom, "non cochée (offres commerciales)", False))
                    continue
                if any(m in texte for m in MOTS_CONSENTEMENT):
                    if consentement:
                        plan.donnees.append((ch.nom, ch.valeur or "on"))
                        plan.apercu.append((ch.nom, "cochée (consentement que vous avez donné)", False))
                    else:
                        plan.problemes.append(("consentement", f"Case de consentement « {ch.libelle or ch.nom} » non autorisée."))
                    continue
                if ch.requis:
                    plan.problemes.append(("formulaire_non_reconnu", f"Case obligatoire non reconnue : « {ch.libelle or ch.nom} »."))
                continue
            if t == "radio" or t == "select":
                cle = _cle_profil(ch)
                if cle == "civilite" and profil.get("civilite") and t == "select":
                    choix = _choisir_option(ch.options, profil["civilite"])
                    if choix is not None:
                        plan.donnees.append((ch.nom, choix))
                        plan.apercu.append((ch.nom, "civilité du profil", True))
                        continue
                if (ch.requis or t == "select") and ch.nom not in radios_vus:
                    radios_vus.add(ch.nom)
                    if t == "select" and not ch.requis and ch.options:
                        plan.donnees.append((ch.nom, ch.options[0]))
                        continue
                    plan.problemes.append(("question_culture", f"Question à choix « {ch.libelle or ch.nom} » : réponse humaine requise."))
                continue
            if t == "textarea":
                if ch.requis:
                    plan.problemes.append(("question_creative", f"Réponse libre demandée (« {ch.libelle or ch.nom} »)."))
                continue
            cle = _cle_profil(ch)
            if cle == "nom_complet" and profil.get("prenom") and profil.get("nom"):
                plan.donnees.append((ch.nom, f"{profil['prenom']} {profil['nom']}"))
                plan.apercu.append((ch.nom, "prénom et nom du profil", True))
                continue
            if cle and cle in CHAMPS_PROFIL:
                valeur = profil.get(cle)
                if valeur:
                    plan.donnees.append((ch.nom, valeur))
                    plan.apercu.append((ch.nom, CHAMPS_PROFIL[cle] + " du profil", True))
                elif ch.requis:
                    plan.problemes.append(("formulaire_non_reconnu", f"Profil incomplet : « {CHAMPS_PROFIL[cle]} » manquant."))
                continue
            if ch.requis:
                plan.problemes.append(("formulaire_non_reconnu", f"Champ obligatoire non reconnu : « {ch.libelle or ch.nom} »."))
            # champs facultatifs inconnus laissés vides
        if not any(n for n, _ in plan.donnees if _cle_present(n, plan)):
            plan.problemes.append(("formulaire_non_reconnu", "Aucune donnée du profil n'a pu être placée dans le formulaire."))
        plan.empreinte = hashlib.sha256(json.dumps([cid, plan.action, sorted(n for n, _ in plan.donnees)]).encode()).hexdigest()
        return plan

    @staticmethod
    def _choisir_formulaire(formulaires: list[Formulaire]) -> Formulaire | None:
        meilleurs = []
        for f in formulaires:
            noms = [_norm(c.nom, c.identifiant, c.libelle) for c in f.champs if c.type not in ("hidden", "submit")]
            if len(noms) <= 1 and any(n in ("s", "q", "search", "recherche") for n in noms):
                continue  # formulaire de recherche
            score = sum(1 for c in f.champs if _cle_profil(c) in CHAMPS_PROFIL)
            if any(c.type == "email" or _cle_profil(c) == "email" for c in f.champs):
                score += 3
            if any(c.type == "password" for c in f.champs):
                score += 1  # retenu pour signaler la connexion requise
            if score:
                meilleurs.append((score, f))
        if not meilleurs:
            return None
        meilleurs.sort(key=lambda x: -x[0])
        return meilleurs[0][1]

    # --------------------------------------------------------- participer
    def participer(self, cid: int, simulation: bool = False) -> Resultat:
        try:
            self.depot.arret.verifier()
        except ArretUrgenceActif as e:
            return Resultat("refuse", str(e))
        try:
            problemes = self.controles_prealables(cid)
        except ConcoursIndisponible as e:
            return Resultat("refuse", str(e))
        if problemes:
            return self._vers_manuel(cid, problemes)
        try:
            self.depot.verifier_participation_possible(cid, "automatique")
        except (LimiteParticipationAtteinte, LimiteQuotidienneAtteinte, DoublonSoumission, ArretUrgenceActif,
                ConcoursIndisponible) as e:
            return Resultat("refuse", str(e))
        try:
            plan = self.preparer(cid)
        except RobotsInterdit as e:
            self.depot.enregistrer_conditions(cid, {"robots_interdit": 1})
            self.depot.journaliser("avertissement", "participation", f"Renvoyé en manuel : {e}", cid)
            return Resultat("deplace_manuel", str(e))
        except ArretDemande as e:
            return Resultat("refuse", str(e))
        except ErreurReseau as e:
            self.depot.journaliser("avertissement", "participation", f"Page de participation inaccessible : {e}", cid)
            return Resultat("echec", f"Page de participation inaccessible : {e}")
        if plan.problemes:
            res = self._vers_manuel(cid, plan.problemes)
            res.plan = plan
            return res
        if simulation:
            lignes = [f"• {nom} : {desc}" for nom, desc, _ in plan.apercu]
            return Resultat("simulation", "Simulation (rien n'a été envoyé).\nFormulaire : " + plan.action + "\n" + "\n".join(lignes), plan=plan)

        # Enregistrement AVANT envoi : protège contre la double soumission.
        try:
            pid = self.depot.enregistrer_participation(cid, "automatique", statut="a_verifier", empreinte=plan.empreinte,
                                                       notes="Envoi en cours…")
        except (LimiteParticipationAtteinte, LimiteQuotidienneAtteinte, DoublonSoumission, ArretUrgenceActif) as e:
            return Resultat("refuse", str(e))
        try:
            self.depot.arret.verifier()
            if plan.methode == "get":
                rep = self.client.get_avec_params(plan.action, plan.donnees)
            else:
                rep = self.client.post(plan.action, plan.donnees)
        except (ArretDemande, ArretUrgenceActif) as e:
            self.depot.modifier_participation(pid, statut="annulee", notes=f"Non envoyée : {e}")
            return Resultat("refuse", str(e), pid)
        except (ErreurConnexion, ErreurServeur) as e:
            # On ne sait pas si l'organisateur a reçu la demande : à vérifier, jamais renvoyée automatiquement.
            self.depot.modifier_participation(pid, notes=f"Résultat inconnu ({e}). Vérifiez avant toute nouvelle tentative.")
            self.depot.ajouter_motif(cid, "participation_a_verifier")
            return Resultat("a_verifier", f"Envoi incertain : {e}", pid)
        except ErreurReseau as e:
            self.depot.modifier_participation(pid, statut="echec", notes=f"Refusée par le site : {e}")
            self.depot.journaliser("avertissement", "participation", f"Échec : {e}", cid)
            return Resultat("echec", str(e), pid)

        c = self.depot.concours(cid)
        texte = analyser_html(rep.texte, rep.url_finale).texte
        t = sans_accents(texte).lower()
        motif_perso = (c.get("motif_confirmation") or "").strip()
        trouve = None
        if motif_perso:
            try:
                m = re.search(motif_perso, texte, re.I)
            except re.error:
                m = re.search(re.escape(motif_perso), texte, re.I)
            trouve = m.group(0) if m else None
        if trouve is None:
            trouve = next((s for s in MESSAGES_SUCCES if s in t), None)
        erreur = next((e for e in MESSAGES_ERREUR if e in t), None)
        extrait = ""
        if trouve:
            i = t.find(sans_accents(trouve).lower())
            extrait = texte[max(0, i - 120):i + 200]
        preuve = json.dumps({"http": rep.statut, "url_finale": rep.url_finale, "horodatage": maintenant_iso(),
                             "message_trouve": trouve, "extrait": re.sub(r"\s+", " ", extrait)[:400]}, ensure_ascii=False)
        if 200 <= rep.statut < 300 and trouve and not (erreur and erreur not in sans_accents(trouve).lower()):
            self.depot.modifier_participation(pid, statut="confirmee", confirmation_recue=1, preuve=preuve,
                                              notes="Confirmation détectée dans la réponse du site.")
            self.depot.journaliser("info", "participation", "Participation automatique CONFIRMÉE (message de confirmation reçu).", cid)
            return Resultat("confirmee", f"Participation confirmée : « {trouve} »", pid)
        msg = ("Réponse reçue sans message de confirmation reconnu" if not erreur
               else f"La réponse contient « {erreur} »") + " : à vérifier."
        self.depot.modifier_participation(pid, preuve=preuve, notes=msg)
        self.depot.ajouter_motif(cid, "participation_a_verifier")
        self.depot.journaliser("avertissement", "participation", msg, cid)
        return Resultat("a_verifier", msg, pid)

    def _vers_manuel(self, cid: int, problemes) -> Resultat:
        codes = []
        for code, _ in problemes:
            if code not in codes:
                codes.append(code)
        cond_maj = {}
        if "captcha" in codes:
            cond_maj["captcha"] = 1
        if "compte_requis" in codes:
            cond_maj["compte_requis"] = 1
        if cond_maj:
            self.depot.enregistrer_conditions(cid, cond_maj, recalculer=False)
        for code in codes:
            if code in ("formulaire_non_reconnu", "question_creative", "question_culture"):
                self.depot.ajouter_motif(cid, code)
        self.depot.recalculer(cid)
        c = self.depot.concours(cid)
        if c["categorie"] == "automatisable":
            # garde-fou : un problème ne doit jamais laisser le concours en automatique
            self.depot.ajouter_motif(cid, "formulaire_non_reconnu")
        texte = " ; ".join(m for _, m in problemes)
        self.depot.journaliser("avertissement", "participation", f"Renvoyé vers l'onglet manuel : {texte}", cid)
        return Resultat("deplace_manuel", "Renvoyé vers « À faire manuellement » : " + texte)

    def participer_lot(self, ids: list[int], progression=lambda *a: None) -> list[tuple[int, Resultat]]:
        resultats = []
        delai = self.depot.parametre_int("delai_entre_participations_s", 20)
        for i, cid in enumerate(ids):
            if self.depot.arret.actif:
                resultats.append((cid, Resultat("refuse", "Arrêt d'urgence actif.")))
                break
            progression(f"Participation {i + 1}/{len(ids)}…", i / max(1, len(ids)))
            try:
                r = self.participer(cid)
            except Exception as e:  # ne jamais interrompre le lot sans trace
                log.exception("Participation impossible")
                r = Resultat("echec", f"Erreur inattendue : {e}")
            resultats.append((cid, r))
            if r.statut in ("confirmee", "a_verifier") and i + 1 < len(ids):
                if self.depot.arret.attendre(delai):
                    break
            if isinstance(r, Resultat) and "Limite quotidienne" in r.message:
                break
        progression("Participations terminées.", 1.0)
        return resultats


def _cle_present(nom: str, plan: Plan) -> bool:
    return any(n == nom and masque for n, _, masque in plan.apercu)


def _choisir_option(options: list[str], valeur: str) -> str | None:
    v = _norm(valeur)
    for o in options:
        if o and (_norm(o) == v or _norm(o).startswith(v[:2])):
            return o
    return None
