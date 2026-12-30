"""Recherche et classement des e-mails envoyés par les organisateurs.

Seuls les messages des organisateurs auprès desquels une participation existe sont
demandés à Gmail. Aucun lien n'est ouvert, aucun message n'est modifié ni envoyé.
Seuls l'objet, le domaine de l'expéditeur et une phrase utile sont conservés.

Une confirmation n'est enregistrée automatiquement que si l'expéditeur est le site de
l'organisateur et si Gmail l'a authentifié. Un gain n'est JAMAIS enregistré seul.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr

from . import journal
from .comptes import CompteGoogle, ErreurCompte, Reconnexion
from .depot import Depot, ErreurMetier
from .extraction import analyser_html, est_reseau_social
from .outils import domaine, maintenant_iso, sans_accents, trouver_dates
from .participation_auto import MESSAGES_SUCCES, Profil

log = journal.logger("courriels")

SORTES = {"gain": "Gain possible", "action": "Action demandée", "confirmation": "Confirmation", "perdu": "Non gagnant"}
ALERTES = {
    "domaine_different": "L'expéditeur n'utilise pas le site connu de l'organisateur.",
    "non_authentifie": "Gmail n'a pas confirmé l'authenticité de l'expéditeur.",
    "argent": "Le message parle d'argent, de carte ou de compte bancaire. Un gain réel ne se paie pas.",
    "code": "Le message demande un mot de passe ou un code. Ne le donne jamais.",
    "concours_incertain": "Le concours concerné n'est pas certain.",
}
# Prestataires et messageries : leur domaine ne prouve pas l'identité de l'organisateur
DOMAINES_COMMUNS = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "live.com", "icloud.com", "typeform.com",
                    "jotform.com", "google.com", "forms.gle", "surveymonkey.com", "wixsite.com", "wordpress.com",
                    "easypromosapp.com", "gleam.io", "socialshaker.com", "qualifio.com", "bit.ly", "linktr.ee"}
MAX_MESSAGES = 100
DUREE_SUIVI = 180

_PAS_CERTAIN = re.compile(r"\b(si (vous|tu)|avez vous|as tu|peut etre|tentez|tente|tenter|pour savoir|chance de|chances de|"
                          r"pourriez|pourrais|serez|seront|sera|could|zou)\b|\b(si|if|als)$")
_PERDU = re.compile(r"n avez (malheureusement |helas )?pas (gagne|ete tire|remporte)|n as (malheureusement )?pas gagne|"
                    r"pas (fait )?partie des gagnants|pas parmi les gagnants|(did not|didn t|have not|haven t) w[io]n|"
                    r"\bniet (gewonnen|bij de winnaars)")
_GAIN = re.compile(r"\b(vous avez|tu as|vous venez de|nous avons le plaisir de vous annoncer que vous avez) (gagne\w*|remporte\w*|ete tire\w* au sort)|"
                   r"\b(vous etes|tu es|vous faites partie des?|parmi) (l |le |la |un |une |notre |nos |les |des )?(heureu\w+ )?gagnante?s?\b|"
                   r"\byou( have| ve)? won\b|\byou are (the|a|our) winner|\bje hebt\b.{0,60}\bgewonnen|\bu hebt\b.{0,60}\bgewonnen|"
                   r"\b(je bent|u bent) (de|een) winnaar")
_ACTION = re.compile(r"\b(confirme[rz]?|valide[rz]?|activer?|verifie[rz]?) (votre|ton|ta|vos) (participation|inscription|adresse|e ?mail)|"
                     r"\bconfirm your (entry|email|e mail|participation|registration)|\bbevestig (je|uw) ")
_CONFIRMATION = re.compile("|".join(re.escape(re.sub(r"[^a-z0-9]+", " ", m)) for m in MESSAGES_SUCCES if m != "bonne chance") +
                           r"|nous avons bien (recu|enregistre) (votre|ta) (participation|inscription)|"
                           r"(bedankt|dank je|dank u) voor (je|uw) deelname|thank you for (entering|participating|your entry)")
_ARGENT = re.compile(r"\b(iban|carte (bancaire|de credit)|numero de carte|coordonnees bancaires|compte bancaire|virement|western union|"
                     r"frais de (livraison|port|dossier|douane|traitement)|bank ?rekening|credit ?card|paysafecard|bitcoin)\b")
_CODE = re.compile(r"\b(mot de passe|code (de securite|secret|sms|de verification)|password|wachtwoord|itsme|digipass|code pin)\b")


@dataclass
class Message:
    id: str
    recu: datetime
    nom: str
    adresse: str
    sujet: str
    texte: str
    authentifie: bool

    @property
    def domaine(self) -> str:
        return self.adresse.rsplit("@", 1)[-1].lower() if "@" in self.adresse else ""


@dataclass
class Bilan:
    lus: int = 0
    confirmes: int = 0
    a_traiter: int = 0
    gains: int = 0
    limite: bool = False
    erreurs: list = field(default_factory=list)

    def resume(self) -> str:
        t = f"{self.lus} nouveau(x) message(s) lu(s), {self.confirmes} participation(s) confirmée(s), {self.a_traiter} à regarder"
        if self.gains:
            t += f", dont {self.gains} gain(s) possible(s)"
        return t + (". D'autres messages seront lus au prochain passage." if self.limite else ".")


def _plat(texte: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", sans_accents(texte or "").lower()).strip()


def racine(d: str) -> str:
    """« mail.marque.be » → « marque.be » ; « x.marque.co.uk » → « marque.co.uk »."""
    p = (d or "").lower().strip(".").split(".")
    n = 3 if len(p) >= 3 and len(p[-1]) == 2 and p[-2] in ("co", "com", "org", "net", "gov", "ac") else 2
    return ".".join(p[-n:])


# ------------------------------------------------------------------ lecture
def _entete(valeur: str) -> str:
    try:
        return re.sub(r"\s+", " ", str(make_header(decode_header(valeur or "")))).strip()
    except (UnicodeError, LookupError, ValueError):
        return re.sub(r"\s+", " ", valeur or "").strip()


def _decoder(donnees: str) -> str:
    try:
        return base64.urlsafe_b64decode(donnees + "=" * (-len(donnees) % 4)).decode("utf-8", "replace")
    except (binascii.Error, ValueError):
        return ""


def _corps(partie: dict, genre: str) -> str:
    morceaux, pile = [], [partie]
    while pile:
        p = pile.pop(0)
        if p.get("mimeType") == genre and not p.get("filename"):
            morceaux.append(_decoder((p.get("body") or {}).get("data") or ""))
        pile.extend(p.get("parts") or [])
    return "\n".join(m for m in morceaux if m)


def lire_message(brut: dict) -> Message:
    charge = brut.get("payload") or {}
    entetes: dict[str, str] = {}
    for h in charge.get("headers") or []:
        entetes.setdefault(h.get("name", "").lower(), h.get("value", ""))  # le premier : celui ajouté par Gmail
    nom, adresse = parseaddr(entetes.get("from", ""))
    texte = _corps(charge, "text/plain")
    if len(texte.strip()) < 20:
        source = _corps(charge, "text/html")
        texte = analyser_html(source[:400_000], "https://message.invalid/").texte if source else texte
    auth = entetes.get("authentication-results", "").lower()
    d = racine(adresse.rsplit("@", 1)[-1]) if "@" in adresse else ""
    m = re.search(r"\bdmarc=pass\b[^;]*header\.from=([\w.-]+)", auth)
    return Message(brut["id"], datetime.fromtimestamp(int(brut.get("internalDate", 0)) / 1000), _entete(nom), adresse.lower(),
                   _entete(entetes.get("subject", "")), texte[:40_000],
                   auth.startswith("mx.google.com") and bool(m) and racine(m.group(1)) == d and bool(d))


def classer(sujet: str, texte: str) -> tuple[str | None, str]:
    """Sorte du message et phrase qui le montre. None : message sans rapport utile."""
    phrases = [p for p in (re.sub(r"\s+", " ", x).strip() for x in re.split(r"(?<=[.!?])\s+|\n+", f"{sujet}\n{texte}")) if p]
    trouve: dict[str, str] = {}
    for p in phrases[:600]:
        plat = _plat(p)
        gain = _GAIN.search(plat)
        if _PERDU.search(plat):
            trouve.setdefault("perdu", p)
        elif gain and not _PAS_CERTAIN.search(plat[:gain.start()].strip()) and not p.endswith("?"):
            # seul ce qui précède compte : « vous avez gagné un vélo qui sera livré » reste un gain
            trouve.setdefault("gain", p)
        elif _ACTION.search(plat):
            trouve.setdefault("action", p)
        elif _CONFIRMATION.search(plat):
            trouve.setdefault("confirmation", p)
    for sorte in ("perdu", "gain", "action", "confirmation"):
        if sorte in trouve:
            return sorte, trouve[sorte][:240]
    return None, ""


def delai_reclamation(texte: str, recu: date) -> date | None:
    """Date avant laquelle répondre pour garder un gain, si elle est écrite."""
    for p in re.split(r"(?<=[.!?])\s+|\n+", texte):
        plat = _plat(p)
        if not re.search(r"\b(repond\w*|reclam\w*|contact\w*|confirm\w*|communiqu\w*|envoy\w*|retir\w*|transmett\w*)\b", plat):
            continue
        m = re.search(r"\b(?:dans|sous|endeans)(?: les| un delai de)? (\d{1,2}) (jours?|heures?)\b", plat)
        if m:
            n = int(m[1])
            return recu + (timedelta(days=n) if m[2].startswith("jour") else timedelta(hours=n))
        if re.search(r"\b(avant le|au plus tard|jusqu au)\b", plat):
            dates = [d for _, d in trouver_dates(p, recu) if d >= recu]
            if dates:
                return dates[0]
    return None


# --------------------------------------------------------------- traitement
class LecteurCourriels:
    def __init__(self, depot: Depot, compte: CompteGoogle | None = None):
        self.depot = depot
        self.compte = compte or CompteGoogle(depot)

    def suivis(self) -> list[dict]:
        """Participations sans résultat, avec le nom et les sites de l'organisateur."""
        debut = (datetime.now() - timedelta(days=DUREE_SUIVI)).isoformat()
        relais = {racine(domaine(r[0])) for r in self.depot.base.tous("SELECT url FROM sources WHERE url IS NOT NULL")}
        suivis = []
        for r in self.depot.base.tous(
                """SELECT p.id, p.concours_id, p.horodatage, p.statut, c.titre, c.lot_description, c.url, c.url_participation,
                          c.date_limite, k.url_reglement, o.nom AS organisateur, o.site
                   FROM participations p JOIN concours c ON c.id=p.concours_id LEFT JOIN conditions k ON k.concours_id=c.id
                   LEFT JOIN organisateurs o ON o.id=c.organisateur_id
                   WHERE p.statut IN ('en_attente','a_verifier','confirmee') AND (p.horodatage>=? OR c.date_limite>=?)
                   ORDER BY p.horodatage DESC""", (debut, debut[:10])):
            s = dict(r)
            sites = {racine(domaine(u)) for u in (r["url_participation"], r["url_reglement"], r["url"], r["site"])
                     if u and not est_reseau_social(u)}
            s["sites"] = {d for d in sites if "." in d} - relais - DOMAINES_COMMUNS
            nom = re.sub(r'["()@{}\\]', " ", r["organisateur"] or "").strip()
            s["nom"] = nom if len(_plat(nom)) >= 3 and "." not in nom else ""
            suivis.append(s)
        return suivis

    @staticmethod
    def requetes(suivis: list[dict]) -> list[str]:
        """Recherches Gmail limitées aux organisateurs suivis et à la période utile."""
        termes = sorted({f"from:{d}" for s in suivis for d in s["sites"]} | {f'from:"{s["nom"]}"' for s in suivis if s["nom"]})
        if not termes:
            return []
        debut = min(datetime.fromisoformat(s["horodatage"]) for s in suivis) - timedelta(hours=1)
        return [f"after:{int(debut.timestamp())} {{{' '.join(termes[i:i + 15])}}}" for i in range(0, len(termes), 15)]

    def executer(self, progression=lambda *a: None) -> Bilan:
        bilan = Bilan()
        suivis = self.suivis()
        connus = {r[0] for r in self.depot.base.tous("SELECT id_message FROM courriels")}
        ids: list[str] = []
        for q in self.requetes(suivis):
            page = None
            while len(ids) < MAX_MESSAGES:
                r = self.compte.lire_gmail("messages", q=q, maxResults=100, **({"pageToken": page} if page else {}))
                ids += [m["id"] for m in r.get("messages") or [] if m["id"] not in connus and m["id"] not in ids]
                page = r.get("nextPageToken")
                if not page:
                    break
            else:
                bilan.limite = True
        bilan.limite = bilan.limite or len(ids) > MAX_MESSAGES
        ids = ids[:MAX_MESSAGES]
        if ids:
            Profil(self.depot).lire()  # nom, téléphone… : masqués dans les extraits conservés
        for i, mid in enumerate(ids):
            progression(f"Lecture des e-mails {i + 1}/{len(ids)}…", i / len(ids))
            try:
                self._traiter(lire_message(self.compte.lire_gmail(f"messages/{mid}", format="full")), suivis, bilan)
                bilan.lus += 1
            except Reconnexion:
                raise
            except (ErreurCompte, KeyError, ValueError) as e:
                bilan.erreurs.append(str(e))
                log.warning("Message non lu : %s", e)
        self.depot.definir_parametre("derniere_lecture_courriels", maintenant_iso())
        return bilan

    def _associer(self, m: Message, suivis: list[dict]) -> tuple[dict | None, bool, bool]:
        """(participation, site officiel ?, certitude ?)"""
        d, nom = racine(m.domaine), _plat(m.nom)
        possibles = [s for s in suivis if datetime.fromisoformat(s["horodatage"]) <= m.recu + timedelta(minutes=5)]
        officiels = [s for s in possibles if d in s["sites"]]
        candidats = officiels or [s for s in possibles if s["nom"] and f" {_plat(s['nom'])} " in f" {nom} "]
        if not candidats:
            return None, False, False
        concours = {s["concours_id"] for s in candidats}
        if len(concours) > 1:
            contenu = set(_plat(f"{m.sujet} {m.texte}").split())
            points = {s["concours_id"]: len({x for x in _plat(f"{s['titre']} {s['lot_description'] or ''}").split() if len(x) > 4} & contenu)
                      for s in candidats}
            tries = sorted(points.values(), reverse=True)
            if tries[0] == tries[1] or tries[0] == 0:
                return None, bool(officiels), False
            concours = {max(points, key=points.get)}
        # plusieurs participations au même concours : la dernière avant le message
        choix = next(s for s in candidats if s["concours_id"] in concours)
        return choix, bool(officiels), True

    def _traiter(self, m: Message, suivis: list[dict], bilan: Bilan) -> None:
        sorte, extrait = classer(m.sujet, m.texte)
        s, officiel, certain = self._associer(m, suivis)
        if sorte is None or (s is None and not officiel and not any(x["nom"] and _plat(x["nom"]) in _plat(m.nom) for x in suivis)):
            self._garder(m.id, m.recu, "autre", statut="ignore")  # identifiant seul, pour ne pas le relire
            return
        plat = _plat(m.texte)
        alertes = []
        if not officiel:
            alertes.append("domaine_different")
        if not m.authentifie:
            alertes.append("non_authentifie")
        if sorte in ("gain", "action") and _ARGENT.search(plat):
            alertes.append("argent")
        if sorte in ("gain", "action") and _CODE.search(plat):
            alertes.append("code")
        if not certain:
            alertes.append("concours_incertain")
        statut = "a_traiter"
        if sorte == "confirmation" and s and not alertes:
            if s["statut"] in ("a_verifier", "en_attente"):
                self.depot.modifier_participation(s["id"], statut="confirmee", confirmation_recue=1,
                                                  preuve=preuve(m.domaine, m.sujet, m.recu, extrait),
                                                  notes="Confirmation reçue par e-mail.")
                self.depot.retirer_motif(s["concours_id"], "participation_a_verifier")
                s["statut"] = "confirmee"
                bilan.confirmes += 1
            statut = "applique"
        delai = delai_reclamation(m.texte, m.recu.date()) if sorte == "gain" else None
        self._garder(m.id, m.recu, sorte, statut, m.domaine, m.sujet, extrait, s, alertes, delai)
        if statut == "a_traiter":
            bilan.a_traiter += 1
            bilan.gains += sorte == "gain"

    def _garder(self, mid, recu, sorte, statut, dom=None, sujet=None, extrait=None, s=None, alertes=(), delai=None):
        self.depot.base.executer(
            "INSERT OR IGNORE INTO courriels(id_message, recu_le, sorte, statut, domaine, sujet, extrait, concours_id, "
            "participation_id, alertes, repondre_avant, cree_le) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (mid, recu.replace(microsecond=0).isoformat(), sorte, statut, dom, journal.masquer(sujet or "")[:200] or None,
             journal.masquer(extrait or "") or None, s["concours_id"] if s else None, s["id"] if s else None,
             json.dumps(list(alertes)), delai.isoformat() if delai else None, maintenant_iso()))


