"""Couche métier sur la base : concours, conditions, tâches manuelles,
participations, résultats, lots, reventes, paramètres et historique."""
from __future__ import annotations

import csv
import json
import re
import shutil
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from . import analyse, chemins, journal
from .classement import calculer_score
from .db import Base
from .outils import (aujourd_hui, date_depuis_iso, domaine, est_expire, maintenant_iso, normaliser_url,
                     parse_montant, valider_url)

log = journal.logger("depot")

PARAMETRES_DEFAUT = {
    "pays_residence": "Belgique",
    "langue": "fr",
    "frequence_actualisation_heures": "12",
    "max_participations_jour": "20",
    "delai_min_par_site_s": "5",
    "max_requetes_par_site_heure": "60",
    "delai_entre_participations_s": "20",
    "notifications": "1",
    "arret_urgence": "0",
    "sauvegarde_auto": "1",
    "masquer_non_eligibles": "1",
    "max_elements_par_source": "40",
    "age_max_annonce_jours": "120",
    "derniere_decouverte": "",
    "frequence_courriels_heures": "6",
    "derniere_lecture_courriels": "",
    "theme": "auto",
    "taille_texte": "100",
    "animations": "1",
    "arriere_plan": "0",
    "ia_mode": "desactivee",
    "ia_modele": "",
    "ia_adresse": "",
    "ia_max_jour": "30",
    "ia_compteur": "",
    "derniere_sauvegarde_auto": "",
}

STATUTS_PARTICIPATION_ACTIFS = ("en_attente", "confirmee", "gagnee", "perdue", "a_verifier")


# ------------------------------------------------------------------ erreurs
class ErreurMetier(Exception):
    """Erreur affichable telle quelle à l'utilisateur."""


class LimiteParticipationAtteinte(ErreurMetier):
    pass


class LimiteQuotidienneAtteinte(ErreurMetier):
    pass


class DoublonSoumission(ErreurMetier):
    pass


class ConcoursIndisponible(ErreurMetier):
    pass


class PreuveManquante(ErreurMetier):
    pass


class ArretUrgenceActif(ErreurMetier):
    pass


# ------------------------------------------------------------ arrêt d'urgence
class ArretUrgence:
    """Drapeau partagé entre les fils + persistance en base (survit au redémarrage)."""

    def __init__(self):
        self._evt = threading.Event()

    def activer(self):
        self._evt.set()

    def desactiver(self):
        self._evt.clear()

    @property
    def actif(self) -> bool:
        return self._evt.is_set()

    def verifier(self):
        if self._evt.is_set():
            raise ArretUrgenceActif("Arrêt d'urgence actif : aucune requête ni participation n'est effectuée.")

    def attendre(self, secondes: float) -> bool:
        """Pause interruptible ; retourne True si l'arrêt a été déclenché pendant l'attente."""
        return self._evt.wait(max(0.0, secondes))


def cle_periode(periode: str, quand: datetime | None = None) -> str:
    quand = quand or datetime.now()
    if periode == "jour":
        return quand.date().isoformat()
    if periode == "semaine":
        a, s, _ = quand.isocalendar()
        return f"{a}-S{s:02d}"
    return "total"


def calcul_montant_net(prix_vente, frais_plateforme=0, autres_frais=0, frais_lot=0) -> float | None:
    """Montant réellement encaissé : prix − frais de plateforme − autres frais − frais liés au lot."""
    if prix_vente is None:
        return None
    net = float(prix_vente) - float(frais_plateforme or 0) - float(autres_frais or 0) - float(frais_lot or 0)
    return round(net, 2)


def _dict(r):
    return dict(r) if r is not None else None


class Depot:
    COLONNES_CONCOURS = {
        "titre", "url", "url_participation", "date_limite", "date_resultats", "lot_description", "lot_type",
        "valeur_estimee", "valeur_verifiable", "nb_lots", "nb_participants_connu", "gratuit", "eligible_belgique",
        "mode_participation", "statut", "vu", "duree_estimee_min", "nb_participations_autorisees",
        "periode_participation", "motif_confirmation", "notes", "derniere_verification", "nb_echecs_acces",
        "derniere_erreur", "source_id", "publie_le",
    }
    COLONNES_CONDITIONS = {
        "texte", "url_reglement", "empreinte", "analyse_le", "automatisation", "methode_autorisee",
        "verifie_par_utilisateur", "verifie_le", "achat_obligatoire", "consentement_requis", "consentement_donne",
        "captcha", "question_creative", "question_subsidiaire", "question_culture", "reseau_social",
        "robots_interdit", "compte_requis", "age_minimum", "pays_mentionnes", "extraits", "motifs_supplementaires",
        "justifications", "alertes",
    }

    def __init__(self, base: Base | None = None):
        self.base = base or Base()
        self.arret = ArretUrgence()
        self.initialiser()

    def restaurer(self, fichier):
        """Restaure une sauvegarde, puis ajoute les réglages et sources qu'elle ne connaissait pas."""
        securite = self.base.restaurer(fichier)
        self.initialiser()
        return securite

    def reprendre(self, dossier):
        """Reprend les données d'une ancienne version, puis ajoute les réglages et sources plus récents."""
        securite = self.base.reprendre(dossier)
        self.initialiser()
        return securite

    # ============================================================ paramètres
    def initialiser(self):
        with self.base.transaction() as c:
            for cle, val in PARAMETRES_DEFAUT.items():
                c.execute("INSERT OR IGNORE INTO parametres(cle, valeur, modifie_le) VALUES (?,?,?)",
                          (cle, val, maintenant_iso()))
            for nom, typ, desc in (("Ajout manuel", "manuel", "URL saisies dans l'application"),
                                   ("Import de fichier", "import", "Listes d'URL importées (TXT/CSV)")):
                c.execute("INSERT OR IGNORE INTO sources(nom, type, fiabilite, description, cree_le, actif) "
                          "VALUES (?,?,?,?,?,1)", (nom, typ, 70, desc, maintenant_iso()))
        if self.parametre("arret_urgence") == "1":
            self.arret.activer()
        self._charger_sources_defaut()

    def _charger_sources_defaut(self):
        """Ajoute les sources livrées avec l'application. Chaque source porte la version qui l'a introduite :
        une mise à jour n'ajoute que les nouvelles, sans faire revenir celles que l'utilisateur a supprimées."""
        chargee = self.parametre_int("sources_defaut_chargees", 0)
        f = chemins.fichier_sources_defaut()
        if not f.is_file():
            return
        try:
            sources = json.loads(f.read_text(encoding="utf-8"))
            for s in sources:
                if s.get("depuis", 1) <= chargee:
                    if s.get("pays"):  # information ajoutée en version 2 aux sources déjà présentes
                        with self.base.transaction() as c:
                            c.execute("UPDATE sources SET pays=? WHERE nom=? AND pays IS NULL", (s["pays"], s["nom"]))
                    continue
                try:
                    self.ajouter_source(s["nom"], s["type"], s.get("url"), actif=s.get("actif", True),
                                        fiabilite=s.get("fiabilite", 50), description=s.get("description"),
                                        motif_liens=s.get("motif_liens"), analyser_pages=s.get("analyser_pages", True),
                                        pays=s.get("pays"))
                except ErreurMetier:
                    pass
            derniere = max((s.get("depuis", 1) for s in sources), default=1)
        except (ValueError, KeyError) as e:
            log.error("Fichier des sources par défaut invalide : %s", e)
            return
        if derniere > chargee:
            self.definir_parametre("sources_defaut_chargees", str(derniere))

    def parametre(self, cle: str, defaut: str | None = None) -> str | None:
        v = self.base.valeur("SELECT valeur FROM parametres WHERE cle=?", (cle,))
        return v if v is not None else (defaut if defaut is not None else PARAMETRES_DEFAUT.get(cle))

    def parametre_int(self, cle: str, defaut: int = 0) -> int:
        try:
            return int(float(self.parametre(cle) or defaut))
        except (TypeError, ValueError):
            return defaut

    def definir_parametre(self, cle: str, valeur) -> None:
        with self.base.transaction() as c:
            c.execute("INSERT INTO parametres(cle, valeur, modifie_le) VALUES (?,?,?) "
                      "ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur, modifie_le=excluded.modifie_le",
                      (cle, str(valeur), maintenant_iso()))

    def parametres(self) -> dict:
        return {**PARAMETRES_DEFAUT, **{r["cle"]: r["valeur"] for r in self.base.tous("SELECT cle, valeur FROM parametres")}}

    def activer_arret_urgence(self, actif: bool = True):
        if actif:
            self.arret.activer()
        else:
            self.arret.desactiver()
        self.definir_parametre("arret_urgence", "1" if actif else "0")
        self.journaliser("avertissement" if actif else "info", "securite",
                         "Arrêt d'urgence ACTIVÉ" if actif else "Arrêt d'urgence désactivé")

    # ============================================================ historique
    def journaliser(self, niveau: str, categorie: str, message: str, concours_id: int | None = None):
        message = journal.masquer(message)[:2000]
        try:
            with self.base.transaction() as c:
                c.execute("INSERT INTO historique(horodatage, niveau, categorie, message, concours_id) VALUES (?,?,?,?,?)",
                          (maintenant_iso(), niveau, categorie, message, concours_id))
        except Exception as e:  # le journal ne doit jamais faire échouer l'opération
            log.error("Historique non écrit : %s", e)
        getattr(log, {"info": "info", "avertissement": "warning", "erreur": "error"}[niveau])("[%s] %s", categorie, message)

    def historique(self, limite: int = 500, niveau: str | None = None) -> list[dict]:
        if niveau:
            return [dict(r) for r in self.base.tous(
                "SELECT * FROM historique WHERE niveau=? ORDER BY id DESC LIMIT ?", (niveau, limite))]
        return [dict(r) for r in self.base.tous("SELECT * FROM historique ORDER BY id DESC LIMIT ?", (limite,))]

    # ============================================================== sources
    def ajouter_source(self, nom, type_, url=None, actif=True, fiabilite=50, description=None,
                       motif_liens=None, analyser_pages=True, pays=None) -> int:
        nom = (nom or "").strip()
        if not nom:
            raise ErreurMetier("Le nom de la source est obligatoire.")
        if type_ not in ("rss", "page", "manuel", "import"):
            raise ErreurMetier("Type de source invalide.")
        if type_ in ("rss", "page"):
            url = valider_url(url)
        if motif_liens:
            try:
                re.compile(motif_liens)
            except re.error as e:
                raise ErreurMetier(f"Motif de liens invalide : {e}")
        if self.base.un("SELECT 1 FROM sources WHERE nom=?", (nom,)):
            raise ErreurMetier(f"Une source nommée « {nom} » existe déjà.")
        with self.base.transaction() as c:
            cur = c.execute("INSERT INTO sources(nom, type, url, motif_liens, analyser_pages, actif, fiabilite, description, pays, cree_le) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (nom, type_, url, motif_liens or None, 1 if analyser_pages else 0, 1 if actif else 0,
                             int(max(0, min(100, fiabilite))), description, pays, maintenant_iso()))
            return cur.lastrowid

    def modifier_source(self, sid: int, **champs):
        autorises = {"nom", "url", "motif_liens", "analyser_pages", "actif", "fiabilite", "description", "pays",
                     "derniere_execution", "dernier_statut", "derniere_erreur", "nb_echecs_consecutifs"}
        champs = {k: v for k, v in champs.items() if k in autorises}
        if "url" in champs and champs["url"]:
            champs["url"] = valider_url(champs["url"])
        if not champs:
            return
        sets = ", ".join(f"{k}=?" for k in champs)
        with self.base.transaction() as c:
            c.execute(f"UPDATE sources SET {sets} WHERE id=?", (*champs.values(), sid))

    def supprimer_source(self, sid: int):
        s = self.source(sid)
        if s and s["type"] in ("manuel", "import"):
            raise ErreurMetier("Cette source interne ne peut pas être supprimée.")
        with self.base.transaction() as c:
            c.execute("DELETE FROM sources WHERE id=?", (sid,))

    def source(self, sid: int) -> dict | None:
        return _dict(self.base.un("SELECT * FROM sources WHERE id=?", (sid,)))

    def source_par_type(self, type_: str) -> dict | None:
        return _dict(self.base.un("SELECT * FROM sources WHERE type=? ORDER BY id LIMIT 1", (type_,)))

    def sources(self, actives_seulement=False) -> list[dict]:
        sql = "SELECT * FROM sources" + (" WHERE actif=1" if actives_seulement else "") + " ORDER BY type, nom"
        return [dict(r) for r in self.base.tous(sql)]

    # ======================================================== organisateurs
    def organisateur(self, nom: str | None, site: str | None = None) -> int | None:
        nom = (nom or "").strip()[:150]
        if not nom:
            return None
        r = self.base.un("SELECT id FROM organisateurs WHERE nom=?", (nom,))
        if r:
            return r[0]
        with self.base.transaction() as c:
            c.execute("INSERT OR IGNORE INTO organisateurs(nom, site, cree_le) VALUES (?,?,?)", (nom, site, maintenant_iso()))
        return self.base.valeur("SELECT id FROM organisateurs WHERE nom=?", (nom,))

    def organisateurs(self) -> list[dict]:
        return [dict(r) for r in self.base.tous("SELECT * FROM organisateurs ORDER BY nom")]

    # ============================================================== concours
    def trouver_par_url(self, url: str) -> dict | None:
        try:
            n = normaliser_url(url)
        except ValueError:
            return None
        return _dict(self.base.un("SELECT * FROM concours WHERE url_normalisee=?", (n,)))

    def trouver_par_participation(self, url: str) -> dict | None:
        """Concours menant à la même page de participation (paramètres de suivi ignorés)."""
        try:
            n = normaliser_url(url)
        except ValueError:
            return None
        for r in self.base.tous("SELECT * FROM concours WHERE url_participation IS NOT NULL AND supprime_le IS NULL"):
            try:
                if normaliser_url(r["url_participation"]) == n:
                    return dict(r)
            except ValueError:
                continue
        return None

    def ajouter_concours(self, donnees: dict, source_id: int | None = None,
                         conditions: dict | None = None) -> tuple[int, bool]:
        """Ajoute un concours. Retourne (id, cree). Un doublon (URL normalisée) n'est pas recréé."""
        url = valider_url(donnees.get("url", ""))
        url_n = normaliser_url(url)
        existant = self.base.un("SELECT id FROM concours WHERE url_normalisee=?", (url_n,))
        if existant:
            return existant[0], False
        titre = (donnees.get("titre") or "").strip() or f"Concours sur {domaine(url)}"
        orga_id = self.organisateur(donnees.get("organisateur"), donnees.get("site_organisateur"))
        champs = {k: v for k, v in donnees.items() if k in self.COLONNES_CONCOURS and k not in ("titre", "url")}
        self._valider_champs_concours(champs)
        maintenant = maintenant_iso()
        cols = ["titre", "url", "url_normalisee", "organisateur_id", "source_id", "decouvert_le", "mis_a_jour_le", *champs]
        vals = [titre[:300], url, url_n, orga_id, source_id or donnees.get("source_id"), maintenant, maintenant, *champs.values()]
        with self.base.transaction() as c:
            cur = c.execute(f"INSERT INTO concours({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
            cid = cur.lastrowid
            c.execute("INSERT INTO conditions(concours_id) VALUES (?)", (cid,))
        if conditions:
            self.enregistrer_conditions(cid, conditions, recalculer=False)
        self.recalculer(cid)
        self.journaliser("info", "concours", f"Nouveau concours : {titre[:120]}", cid)
        return cid, True

    def _valider_champs_concours(self, champs: dict):
        for cle in ("date_limite", "date_resultats"):
            if cle in champs:
                v = champs[cle]
                if v in ("", None):
                    champs[cle] = None
                else:
                    d = date_depuis_iso(v)
                    if d is None:
                        raise ErreurMetier(f"Date invalide pour {cle.replace('_', ' ')} : {v}")
                    champs[cle] = d.isoformat()
        if "valeur_estimee" in champs and champs["valeur_estimee"] not in (None, ""):
            try:
                champs["valeur_estimee"] = parse_montant(champs["valeur_estimee"])
            except ValueError as e:
                raise ErreurMetier(str(e))
            if champs["valeur_estimee"] is not None and champs["valeur_estimee"] < 0:
                raise ErreurMetier("La valeur estimée ne peut pas être négative.")
        elif "valeur_estimee" in champs:
            champs["valeur_estimee"] = None
        for cle in ("gratuit", "eligible_belgique"):
            if cle in champs and champs[cle] not in ("oui", "non", "inconnu"):
                raise ErreurMetier(f"Valeur invalide pour {cle} : {champs[cle]}")
        if "url_participation" in champs and champs["url_participation"]:
            champs["url_participation"] = valider_url(champs["url_participation"])
        for cle in ("nb_participations_autorisees", "nb_lots", "nb_participants_connu", "duree_estimee_min"):
            if cle in champs and champs[cle] not in (None, ""):
                try:
                    champs[cle] = int(champs[cle])
                except (TypeError, ValueError):
                    raise ErreurMetier(f"Nombre entier attendu pour {cle.replace('_', ' ')}.")
            elif cle in champs:
                champs[cle] = 1 if cle == "nb_participations_autorisees" else None

    def modifier_concours(self, cid: int, champs: dict, organisateur: str | None = None, recalculer=True):
        champs = {k: v for k, v in champs.items() if k in self.COLONNES_CONCOURS}
        if "url" in champs:
            url = valider_url(champs["url"])
            url_n = normaliser_url(url)
            autre = self.base.un("SELECT id FROM concours WHERE url_normalisee=? AND id<>?", (url_n, cid))
            if autre:
                raise ErreurMetier(f"Cette URL correspond déjà au concours n°{autre[0]}.")
            champs["url"] = url
            champs["url_normalisee"] = url_n
        if "titre" in champs and not str(champs["titre"]).strip():
            raise ErreurMetier("Le titre est obligatoire.")
        self._valider_champs_concours(champs)
        if organisateur is not None:
            champs["organisateur_id"] = self.organisateur(organisateur)
        champs["mis_a_jour_le"] = maintenant_iso()
        sets = ", ".join(f"{k}=?" for k in champs)
        with self.base.transaction() as c:
            c.execute(f"UPDATE concours SET {sets} WHERE id=?", (*champs.values(), cid))
        if recalculer:
            self.recalculer(cid)

    def supprimer_concours(self, cid: int):
        """Suppression logique : le concours reste en base (supprime_le renseigné)."""
        with self.base.transaction() as c:
            c.execute("UPDATE concours SET supprime_le=?, mis_a_jour_le=? WHERE id=?", (maintenant_iso(), maintenant_iso(), cid))
            c.execute("UPDATE taches_manuelles SET statut='traitee', traitee_le=?, modifie_le=?, "
                      "notes=COALESCE(notes,'') || ' [concours supprimé]' WHERE concours_id=? AND statut='a_faire'",
                      (maintenant_iso(), maintenant_iso(), cid))
        self.journaliser("info", "concours", "Concours supprimé (suppression logique)", cid)

    def restaurer_concours(self, cid: int):
        with self.base.transaction() as c:
            c.execute("UPDATE concours SET supprime_le=NULL, mis_a_jour_le=? WHERE id=?", (maintenant_iso(), cid))
        self.recalculer(cid)
        self.journaliser("info", "concours", "Concours restauré", cid)

    def marquer_vu(self, cid: int):
        with self.base.transaction() as c:
            c.execute("UPDATE concours SET vu=1 WHERE id=? AND vu=0", (cid,))

    def concours(self, cid: int) -> dict | None:
        r = self.base.un("""SELECT c.*, o.nom AS organisateur, s.nom AS source, s.fiabilite AS fiabilite_source
                            FROM concours c LEFT JOIN organisateurs o ON o.id=c.organisateur_id
                            LEFT JOIN sources s ON s.id=c.source_id WHERE c.id=?""", (cid,))
        return _dict(r)

    def conditions(self, cid: int) -> dict:
        r = self.base.un("SELECT * FROM conditions WHERE concours_id=?", (cid,))
        d = _dict(r) or {}
        if d.get("motifs_supplementaires"):
            try:
                d["motifs_supplementaires"] = json.loads(d["motifs_supplementaires"])
            except ValueError:
                d["motifs_supplementaires"] = []
        else:
            d["motifs_supplementaires"] = []
        for cle, vide in (("justifications", dict), ("alertes", list)):
            try:
                d[cle] = json.loads(d.get(cle) or "null") or vide()
            except ValueError:
                d[cle] = vide()
        return d

    def enregistrer_conditions(self, cid: int, champs: dict, recalculer=True):
        champs = {k: v for k, v in champs.items() if k in self.COLONNES_CONDITIONS}
        if "automatisation" in champs and champs["automatisation"] not in ("autorisee", "interdite", "ambigue", "inconnue"):
            raise ErreurMetier("Valeur d'automatisation invalide.")
        for k in ("extraits", "motifs_supplementaires", "pays_mentionnes", "justifications", "alertes"):
            if k in champs and isinstance(champs[k], (list, tuple, dict)):
                champs[k] = json.dumps(champs[k], ensure_ascii=False)
        for k, v in list(champs.items()):
            if isinstance(v, bool):
                champs[k] = int(v)
        if champs.get("verifie_par_utilisateur") and "verifie_le" not in champs:
            champs["verifie_le"] = maintenant_iso()
        if not champs:
            return
        with self.base.transaction() as c:
            c.execute("INSERT OR IGNORE INTO conditions(concours_id) VALUES (?)", (cid,))
            sets = ", ".join(f"{k}=?" for k in champs)
            c.execute(f"UPDATE conditions SET {sets} WHERE concours_id=?", (*champs.values(), cid))
        if recalculer:
            self.recalculer(cid)

    def ajouter_motif(self, cid: int, code: str):
        motifs = self.conditions(cid).get("motifs_supplementaires") or []
        if code not in motifs:
            motifs.append(code)
            self.enregistrer_conditions(cid, {"motifs_supplementaires": motifs})

    def retirer_motif(self, cid: int, code: str):
        motifs = [m for m in (self.conditions(cid).get("motifs_supplementaires") or []) if m != code]
        self.enregistrer_conditions(cid, {"motifs_supplementaires": motifs})

    def recalculer(self, cid: int, ref: date | None = None) -> dict | None:
        """Statut (expiration), catégorie, score et tâche manuelle d'un concours."""
        c = self.concours(cid)
        if c is None:
            return None
        cond = self.conditions(cid)
        statut = c["statut"]
        if statut in ("actif", "inaccessible", "non_eligible") and est_expire(c["date_limite"], ref):
            statut = "expire"
        elif statut == "expire" and not est_expire(c["date_limite"], ref):
            statut = "actif"  # date limite corrigée/prolongée
        c["statut"] = statut
        categorie, statut, codes = analyse.determiner_categorie(c, cond)
        c["statut"] = statut
        score, detail = calculer_score(c, cond, c.get("fiabilite_source"), ref)
        with self.base.transaction() as cx:
            cx.execute("UPDATE concours SET statut=?, categorie=?, score=?, score_detail=? WHERE id=?",
                       (statut, categorie, score, json.dumps(detail, ensure_ascii=False), cid))
        self._synchroniser_tache(cid, c, cond, categorie, statut, codes, score, ref)
        return {"categorie": categorie, "statut": statut, "codes": codes, "score": score}

    def _synchroniser_tache(self, cid, c, cond, categorie, statut, codes, score, ref=None):
        maintenant = maintenant_iso()
        ouverte = self.base.un("SELECT * FROM taches_manuelles WHERE concours_id=? AND statut='a_faire'", (cid,))
        if c.get("supprime_le"):
            return
        if statut in ("expire", "termine"):
            if ouverte:
                with self.base.transaction() as cx:
                    cx.execute("UPDATE taches_manuelles SET statut='expiree', modifie_le=? WHERE id=?", (maintenant, ouverte["id"]))
            return
        besoin = categorie in ("manuel", "a_verifier") and statut in ("actif", "inaccessible")
        if not besoin:
            if ouverte:
                note = " [déplacé vers l'automatisation autorisée]" if categorie == "automatisable" else " [non éligible]"
                with self.base.transaction() as cx:
                    cx.execute("UPDATE taches_manuelles SET statut='traitee', traitee_le=?, modifie_le=?, "
                               "notes=COALESCE(notes,'') || ? WHERE id=?", (maintenant, maintenant, note, ouverte["id"]))
            return
        codes_json = json.dumps(codes)
        motif = analyse.libelle_motifs(codes)
        etapes = json.dumps(analyse.construire_etapes(codes, cond.get("url_reglement")), ensure_ascii=False)
        priorite = analyse.priorite_tache(score, c.get("date_limite"), ref)
        with self.base.transaction() as cx:
            if ouverte:
                cx.execute("UPDATE taches_manuelles SET motif=?, codes_motif=?, etapes=?, priorite=MIN(priorite, ?), modifie_le=? "
                           "WHERE id=?", (motif, codes_json, etapes, priorite, maintenant, ouverte["id"]))
                return
            # Une tâche déjà marquée « traitée » n'est pas recréée, sauf nouveau motif bloquant
            deja = cx.execute("SELECT codes_motif FROM taches_manuelles WHERE concours_id=? AND statut='traitee' "
                              "ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
            if deja is not None:
                anciens = set(json.loads(deja[0] or "[]"))
                nouveaux = {k for k in codes if k in analyse.MOTIFS_BLOQUANTS} - anciens
                if not nouveaux:
                    return
            cx.execute("INSERT INTO taches_manuelles(concours_id, motif, codes_motif, etapes, priorite, statut, cree_le, modifie_le) "
                       "VALUES (?,?,?,?,?,'a_faire',?,?)", (cid, motif, codes_json, etapes, priorite, maintenant, maintenant))

    def lister_concours(self, filtres: dict | None = None, limite: int = 2000) -> list[dict]:
        f = filtres or {}
        where, params = ["1=1"], []
        if not f.get("inclure_supprimes"):
            where.append("c.supprime_le IS NULL")
        if f.get("categorie"):
            where.append("c.categorie=?")
            params.append(f["categorie"])
        if f.get("statut"):
            if isinstance(f["statut"], (list, tuple)):
                where.append(f"c.statut IN ({','.join('?' * len(f['statut']))})")
                params += list(f["statut"])
            else:
                where.append("c.statut=?")
                params.append(f["statut"])
        if f.get("masquer_non_eligibles"):
            where.append("c.statut <> 'non_eligible'")
        if f.get("lot_type"):
            where.append("c.lot_type=?")
            params.append(f["lot_type"])
        if f.get("valeur_min") not in (None, ""):
            where.append("COALESCE(c.valeur_estimee,0) >= ?")
            params.append(float(f["valeur_min"]))
        if f.get("valeur_max") not in (None, ""):
            where.append("c.valeur_estimee IS NOT NULL AND c.valeur_estimee <= ?")
            params.append(float(f["valeur_max"]))
        if f.get("jours_max") not in (None, ""):
            where.append("c.date_limite IS NOT NULL AND c.date_limite <= ? AND c.date_limite >= ?")
            params += [(aujourd_hui() + timedelta(days=int(f["jours_max"]))).isoformat(), aujourd_hui().isoformat()]
        if f.get("organisateur"):
            where.append("o.nom LIKE ?")
            params.append(f"%{f['organisateur']}%")
        if f.get("mode_participation"):
            where.append("c.mode_participation=?")
            params.append(f["mode_participation"])
        if f.get("texte"):
            where.append("(c.titre LIKE ? OR c.lot_description LIKE ? OR c.url LIKE ? OR o.nom LIKE ?)")
            params += [f"%{f['texte']}%"] * 4
        if f.get("score_min") not in (None, ""):
            where.append("c.score >= ?")
            params.append(float(f["score_min"]))
        if f.get("pays"):
            where.append("(k.pays_mentionnes LIKE ?" + (" OR c.eligible_belgique='oui')" if f["pays"] == "Belgique" else ")"))
            params.append(f'%"{f["pays"]}"%')
        if f.get("sans_participation"):
            where.append("NOT EXISTS (SELECT 1 FROM participations p WHERE p.concours_id=c.id AND p.statut NOT IN ('annulee','echec'))")
        if f.get("nouveaux"):
            where.append("c.vu = 0")
        sql = f"""SELECT c.*, o.nom AS organisateur, s.nom AS source, s.fiabilite AS fiabilite_source,
                         k.automatisation, k.verifie_par_utilisateur, k.methode_autorisee, k.url_reglement,
                         k.consentement_requis, k.consentement_donne
                  FROM concours c
                  LEFT JOIN organisateurs o ON o.id=c.organisateur_id
                  LEFT JOIN sources s ON s.id=c.source_id
                  LEFT JOIN conditions k ON k.concours_id=c.id
                  WHERE {' AND '.join(where)}
                  ORDER BY c.score DESC, COALESCE(c.date_limite,'9999-12-31') ASC LIMIT ?"""
        lignes = [dict(r) for r in self.base.tous(sql, (*params, limite))]
        if f.get("confiance"):
            from .classement import niveau_confiance
            lignes = [l for l in lignes if niveau_confiance(l, l, l.get("fiabilite_source")) == f["confiance"]]
        return lignes

    def expirer_concours(self, ref: date | None = None) -> int:
        """Passe en « expiré » les concours dont la date limite est dépassée."""
        ref = ref or aujourd_hui()
        ids = [r[0] for r in self.base.tous(
            "SELECT id FROM concours WHERE supprime_le IS NULL AND statut IN ('actif','inaccessible','non_eligible') "
            "AND date_limite IS NOT NULL AND date_limite < ?", (ref.isoformat(),))]
        for cid in ids:
            self.recalculer(cid, ref)
        if ids:
            self.journaliser("info", "concours", f"{len(ids)} concours expiré(s) (date limite dépassée).")
        return len(ids)

    def recalculer_tout(self):
        for r in self.base.tous("SELECT id FROM concours WHERE supprime_le IS NULL"):
            self.recalculer(r[0])

    # ======================================================= tâches manuelles
    def taches(self, statut: str | None = "a_faire") -> list[dict]:
        sql = """SELECT t.*, c.titre, c.url, c.url_participation, c.lot_description, c.valeur_estimee, c.date_limite,
                        c.score, c.statut AS statut_concours, o.nom AS organisateur
                 FROM taches_manuelles t JOIN concours c ON c.id=t.concours_id
                 LEFT JOIN organisateurs o ON o.id=c.organisateur_id
                 WHERE c.supprime_le IS NULL"""
        params = []
        if statut:
            sql += " AND t.statut=?"
            params.append(statut)
        sql += " ORDER BY t.priorite ASC, COALESCE(c.date_limite,'9999-12-31') ASC, c.score DESC"
        res = []
        for r in self.base.tous(sql, params):
            d = dict(r)
            d["etapes"] = json.loads(d["etapes"] or "[]")
            res.append(d)
        return res

    def tache(self, tid: int) -> dict | None:
        r = _dict(self.base.un("SELECT * FROM taches_manuelles WHERE id=?", (tid,)))
        if r:
            r["etapes"] = json.loads(r["etapes"] or "[]")
        return r

    def marquer_tache_traitee(self, tid: int, notes: str | None = None):
        with self.base.transaction() as c:
            if notes is not None:
                c.execute("UPDATE taches_manuelles SET notes=? WHERE id=?", (notes, tid))
            c.execute("UPDATE taches_manuelles SET statut='traitee', traitee_le=?, modifie_le=? WHERE id=?",
                      (maintenant_iso(), maintenant_iso(), tid))
        t = self.tache(tid)
        self.journaliser("info", "manuel", "Tâche manuelle marquée comme traitée", t["concours_id"] if t else None)

    def modifier_tache(self, tid: int, notes: str | None = None, priorite: int | None = None):
        champs = {}
        if notes is not None:
            champs["notes"] = notes
        if priorite is not None:
            if priorite not in (1, 2, 3):
                raise ErreurMetier("Priorité invalide (1, 2 ou 3).")
            champs["priorite"] = priorite
        if not champs:
            return
        champs["modifie_le"] = maintenant_iso()
        with self.base.transaction() as c:
            c.execute(f"UPDATE taches_manuelles SET {', '.join(f'{k}=?' for k in champs)} WHERE id=?", (*champs.values(), tid))

    # ========================================================== participations
    def compter_participations(self, cid: int, periode_cle: str) -> int:
        return self.base.valeur(
            f"SELECT COUNT(*) FROM participations WHERE concours_id=? AND periode_cle=? "
            f"AND statut IN ({','.join('?' * len(STATUTS_PARTICIPATION_ACTIFS))})",
            (cid, periode_cle, *STATUTS_PARTICIPATION_ACTIFS), 0)

    def participations_auto_aujourdhui(self) -> int:
        debut = datetime.combine(aujourd_hui(), datetime.min.time()).isoformat()
        return self.base.valeur("SELECT COUNT(*) FROM participations WHERE methode='automatique' AND horodatage >= ? "
                                "AND statut <> 'annulee'", (debut,), 0)

    def _controler_participation(self, cx, c: dict, methode: str, periode_cle: str):
        if c is None or c.get("supprime_le"):
            raise ConcoursIndisponible("Concours introuvable ou supprimé.")
        if methode == "automatique":
            self.arret.verifier()
            if c["statut"] != "actif":
                raise ConcoursIndisponible(f"Concours non actif (statut : {c['statut']}).")
            if c["categorie"] != "automatisable":
                raise ConcoursIndisponible("Ce concours n'est pas dans la catégorie « automatisation autorisée ».")
            max_jour = self.parametre_int("max_participations_jour", 20)
            debut = datetime.combine(aujourd_hui(), datetime.min.time()).isoformat()
            n_jour = cx.execute("SELECT COUNT(*) FROM participations WHERE methode='automatique' AND horodatage>=? "
                                "AND statut<>'annulee'", (debut,)).fetchone()[0]
            if n_jour >= max_jour:
                raise LimiteQuotidienneAtteinte(f"Limite quotidienne atteinte ({max_jour} participations automatiques).")
            en_doute = cx.execute("SELECT COUNT(*) FROM participations WHERE concours_id=? AND periode_cle=? AND statut='a_verifier'",
                                  (c["id"], periode_cle)).fetchone()[0]
            if en_doute:
                raise DoublonSoumission("Une participation de cette période est « à vérifier » : pas de nouvel envoi "
                                        "tant qu'elle n'a pas été vérifiée.")
        actives = cx.execute(
            f"SELECT COUNT(*), SUM(confirmation_recue) FROM participations WHERE concours_id=? AND periode_cle=? "
            f"AND statut IN ({','.join('?' * len(STATUTS_PARTICIPATION_ACTIFS))})",
            (c["id"], periode_cle, *STATUTS_PARTICIPATION_ACTIFS)).fetchone()
        n, confirmees = actives[0], actives[1] or 0
        autorisees = c["nb_participations_autorisees"] or 1
        if n >= autorisees:
            if confirmees:
                raise DoublonSoumission("Une participation confirmée est déjà enregistrée pour cette période : "
                                        "pas de nouvelle soumission.")
            raise LimiteParticipationAtteinte(f"Nombre de participations autorisées atteint ({n}/{autorisees} "
                                              f"pour la période « {periode_cle} »).")

    def verifier_participation_possible(self, cid: int, methode: str = "manuelle", quand: datetime | None = None):
        c = self.concours(cid)
        periode_cle = cle_periode(c["periode_participation"] if c else "total", quand)
        self._controler_participation(self.base.cx(), c, methode, periode_cle)

    def enregistrer_participation(self, cid: int, methode: str = "manuelle", statut: str = "en_attente",
                                  confirmation_recue: bool = False, reference: str | None = None,
                                  preuve: str | None = None, date_resultats_prevue: str | None = None,
                                  notes: str | None = None, empreinte: str | None = None,
                                  quand: datetime | None = None) -> int:
        if methode not in ("manuelle", "automatique"):
            raise ErreurMetier("Méthode de participation invalide.")
        if statut in ("gagnee", "perdue"):
            raise ErreurMetier("Utilise « Déclarer le résultat » pour une participation gagnée ou perdue.")
        if statut == "confirmee" and not (confirmation_recue or reference or preuve):
            raise PreuveManquante("Une participation « confirmée » exige une confirmation, une référence ou une preuve.")
        drp = date_depuis_iso(date_resultats_prevue) if date_resultats_prevue else None
        if date_resultats_prevue and drp is None:
            raise ErreurMetier("Date de publication des résultats invalide.")
        quand = quand or datetime.now()
        c = self.concours(cid)
        periode_cle = cle_periode(c["periode_participation"] if c else "total", quand)
        with self.base.transaction() as cx:
            self._controler_participation(cx, c, methode, periode_cle)
            numero = (cx.execute("SELECT MAX(numero) FROM participations WHERE concours_id=? AND periode_cle=?",
                                 (cid, periode_cle)).fetchone()[0] or 0) + 1
            cur = cx.execute(
                "INSERT INTO participations(concours_id, horodatage, methode, statut, confirmation_recue, reference_confirmation, "
                "preuve, periode_cle, numero, date_resultats_prevue, notes, empreinte_soumission, modifie_le) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, quand.replace(microsecond=0).isoformat(), methode, statut, 1 if confirmation_recue else 0,
                 reference, preuve, periode_cle, numero, drp.isoformat() if drp else (c.get("date_resultats")),
                 notes, empreinte, maintenant_iso()))
            pid = cur.lastrowid
            if methode == "manuelle":
                cx.execute("UPDATE taches_manuelles SET statut='traitee', traitee_le=?, modifie_le=?, "
                           "notes=COALESCE(notes,'') || ' [participation enregistrée]' WHERE concours_id=? AND statut='a_faire'",
                           (maintenant_iso(), maintenant_iso(), cid))
        self.journaliser("info", "participation", f"Participation {methode} enregistrée (statut : {statut})", cid)
        return pid

    def modifier_participation(self, pid: int, **champs):
        autorises = {"statut", "confirmation_recue", "reference_confirmation", "preuve", "date_resultats_prevue", "notes"}
        champs = {k: v for k, v in champs.items() if k in autorises}
        p = self.participation(pid)
        if p is None:
            raise ErreurMetier("Participation introuvable.")
        if champs.get("statut") in ("gagnee", "perdue"):
            raise ErreurMetier("Utilise « Déclarer le résultat » pour une participation gagnée ou perdue.")
        if champs.get("statut") and champs["statut"] not in ("en_attente", "confirmee", "annulee", "a_verifier", "echec"):
            raise ErreurMetier("Statut invalide.")
        if champs.get("statut") == "confirmee":
            futur = {**p, **champs}
            if not (futur.get("confirmation_recue") or futur.get("reference_confirmation") or futur.get("preuve")):
                raise PreuveManquante("Pour passer en « confirmée », indiquez la confirmation reçue ou sa référence.")
        if "date_resultats_prevue" in champs and champs["date_resultats_prevue"]:
            d = date_depuis_iso(champs["date_resultats_prevue"])
            if d is None:
                raise ErreurMetier("Date de publication des résultats invalide.")
            champs["date_resultats_prevue"] = d.isoformat()
        if not champs:
            return
        champs["modifie_le"] = maintenant_iso()
        with self.base.transaction() as c:
            c.execute(f"UPDATE participations SET {', '.join(f'{k}=?' for k in champs)} WHERE id=?", (*champs.values(), pid))
        self.journaliser("info", "participation", f"Participation n°{pid} modifiée", p["concours_id"])

    def participation(self, pid: int) -> dict | None:
        return _dict(self.base.un("SELECT * FROM participations WHERE id=?", (pid,)))

    def participations(self, statut: str | None = None, cid: int | None = None) -> list[dict]:
        sql = """SELECT p.*, c.titre, c.url, c.nb_participations_autorisees, c.periode_participation, c.lot_description,
                        c.valeur_estimee, r.resultat, r.preuve AS preuve_resultat
                 FROM participations p JOIN concours c ON c.id=p.concours_id
                 LEFT JOIN resultats r ON r.participation_id=p.id WHERE 1=1"""
        params = []
        if statut:
            sql += " AND p.statut=?"
            params.append(statut)
        if cid:
            sql += " AND p.concours_id=?"
            params.append(cid)
        sql += " ORDER BY p.horodatage DESC"
        return [dict(r) for r in self.base.tous(sql, params)]

    def declarer_resultat(self, pid: int, resultat: str, preuve: str | None = None, date_resultat: str | None = None,
                          notes: str | None = None, nom_lot: str | None = None, valeur_lot=None) -> int | None:
        """Déclare un résultat. Un gain exige une preuve (e-mail, courrier, référence...).
        Retourne l'id du lot créé en cas de gain."""
        p = self.participation(pid)
        if p is None:
            raise ErreurMetier("Participation introuvable.")
        if resultat not in ("gagne", "perdu"):
            raise ErreurMetier("Résultat invalide.")
        if resultat == "gagne" and (not preuve or len(preuve.strip()) < 5):
            raise PreuveManquante("Impossible de marquer comme gagné sans preuve (e-mail de l'organisateur, "
                                  "référence, publication officielle...).")
        if self.base.un("SELECT 1 FROM resultats WHERE participation_id=?", (pid,)):
            raise ErreurMetier("Un résultat est déjà enregistré pour cette participation.")
        d = date_depuis_iso(date_resultat) if date_resultat else aujourd_hui()
        if d is None:
            raise ErreurMetier("Date du résultat invalide.")
        c = self.concours(p["concours_id"])
        lot_id = None
        with self.base.transaction() as cx:
            cur = cx.execute("INSERT INTO resultats(participation_id, concours_id, resultat, date_resultat, preuve, notes) "
                             "VALUES (?,?,?,?,?,?)", (pid, p["concours_id"], resultat, d.isoformat(), preuve, notes))
            rid = cur.lastrowid
            cx.execute("UPDATE participations SET statut=?, modifie_le=? WHERE id=?",
                       ("gagnee" if resultat == "gagne" else "perdue", maintenant_iso(), pid))
            if resultat == "gagne":
                valeur = parse_montant(valeur_lot) if valeur_lot not in (None, "") else c.get("valeur_estimee")
                nom = (nom_lot or c.get("lot_description") or c.get("titre") or "Lot").strip()[:200]
                cur = cx.execute("INSERT INTO lots(concours_id, resultat_id, nom, valeur_commerciale, statut, cree_le, modifie_le) "
                                 "VALUES (?,?,?,?, 'a_recevoir', ?, ?)",
                                 (p["concours_id"], rid, nom, valeur, maintenant_iso(), maintenant_iso()))
                lot_id = cur.lastrowid
        self.journaliser("info", "resultat", f"Résultat déclaré : {'GAGNÉ' if resultat == 'gagne' else 'perdu'}", p["concours_id"])
        return lot_id

    # ============================================================== lots
    COLONNES_LOTS = {"nom", "valeur_commerciale", "valeur_revente", "date_reception", "etat", "frais", "statut", "notes", "concours_id",
                     "repondre_avant", "livraison", "demarches"}

    def _valider_lot(self, champs: dict):
        for k in ("valeur_commerciale", "valeur_revente", "frais"):
            if k in champs:
                try:
                    v = parse_montant(champs[k]) if champs[k] not in (None, "") else (0.0 if k == "frais" else None)
                except ValueError as e:
                    raise ErreurMetier(str(e))
                if v is not None and v < 0:
                    raise ErreurMetier("Les montants ne peuvent pas être négatifs.")
                champs[k] = v
        for k, nom in (("date_reception", "Date de réception"), ("repondre_avant", "Date limite de réponse")):
            if k in champs:
                d = date_depuis_iso(champs[k]) if champs[k] else None
                if champs[k] and d is None:
                    raise ErreurMetier(f"{nom} invalide (AAAA-MM-JJ).")
                champs[k] = d.isoformat() if d else None
        if "statut" in champs and champs["statut"] not in ("a_recevoir", "recu", "a_vendre", "en_vente", "vendu", "conserve"):
            raise ErreurMetier("Statut de lot invalide.")
        if "nom" in champs and not str(champs["nom"]).strip():
            raise ErreurMetier("Le nom du lot est obligatoire.")

    def ajouter_lot(self, nom: str, **champs) -> int:
        champs = {k: v for k, v in champs.items() if k in self.COLONNES_LOTS}
        champs["nom"] = nom
        self._valider_lot(champs)
        champs.setdefault("statut", "a_recevoir")
        champs["cree_le"] = champs["modifie_le"] = maintenant_iso()
        with self.base.transaction() as c:
            cur = c.execute(f"INSERT INTO lots({', '.join(champs)}) VALUES ({', '.join('?' * len(champs))})", tuple(champs.values()))
            return cur.lastrowid

    def modifier_lot(self, lid: int, **champs):
        champs = {k: v for k, v in champs.items() if k in self.COLONNES_LOTS}
        self._valider_lot(champs)
        if champs.get("statut") == "vendu":
            v = self.revente(lid)
            if not v or v.get("prix_vente") is None:
                raise ErreurMetier("Pour passer un lot en « vendu », enregistrez la vente (prix et frais).")
        if not champs:
            return
        champs["modifie_le"] = maintenant_iso()
        with self.base.transaction() as c:
            c.execute(f"UPDATE lots SET {', '.join(f'{k}=?' for k in champs)} WHERE id=?", (*champs.values(), lid))
        # Les frais du lot entrent dans le montant net déjà calculé
        if "frais" in champs and self.revente(lid):
            self._recalculer_revente(lid)

    def lot(self, lid: int) -> dict | None:
        return _dict(self.base.un("SELECT * FROM lots WHERE id=?", (lid,)))

    def lots(self) -> list[dict]:
        return [dict(r) for r in self.base.tous(
            """SELECT l.*, c.titre AS concours, o.nom AS organisateur, r.date_resultat, v.plateforme, v.url_annonce, v.prix_vente, v.frais_plateforme, v.autres_frais,
                      v.montant_net, v.date_vente
               FROM lots l LEFT JOIN concours c ON c.id=l.concours_id LEFT JOIN organisateurs o ON o.id=c.organisateur_id
               LEFT JOIN resultats r ON r.id=l.resultat_id LEFT JOIN reventes v ON v.lot_id=l.id
               ORDER BY l.cree_le DESC""")]

    def revente(self, lid: int) -> dict | None:
        return _dict(self.base.un("SELECT * FROM reventes WHERE lot_id=?", (lid,)))

    def enregistrer_revente(self, lid: int, prix_vente=None, frais_plateforme=0, autres_frais=0, plateforme=None,
                            url_annonce=None, date_vente=None, vendu: bool = False) -> float | None:
        lot = self.lot(lid)
        if lot is None:
            raise ErreurMetier("Lot introuvable.")
        try:
            prix = parse_montant(prix_vente) if prix_vente not in (None, "") else None
            fp = parse_montant(frais_plateforme) if frais_plateforme not in (None, "") else 0.0
            af = parse_montant(autres_frais) if autres_frais not in (None, "") else 0.0
        except ValueError as e:
            raise ErreurMetier(str(e))
        if any(v is not None and v < 0 for v in (prix, fp, af)):
            raise ErreurMetier("Les montants ne peuvent pas être négatifs.")
        if url_annonce:
            url_annonce = valider_url(url_annonce)
        if vendu and prix is None:
            raise ErreurMetier("Indique le prix de vente pour marquer le lot comme vendu.")
        dv = None
        if vendu:
            dv = date_depuis_iso(date_vente) if date_vente else aujourd_hui()
            if dv is None:
                raise ErreurMetier("Date de vente invalide.")
        net = calcul_montant_net(prix, fp, af, lot["frais"]) if prix is not None else None
        maintenant = maintenant_iso()
        with self.base.transaction() as c:
            c.execute("""INSERT INTO reventes(lot_id, plateforme, url_annonce, prix_vente, frais_plateforme, autres_frais, montant_net,
                                              date_mise_en_vente, date_vente, cree_le, modifie_le)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(lot_id) DO UPDATE SET plateforme=excluded.plateforme, url_annonce=excluded.url_annonce,
                            prix_vente=excluded.prix_vente, frais_plateforme=excluded.frais_plateforme,
                            autres_frais=excluded.autres_frais, montant_net=excluded.montant_net,
                            date_vente=excluded.date_vente, modifie_le=excluded.modifie_le""",
                      (lid, plateforme, url_annonce, prix, fp, af, net, aujourd_hui().isoformat(),
                       dv.isoformat() if dv else None, maintenant, maintenant))
            c.execute("UPDATE lots SET statut=?, modifie_le=? WHERE id=?", ("vendu" if vendu else "en_vente", maintenant, lid))
        self.journaliser("info", "revente", f"Lot « {lot['nom'][:60]} » : {'vendu' if vendu else 'mis en vente'}"
                                            + (f", net {net:.2f} €" if net is not None else ""), lot.get("concours_id"))
        return net

    def _recalculer_revente(self, lid: int):
        lot, v = self.lot(lid), self.revente(lid)
        if not v or v["prix_vente"] is None:
            return
        net = calcul_montant_net(v["prix_vente"], v["frais_plateforme"], v["autres_frais"], lot["frais"])
        with self.base.transaction() as c:
            c.execute("UPDATE reventes SET montant_net=?, modifie_le=? WHERE lot_id=?", (net, maintenant_iso(), lid))

    def bilan_lots(self) -> dict:
        """Valeur théorique (non encaissée) et sommes réellement encaissées, toujours séparées."""
        r = self.base.un("""SELECT
                COUNT(*) AS nb,
                COALESCE(SUM(l.valeur_commerciale),0) AS valeur_commerciale_totale,
                COALESCE(SUM(CASE WHEN l.statut NOT IN ('vendu','conserve') THEN COALESCE(l.valeur_revente, 0) END),0) AS valeur_revente_en_attente,
                COALESCE(SUM(CASE WHEN l.statut='vendu' AND v.date_vente IS NOT NULL THEN v.montant_net END),0) AS encaisse,
                COALESCE(SUM(CASE WHEN l.statut='vendu' THEN 1 ELSE 0 END),0) AS nb_vendus
            FROM lots l LEFT JOIN reventes v ON v.lot_id=l.id""")
        return dict(r)

    # ========================================================= tableau de bord
    def tableau_de_bord(self) -> dict:
        v = self.base.valeur
        il_y_a_7j = (datetime.now() - timedelta(days=7)).replace(microsecond=0).isoformat()
        bilan = self.bilan_lots()
        return {
            "total": v("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL", (), 0),
            "nouveaux": v("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL AND vu=0 AND statut NOT IN ('expire','termine')", (), 0),
            "nouveaux_7j": v("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL AND decouvert_le>=?", (il_y_a_7j,), 0),
            "actifs": v("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL AND statut='actif'", (), 0),
            "participations_attente": v("SELECT COUNT(*) FROM participations WHERE statut IN ('en_attente','a_verifier')", (), 0),
            "participations_effectuees": v("SELECT COUNT(*) FROM participations WHERE statut NOT IN ('annulee','echec')", (), 0),
            "a_traiter_manuellement": v("SELECT COUNT(*) FROM taches_manuelles t JOIN concours c ON c.id=t.concours_id "
                                        "WHERE t.statut='a_faire' AND c.supprime_le IS NULL", (), 0),
            "automatisables": v("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL AND categorie='automatisable' AND statut='actif'", (), 0),
            "termines": v("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL AND statut IN ('expire','termine')", (), 0),
            "lots_gagnes": bilan["nb"],
            "valeur_lots": bilan["valeur_commerciale_totale"],
            "valeur_revente_attente": bilan["valeur_revente_en_attente"],
            "encaisse": bilan["encaisse"],
        }

    def echeances_proches(self, jours: int = 7) -> list[dict]:
        a, b = aujourd_hui().isoformat(), (aujourd_hui() + timedelta(days=jours)).isoformat()
        return [dict(r) for r in self.base.tous(
            """SELECT c.id, c.titre, c.date_limite, c.score, c.categorie, c.valeur_estimee,
                      (SELECT COUNT(*) FROM participations p WHERE p.concours_id=c.id AND p.statut NOT IN ('annulee','echec')) AS nb_part
               FROM concours c WHERE c.supprime_le IS NULL AND c.statut='actif' AND c.date_limite BETWEEN ? AND ?
               ORDER BY c.date_limite, c.score DESC""", (a, b))]

    def actions_du_jour(self, limite: int = 15) -> list[dict]:
        actions = []
        for t in self.taches()[:limite]:
            actions.append({"type": "manuel", "priorite": t["priorite"], "concours_id": t["concours_id"],
                            "texte": f"[Manuel] {t['titre'][:80]} — {t['motif'][:90]}", "date_limite": t["date_limite"]})
        for p in self.participations(statut="a_verifier")[:5]:
            actions.append({"type": "verifier", "priorite": 1, "concours_id": p["concours_id"],
                            "texte": f"[À vérifier] Participation du {p['horodatage'][:10]} : {p['titre'][:80]}",
                            "date_limite": None})
        for m in self.base.tous("SELECT m.sorte, m.sujet, m.concours_id, m.repondre_avant FROM courriels m WHERE m.statut='a_traiter' "
                                "ORDER BY m.sorte<>'gain', m.recu_le DESC LIMIT 10"):
            nature = {"gain": "Gain possible", "action": "Action demandée"}.get(m["sorte"], "À regarder")
            actions.append({"type": "courriel", "priorite": 1 if m["sorte"] in ("gain", "action") else 2,
                            "concours_id": m["concours_id"], "texte": f"[E-mail] {nature} : {(m['sujet'] or '')[:80]}",
                            "date_limite": m["repondre_avant"]})
        auj = aujourd_hui().isoformat()
        for p in self.base.tous("""SELECT p.id, p.concours_id, c.titre, p.date_resultats_prevue FROM participations p
                                   JOIN concours c ON c.id=p.concours_id
                                   WHERE p.statut IN ('en_attente','confirmee') AND p.date_resultats_prevue IS NOT NULL
                                   AND p.date_resultats_prevue <= ?""", (auj,)):
            actions.append({"type": "resultat", "priorite": 2, "concours_id": p["concours_id"],
                            "texte": f"[Résultats] Vérifier si tu as gagné : {p['titre'][:80]}", "date_limite": None})
        n_auto = self.base.valeur("SELECT COUNT(*) FROM concours WHERE supprime_le IS NULL AND categorie='automatisable' AND statut='actif'", (), 0)
        if n_auto:
            actions.append({"type": "auto", "priorite": 2, "concours_id": None,
                            "texte": f"[Automatisation] {n_auto} concours autorisé(s) à traiter dans l'onglet dédié", "date_limite": None})
        actions.sort(key=lambda a: (a["priorite"], a["date_limite"] or "9999"))
        return actions[:limite + 10]

    # ====================================================== notifications
    def ajouter_notification(self, cle: str, sorte: str, titre: str, message: str = "", concours_id: int | None = None) -> bool:
        """Une même information (même clé) n'est notifiée qu'une fois."""
        return self.base.executer(
            "INSERT OR IGNORE INTO notifications(cle, sorte, titre, message, concours_id, cree_le) VALUES (?,?,?,?,?,?)",
            (cle, sorte, titre[:200], message[:500], concours_id, maintenant_iso())).rowcount > 0

    def notifications(self, limite: int = 200) -> list[dict]:
        return [dict(r) for r in self.base.tous("SELECT * FROM notifications ORDER BY cree_le DESC, id DESC LIMIT ?", (limite,))]

    def notifications_non_lues(self) -> int:
        return self.base.valeur("SELECT COUNT(*) FROM notifications WHERE lue=0", (), 0)

    def marquer_notifications_lues(self, nid: int | None = None):
        self.base.executer("UPDATE notifications SET lue=1" + (" WHERE id=?" if nid else ""), (nid,) if nid else ())

    def actualiser_notifications(self) -> list[dict]:
        """Crée les notifications utiles du moment et retourne les nouvelles."""
        nouvelles = []

        def ajouter(cle, sorte, titre, message, cid=None):
            if self.ajouter_notification(cle, sorte, titre, message, cid):
                nouvelles.append({"sorte": sorte, "titre": titre, "message": message, "concours_id": cid})

        def jour(iso):
            return "/".join(reversed(iso[:10].split("-")))
        for e in self.echeances_proches(2):
            if not e["nb_part"]:
                ajouter(f"echeance:{e['id']}:{e['date_limite']}", "echeance", f"Dernier jour : {jour(e['date_limite'])}", e["titre"], e["id"])
        for p in self.base.tous("""SELECT p.id, p.concours_id, c.titre, p.date_resultats_prevue AS d FROM participations p
                                   JOIN concours c ON c.id=p.concours_id WHERE p.statut IN ('en_attente','confirmee')
                                   AND p.date_resultats_prevue<=?""", (aujourd_hui().isoformat(),)):
            ajouter(f"resultat:{p['id']}:{p['d']}", "resultat", "Résultats à vérifier", p["titre"], p["concours_id"])
        for m in self.base.tous("SELECT id_message, sorte, sujet, concours_id, repondre_avant FROM courriels WHERE statut='a_traiter' "
                                "OR (statut='applique' AND sorte='confirmation')"):
            titre = {"gain": "Gain possible, à contrôler", "action": "Un organisateur attend une action",
                     "confirmation": "Confirmation reçue"}.get(m["sorte"], "E-mail d'un organisateur")
            delai = f" (répondre avant le {jour(m['repondre_avant'])})" if m["repondre_avant"] else ""
            ajouter(f"courriel:{m['id_message']}", m["sorte"], titre, (m["sujet"] or "") + delai, m["concours_id"])
        limite = (aujourd_hui() + timedelta(days=3)).isoformat()
        for l in self.base.tous("SELECT id, nom, concours_id, repondre_avant AS d FROM lots WHERE statut='a_recevoir' AND repondre_avant<=?",
                                (limite,)):
            ajouter(f"reclamation:{l['id']}:{l['d']}", "echeance", f"Gain à réclamer avant le {jour(l['d'])}", l["nom"], l["concours_id"])
        return nouvelles

    def participations_par_mois(self, mois: int = 6) -> list[tuple[str, int]]:
        """[(« 2026-12 », nombre)] pour les derniers mois, mois vides compris."""
        a, m, cles = aujourd_hui().year, aujourd_hui().month, []
        for _ in range(mois):
            cles.append(f"{a:04d}-{m:02d}")
            a, m = (a - 1, 12) if m == 1 else (a, m - 1)
        n = {r[0]: r[1] for r in self.base.tous("SELECT substr(horodatage,1,7), COUNT(*) FROM participations "
                                                "WHERE statut NOT IN ('annulee','echec') GROUP BY 1")}
        return [(c, n.get(c, 0)) for c in reversed(cles)]

    # ================================================ données personnelles
    def supprimer_donnees_personnelles(self) -> None:
        """Efface définitivement profil, accès, participations, gains, e-mails reconnus, journaux, exports et sauvegardes.
        Les concours trouvés et les sources restent."""
        self.arret.activer()
        try:
            with self.base.transaction() as c:
                c.execute("PRAGMA secure_delete = ON")
                for table in ("reventes", "lots", "resultats", "participations", "courriels", "notifications", "historique", "secrets",
                              "coffre_cles", "propositions_ia"):
                    c.execute(f"DELETE FROM {table}")
                c.execute("UPDATE taches_manuelles SET notes=NULL")
                c.execute("UPDATE concours SET notes=NULL, vu=0")
                c.execute("UPDATE organisateurs SET notes=NULL")
                c.execute("UPDATE conditions SET consentement_donne=0")
            self.base.cle_coffre = None
            self.base.cx().execute("VACUUM")
            self.base.cx().execute("PRAGMA wal_checkpoint(TRUNCATE)")
            for dossier, motif in ((chemins.dossier_sauvegardes(), "*.db*"), (chemins.dossier_exports(), "export_*"),
                                   (chemins.dossier_journaux(), "*.log*")):
                for f in dossier.glob(motif):
                    try:
                        shutil.rmtree(f) if f.is_dir() else f.unlink()
                    except OSError:  # journal ouvert par l'application : vidé
                        try:
                            f.write_text("", encoding="utf-8")
                        except OSError:
                            pass
        finally:
            if self.parametre("arret_urgence") != "1":
                self.arret.desactiver()

    # ============================================================= export
    TABLES_EXPORT = ("concours", "conditions", "organisateurs", "sources", "participations", "taches_manuelles",
                     "resultats", "lots", "reventes", "historique", "parametres")

    def exporter_csv(self, dossier: Path | str | None = None) -> Path:
        dossier = Path(dossier) if dossier else chemins.dossier_exports() / f"export_{datetime.now():%Y%m%d_%H%M%S}"
        dossier.mkdir(parents=True, exist_ok=True)
        for table in self.TABLES_EXPORT:
            lignes = self.base.tous(f"SELECT * FROM {table}")
            with open(dossier / f"{table}.csv", "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                if lignes:
                    w.writerow(lignes[0].keys())
                    w.writerows([tuple(r) for r in lignes])
                else:
                    cols = [r[1] for r in self.base.tous(f"PRAGMA table_info({table})")]
                    w.writerow(cols)
        self.journaliser("info", "export", f"Export CSV réalisé dans {dossier}")
        return dossier

    def exporter_json(self, fichier: Path | str | None = None) -> Path:
        fichier = Path(fichier) if fichier else chemins.dossier_exports() / f"export_{datetime.now():%Y%m%d_%H%M%S}.json"
        fichier.parent.mkdir(parents=True, exist_ok=True)
        data = {t: [dict(r) for r in self.base.tous(f"SELECT * FROM {t}")] for t in self.TABLES_EXPORT}
        data["_meta"] = {"application": "Chancelio", "exporte_le": maintenant_iso(),
                         "note": "Les secrets chiffrés (profil) ne sont pas exportés."}
        fichier.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        self.journaliser("info", "export", f"Export JSON réalisé : {fichier}")
        return fichier

    def sauvegarde_auto_si_necessaire(self) -> Path | None:
        if self.parametre("sauvegarde_auto") != "1":
            return None
        derniere = self.parametre("derniere_sauvegarde_auto") or ""
        if derniere[:10] == aujourd_hui().isoformat():
            return None
        chemin = self.base.sauvegarder()
        self.definir_parametre("derniere_sauvegarde_auto", maintenant_iso())
        self.journaliser("info", "sauvegarde", f"Sauvegarde automatique : {chemin.name}")
        return chemin