def preuve(dom: str, sujet: str, recu: datetime, extrait: str) -> str:
    return json.dumps({"message_trouve": journal.masquer(extrait), "domaine": dom, "sujet": journal.masquer(sujet),
                       "horodatage": recu.replace(microsecond=0).isoformat(), "origine": "e-mail"}, ensure_ascii=False)


# ------------------------------------------------------- actions de l'utilisateur
def lister(depot: Depot, tous: bool = False) -> list[dict]:
    lignes = depot.base.tous(
        "SELECT m.*, c.titre FROM courriels m LEFT JOIN concours c ON c.id=m.concours_id WHERE m.sorte<>'autre'" +
        ("" if tous else " AND m.statut='a_traiter'") +
        " ORDER BY CASE m.sorte WHEN 'gain' THEN 0 WHEN 'action' THEN 1 ELSE 2 END, m.recu_le DESC")
    return [{**dict(r), "alertes": json.loads(r["alertes"] or "[]")} for r in lignes]


def terminer(depot: Depot, mid: str, statut: str = "traite") -> None:
    if statut not in ("traite", "ignore", "applique"):
        raise ErreurMetier("Statut d'e-mail invalide.")
    depot.base.executer("UPDATE courriels SET statut=? WHERE id_message=?", (statut, mid))


def confirmer(depot: Depot, m: dict) -> None:
    """L'utilisateur a contrôlé le message : la participation est confirmée."""
    if not m.get("participation_id"):
        raise ErreurMetier("Aucune participation n'est reliée à ce message.")
    p = depot.participation(m["participation_id"])
    if p["statut"] in ("a_verifier", "en_attente"):
        depot.modifier_participation(p["id"], statut="confirmee", confirmation_recue=1,
                                     preuve=preuve(m["domaine"], m["sujet"] or "", datetime.fromisoformat(m["recu_le"]), m["extrait"] or ""),
                                     notes="Confirmation reçue par e-mail, contrôlée par l'utilisateur.")
        depot.retirer_motif(p["concours_id"], "participation_a_verifier")
    terminer(depot, m["id_message"])


def tout_oublier(depot: Depot) -> None:
    """Efface les traces d'e-mails (les participations et les gains restent)."""
    depot.base.executer("DELETE FROM courriels")


def lien_gmail(mid: str) -> str:
    return f"https://mail.google.com/mail/#all/{mid}"
