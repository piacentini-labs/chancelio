"""Découverte et actualisation des concours.

Fonctionnement en deux phases, reprenable après interruption :
1. lecture des sources (flux RSS/Atom, pages de liste) → URL ajoutées à la
   table `file_decouverte` ;
2. traitement de la file : chaque page est téléchargée (robots.txt respecté),
   analysée et enregistrée comme concours. Les éléments non traités restent
   « en attente » et sont repris au lancement suivant.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import fiabilite, journal
from .analyse import analyser_concours, analyser_texte, empreinte_texte
from .depot import Depot, ErreurMetier
from .extraction import (FluxInvalide, analyser_flux, analyser_html, est_reseau_social, lien_participation,
                         lien_reglement, liens_de_page, texte_depuis_html)
from .ia import conserver_acceptees
from .outils import (UrlInvalide, aujourd_hui, date_depuis_iso, date_vers_iso, domaine, jours_restants, maintenant_iso,
                     normaliser_url, valider_url)
from .pdf import texte_pdf
from .reseau import (AccesRefuse, ArretDemande, ClientHTTP, ErreurConnexion, ErreurReseau, PageIntrouvable,
                     QuotaLocalAtteint, ReponseInvalide, RobotsInterdit, TropDeRequetes)

log = journal.logger("decouverte")
MAX_TENTATIVES = 3


@dataclass
class Rapport:
    nouveaux: int = 0
    deja_connus: int = 0
    mis_en_file: int = 0
    traites: int = 0
    trop_anciens: int = 0
    erreurs: list = field(default_factory=list)
    sources_ok: list = field(default_factory=list)
    sources_ko: list = field(default_factory=list)
    interrompu: bool = False

    def resume(self) -> str:
        txt = (f"{self.nouveaux} nouveau(x) concours, {self.deja_connus} déjà connu(s), "
               f"{self.traites} page(s) analysée(s)")
        if self.sources_ko:
            txt += f" — {len(self.sources_ko)} source(s) indisponible(s)"
        if self.interrompu:
            txt += " — INTERROMPU (reprise possible)"
        return txt


def _rien(*_a, **_k):
    pass


def _formulaires_utiles(infos) -> int:
    """Formulaires demandant des coordonnées ; une simple inscription à la newsletter n'en est pas un."""
    return sum(1 for f in infos.formulaires
               if sum(c.type in ("text", "email", "tel", "date", "radio", "select", "textarea") for c in f.champs) >= 2)


class Decouverte:
    def __init__(self, depot: Depot, client: ClientHTTP | None = None):
        self.depot = depot
        self.client = client or ClientHTTP(depot)

    # ============================================================ sources
    def executer(self, source_ids: list[int] | None = None, progression=_rien) -> Rapport:
        rapport = Rapport()
        sources = [s for s in self.depot.sources(actives_seulement=True) if s["type"] in ("rss", "page")]
        if source_ids:
            sources = [s for s in sources if s["id"] in source_ids]
        self.depot.journaliser("info", "decouverte", f"Découverte lancée sur {len(sources)} source(s).")
        try:
            for i, s in enumerate(sources):
                progression(f"Lecture de la source « {s['nom']} »…", i / max(1, len(sources)) * 0.3)
                self.lire_source(s, rapport)
            self.traiter_file(rapport, progression)
        except ArretDemande:
            rapport.interrompu = True
            self.depot.journaliser("avertissement", "decouverte", "Découverte interrompue par l'arrêt d'urgence.")
        self.depot.expirer_concours()
        self.depot.definir_parametre("derniere_decouverte", maintenant_iso())
        self.depot.journaliser("info", "decouverte", "Découverte terminée : " + rapport.resume())
        progression("Découverte terminée : " + rapport.resume(), 1.0)
        return rapport

    def lire_source(self, s: dict, rapport: Rapport) -> int:
        maximum = self.depot.parametre_int("max_elements_par_source", 40)
        try:
            rep = self.client.get(s["url"])
            if s["type"] == "rss":
                elements = [(e.lien, e.titre, e.resume, e.date_publication) for e in analyser_flux(rep.contenu)]
            else:
                infos = analyser_html(rep.texte, rep.url_finale)
                elements = [(u, t, "", None) for u, t in liens_de_page(infos, s.get("motif_liens"))]
        except ArretDemande:
            raise
        except (ErreurReseau, FluxInvalide, UrlInvalide) as e:
            rapport.sources_ko.append(s["nom"])
            rapport.erreurs.append(f"{s['nom']} : {e}")
            self.depot.modifier_source(s["id"], derniere_execution=maintenant_iso(), dernier_statut="erreur",
                                       derniere_erreur=str(e)[:500],
                                       nb_echecs_consecutifs=(s.get("nb_echecs_consecutifs") or 0) + 1)
            self.depot.journaliser("avertissement", "decouverte", f"Source « {s['nom']} » indisponible : {e}")
            return 0
        ajoutes = 0
        age_max = self.depot.parametre_int("age_max_annonce_jours", 120)
        for url, titre, resume, publie_le in elements[:maximum]:
            age = jours_restants(publie_le)
            if age is not None and age < -age_max:
                rapport.trop_anciens += 1  # annonce restée dans le flux bien après la fin du concours
                continue
            try:
                url = valider_url(url)
                url_n = normaliser_url(url)
            except UrlInvalide:
                continue
            if self.depot.base.un("SELECT 1 FROM concours WHERE url_normalisee=?", (url_n,)):
                rapport.deja_connus += 1
                continue
            if not s.get("analyser_pages", 1):
                # Source configurée pour ne pas ouvrir les pages : création à partir du flux.
                cid, cree = self._creer_depuis_resume(url, titre, resume, s["id"])
                rapport.nouveaux += int(cree)
                continue
            with self.depot.base.transaction() as c:
                cur = c.execute("INSERT OR IGNORE INTO file_decouverte(url, url_normalisee, source_id, titre_indicatif, resume, publie_le, ajoute_le) "
                                "VALUES (?,?,?,?,?,?,?)", (url, url_n, s["id"], (titre or "")[:300], (resume or "")[:2000],
                                                           (publie_le or "")[:10] or None, maintenant_iso()))
                ajoutes += cur.rowcount
        rapport.mis_en_file += ajoutes
        rapport.sources_ok.append(s["nom"])
        self.depot.modifier_source(s["id"], derniere_execution=maintenant_iso(), dernier_statut=f"ok ({len(elements)} éléments)",
                                   derniere_erreur=None, nb_echecs_consecutifs=0)
        return ajoutes

    def elements_en_attente(self) -> int:
        return self.depot.base.valeur("SELECT COUNT(*) FROM file_decouverte WHERE statut='en_attente' "
                                      "OR (statut='erreur' AND tentatives<?)", (MAX_TENTATIVES,), 0)

    def traiter_file(self, rapport: Rapport | None = None, progression=_rien) -> Rapport:
        rapport = rapport or Rapport()
        lignes = self.depot.base.tous("SELECT * FROM file_decouverte WHERE statut='en_attente' OR (statut='erreur' AND tentatives<?) "
                                      "ORDER BY id", (MAX_TENTATIVES,))
        sites_en_pause: set[str] = set()
        for i, l in enumerate(lignes):
            if self.depot.arret.actif:
                raise ArretDemande("Arrêt d'urgence")
            site = domaine(l["url"])
            if site in sites_en_pause:
                continue
            progression(f"Analyse {i + 1}/{len(lignes)} : {l['titre_indicatif'] or l['url']}"[:150],
                        0.3 + 0.7 * i / max(1, len(lignes)))
            statut, erreur = "traite", None
            try:
                cid, cree = self.analyser_et_creer(l["url"], l["source_id"], l["titre_indicatif"], l["resume"],
                                                   l["publie_le"])
                rapport.nouveaux += int(cree)
                rapport.deja_connus += int(not cree)
                rapport.traites += 1
            except ArretDemande:
                raise
            except (TropDeRequetes, QuotaLocalAtteint) as e:
                sites_en_pause.add(site)
                statut, erreur = "en_attente", str(e)  # repris plus tard, sans compter d'échec
            except ErreurConnexion as e:
                statut, erreur = "erreur", str(e)
            except (PageIntrouvable, ReponseInvalide, UrlInvalide) as e:
                statut, erreur = "ignore", str(e)
            except Exception as e:  # erreur inattendue : on journalise et on continue
                log.exception("Erreur inattendue sur %s", l["url"])
                statut, erreur = "erreur", f"Erreur inattendue : {e}"
            if erreur:
                rapport.erreurs.append(f"{site} : {erreur}")
            with self.depot.base.transaction() as c:
                c.execute("UPDATE file_decouverte SET statut=?, derniere_erreur=?, tentatives=tentatives+?, traite_le=? WHERE id=?",
                          (statut, erreur, 0 if statut == "en_attente" else 1, maintenant_iso(), l["id"]))
        return rapport

    # ===================================================== import manuel
    def ajouter_url(self, url: str, analyser: bool = True, titre: str | None = None) -> tuple[int, bool, str]:
        """Ajout manuel d'une URL. Le concours est toujours enregistré, même si la page est inaccessible."""
        url = valider_url(url)
        existant = self.depot.trouver_par_url(url)
        if existant:
            msg = "Ce concours est déjà enregistré" + (" (dans la corbeille)" if existant["supprime_le"] else "") + "."
            return existant["id"], False, msg
        source = self.depot.source_par_type("manuel")
        if not analyser:
            cid, cree = self.depot.ajouter_concours({"url": url, "titre": titre}, source["id"])
            return cid, cree, "Concours ajouté sans analyse."
        try:
            cid, cree = self.analyser_et_creer(url, source["id"], titre, None)
            return cid, cree, "Concours ajouté et analysé."
        except ArretDemande:
            raise
        except ErreurReseau as e:
            cid, cree = self._creer_depuis_resume(url, titre, None, source["id"], erreur=e)
            return cid, cree, f"Concours ajouté, mais la page n'a pas pu être analysée : {e}"

    def importer_fichier(self, chemin: str | Path) -> tuple[int, int, list[str]]:
        """Importe une liste d'URL (TXT : une par ligne ; CSV : colonne « url » ou première colonne http).
        Les URL sont mises en file ; retourne (ajoutées, déjà connues, lignes invalides)."""
        chemin = Path(chemin)
        brut = chemin.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                texte = brut.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        urls: list[tuple[str, str]] = []
        if chemin.suffix.lower() == ".csv":
            echantillon = texte[:2000]
            try:
                dialecte = csv.Sniffer().sniff(echantillon, delimiters=";,\t")
            except csv.Error:
                dialecte = csv.excel
            lecteur = csv.reader(io.StringIO(texte), dialecte)
            lignes = list(lecteur)
            if not lignes:
                return 0, 0, []
            entete = [h.strip().lower() for h in lignes[0]]
            idx_url = next((i for i, h in enumerate(entete) if h in ("url", "lien", "adresse", "link")), None)
            idx_titre = next((i for i, h in enumerate(entete) if h in ("titre", "title", "nom")), None)
            debut = 1 if idx_url is not None else 0
            for ligne in lignes[debut:]:
                if not ligne:
                    continue
                if idx_url is not None and idx_url < len(ligne):
                    u = ligne[idx_url]
                else:
                    u = next((x for x in ligne if re.match(r"\s*https?://", x)), ligne[0])
                t = ligne[idx_titre] if idx_titre is not None and idx_titre < len(ligne) else ""
                urls.append((u.strip(), t.strip()))
        else:
            for ligne in texte.splitlines():
                ligne = ligne.strip()
                if ligne and not ligne.startswith("#"):
                    urls.append((ligne, ""))
        source = self.depot.source_par_type("import")
        ajoutees, connues, invalides = 0, 0, []
        for u, t in urls:
            try:
                u = valider_url(u)
                n = normaliser_url(u)
            except UrlInvalide:
                invalides.append(u[:100])
                continue
            if self.depot.base.un("SELECT 1 FROM concours WHERE url_normalisee=?", (n,)):
                connues += 1
                continue
            with self.depot.base.transaction() as c:
                cur = c.execute("INSERT OR IGNORE INTO file_decouverte(url, url_normalisee, source_id, titre_indicatif, ajoute_le) "
                                "VALUES (?,?,?,?,?)", (u, n, source["id"], t[:300], maintenant_iso()))
                if cur.rowcount:
                    ajoutees += 1
                else:
                    c.execute("UPDATE file_decouverte SET statut='en_attente', tentatives=0 WHERE url_normalisee=? "
                              "AND statut IN ('erreur','ignore')", (n,))
                    connues += 1
        self.depot.journaliser("info", "import", f"Import de {chemin.name} : {ajoutees} URL en file, {connues} déjà connue(s), "
                                                 f"{len(invalides)} invalide(s).")
        return ajoutees, connues, invalides

    # ======================================================== analyse
    def _telecharger_page(self, url: str):
        rep = self.client.get(url, accepter=("html", "xml", "text"))
        return rep, analyser_html(rep.texte, rep.url_finale)

    def _lire_reglement(self, url: str) -> str:
        rep = self.client.get(url, accepter=("html", "text", "pdf"))
        if "pdf" in rep.type_contenu.lower() or rep.contenu[:5] == b"%PDF-":
            return texte_pdf(rep.contenu)
        infos = analyser_html(rep.texte, rep.url_finale)
        return infos.texte_analyse

    def _collecter(self, url: str, titre_indicatif: str | None, resume: str | None,
                   source: dict | None = None, publie_le: str | None = None) -> tuple[dict, dict]:
        """Télécharge la page (et le lien de participation / le règlement) puis construit les données."""
        _, infos = self._telecharger_page(url)
        publie_le = publie_le or infos.publie_le
        # Les dates sans année se lisent par rapport à la publication, pas à aujourd'hui.
        ref = date_depuis_iso(publie_le)
        textes = [infos.texte_analyse]
        captcha = infos.captcha
        nb_form = _formulaires_utiles(infos)
        url_part = lien_participation(infos)
        social = est_reseau_social(url_part)
        robots_part = False
        infos_part = None
        if url_part:
            nb_form = 0  # les formulaires du site relais (recherche, newsletter) ne comptent pas
        if url_part and not social:
            try:
                rep_part, infos_part = self._telecharger_page(url_part)
                url_part = rep_part.url_finale
                social = est_reseau_social(url_part)
                if social:
                    infos_part = None  # page de connexion du réseau : rien à lire
                else:
                    textes.append(infos_part.texte_analyse)
                    captcha = captcha or infos_part.captcha
                    nb_form += _formulaires_utiles(infos_part)
                    if any(c.type == "password" for f in infos_part.formulaires for c in f.champs):
                        textes.append("connectez-vous")
            except RobotsInterdit as e:
                url_part = e.url_finale or url_part
                social = est_reseau_social(url_part)
                robots_part = not social
            except ArretDemande:
                raise
            except ErreurReseau as e:
                log.info("Page de participation non analysée (%s) : %s", domaine(url_part), e)
        relais = bool(url_part)
        url_regl = lien_reglement(infos_part) if infos_part else None
        url_regl = url_regl or lien_reglement(infos, relais=relais)
        texte_regl = ""
        if url_regl:
            try:
                texte_regl = self._lire_reglement(url_regl)
            except ArretDemande:
                raise
            except ErreurReseau as e:
                log.info("Règlement non lu (%s) : %s", domaine(url_regl), e)
        if resume:
            textes.append(resume)
        texte_page = "\n".join(t for t in textes if t)
        titre = infos.meilleur_titre or titre_indicatif or ""
        a = analyser_concours(texte_page, titre, texte_regl, captcha_html=captcha, nb_formulaires=nb_form, ref=ref)
        if social:
            a.reseau_social, a.mode_participation = True, "reseau_social"
        justifs = a.justifications
        if a.eligible_belgique == "inconnu" and source and source.get("pays") == "Belgique":
            justifs["eligible_belgique"] = fiabilite.justification(
                "inconnu", "probable", f"Source consacrée aux concours belges : {source['nom']}", "source")

        # L'organisateur n'est jamais le site relais.
        fiche = fiabilite.lire_fiche(texte_page, ref)
        organisateur = (fiche.get("organisateur") or fiabilite.trouver_organisateur(texte_page, url_part)
                        or fiabilite.trouver_organisateur(texte_regl))
        if not organisateur:
            if infos_part:
                organisateur = infos_part.site or domaine(url_part)
            elif url_part and not social:
                organisateur = None if domaine(url_part) == domaine(url) else domaine(url_part)
            elif not url_part:
                organisateur = infos.site or domaine(url)
        if not organisateur:
            a.alertes.append("organisateur_inconnu")
        if not texte_regl:
            a.alertes.append("sans_reglement")
        age = jours_restants(publie_le)
        if a.date_limite is None and age is not None and age < -self.depot.parametre_int("age_max_annonce_jours", 120):
            a.alertes.append("ancien")
        donnees = {
            "url": url, "titre": titre or titre_indicatif, "organisateur": organisateur,
            "url_participation": url_part, "publie_le": publie_le,
            "date_limite": date_vers_iso(a.date_limite), "lot_description": a.titre_lot or (titre_indicatif or None),
            "lot_type": a.lot_type, "valeur_estimee": a.valeur, "valeur_verifiable": int(a.valeur_verifiable),
            "nb_lots": a.nb_lots, "gratuit": a.gratuit, "eligible_belgique": a.eligible_belgique,
            "mode_participation": a.mode_participation, "duree_estimee_min": a.duree_estimee_min,
            "nb_participations_autorisees": a.nb_participations, "periode_participation": a.periode,
            "derniere_verification": maintenant_iso(),
        }
        if a.date_limite is None and a.lot_type == "billets/sorties" and fiabilite.evenement_passe(
                titre, textes[0], ref, aujourd_hui()):
            a.termine = True
            a.alertes.append("evenement_passe")
        if a.termine:
            donnees["statut"] = "termine"
        conditions = {
            "texte": (texte_regl or texte_page)[:20000], "url_reglement": url_regl,
            "empreinte": empreinte_texte(texte_regl or textes[0]), "analyse_le": maintenant_iso(),
            "automatisation": a.automatisation, "achat_obligatoire": a.achat_obligatoire,
            "consentement_requis": a.consentement_requis, "captcha": a.captcha,
            "question_creative": a.question_creative, "question_subsidiaire": a.question_subsidiaire,
            "question_culture": a.question_culture, "reseau_social": a.reseau_social,
            "robots_interdit": robots_part, "compte_requis": a.compte_requis, "age_minimum": a.age_minimum,
            "pays_mentionnes": a.pays, "extraits": a.extraits, "justifications": justifs, "alertes": a.alertes,
        }
        return donnees, conditions

    def analyser_et_creer(self, url: str, source_id: int | None, titre_indicatif: str | None,
                          resume: str | None, publie_le: str | None = None) -> tuple[int, bool]:
        existant = self.depot.trouver_par_url(url)
        if existant:
            return existant["id"], False
        source = self.depot.source(source_id) if source_id else None
        try:
            donnees, conditions = self._collecter(url, titre_indicatif, resume, source, publie_le)
        except RobotsInterdit as e:
            return self._creer_depuis_resume(url, titre_indicatif, resume, source_id, erreur=e, robots=True)
        except AccesRefuse as e:
            return self._creer_depuis_resume(url, titre_indicatif, resume, source_id, erreur=e)
        # Le même concours est souvent annoncé par plusieurs sites : un seul enregistrement.
        if donnees["url_participation"]:
            jumeau = self.depot.trouver_par_participation(donnees["url_participation"])
            if jumeau:
                return jumeau["id"], False
        return self.depot.ajouter_concours(donnees, source_id, conditions)

    def _creer_depuis_resume(self, url, titre, resume, source_id, erreur=None, robots=False) -> tuple[int, bool]:
        """Enregistre un concours sans avoir pu lire sa page (il ira dans l'onglet manuel)."""
        texte = texte_depuis_html(resume or "")
        a = analyser_texte(texte, titre or "")
        donnees = {"url": url, "titre": titre, "organisateur": domaine(url),
                   "date_limite": date_vers_iso(a.date_limite), "lot_description": a.titre_lot or titre,
                   "lot_type": a.lot_type, "valeur_estimee": a.valeur, "valeur_verifiable": int(a.valeur_verifiable),
                   "gratuit": a.gratuit, "eligible_belgique": a.eligible_belgique,
                   "mode_participation": a.mode_participation, "duree_estimee_min": a.duree_estimee_min,
                   "derniere_erreur": str(erreur)[:500] if erreur else None}
        motifs = []
        if robots:
            motifs.append("robots_interdit")
        elif erreur is not None:
            motifs.append("page_inaccessible")
        conditions = {"texte": texte[:5000], "automatisation": a.automatisation, "robots_interdit": robots,
                      "motifs_supplementaires": motifs, "extraits": a.extraits, "analyse_le": maintenant_iso(),
                      "achat_obligatoire": a.achat_obligatoire, "captcha": a.captcha,
                      "question_creative": a.question_creative, "reseau_social": a.reseau_social}
        return self.depot.ajouter_concours(donnees, source_id, conditions)

    # ===================================================== actualisation
    def actualiser(self, cid: int) -> str:
        """Revisite la page d'un concours connu. Distingue : page inaccessible (erreur HTTP),
        réseau indisponible (rien n'est modifié) et concours terminé (annoncé sur la page)."""
        c = self.depot.concours(cid)
        if c is None:
            raise ErreurMetier("Concours introuvable.")
        cond = self.depot.conditions(cid)
        try:
            donnees, nouvelles = self._collecter(c["url"], c["titre"], None,
                                                 self.depot.source(c["source_id"]) if c.get("source_id") else None,
                                                 c.get("publie_le"))
        except ArretDemande:
            raise
        except ErreurConnexion as e:
            self.depot.modifier_concours(cid, {"derniere_erreur": f"Réseau : {e}"}, recalculer=False)
            return f"Réseau indisponible, rien n'a été modifié : {e}"
        except (TropDeRequetes, QuotaLocalAtteint) as e:
            return f"Actualisation reportée : {e}"
        except RobotsInterdit as e:
            self.depot.enregistrer_conditions(cid, {"robots_interdit": 1})
            return str(e)
        except (PageIntrouvable, AccesRefuse, ReponseInvalide) as e:
            echecs = (c["nb_echecs_acces"] or 0) + 1
            self.depot.modifier_concours(cid, {"statut": "inaccessible" if c["statut"] == "actif" else c["statut"],
                                               "nb_echecs_acces": echecs, "derniere_erreur": str(e)[:500],
                                               "derniere_verification": maintenant_iso()})
            self.depot.ajouter_motif(cid, "page_inaccessible")
            self.depot.journaliser("avertissement", "actualisation", f"Page inaccessible : {e}", cid)
            return f"Page inaccessible : {e}"

        changements = []
        maj = {"derniere_verification": maintenant_iso(), "nb_echecs_acces": 0, "derniere_erreur": None}
        if c["statut"] == "inaccessible":
            maj["statut"] = "actif"
            self.depot.retirer_motif(cid, "page_inaccessible")
        if donnees.get("statut") == "termine" and c["statut"] != "termine":
            maj["statut"] = "termine"
            changements.append("la page annonce que le concours est terminé")
        if donnees.get("date_limite") and donnees["date_limite"] != c["date_limite"]:
            changements.append(f"date limite {c['date_limite'] or 'inconnue'} → {donnees['date_limite']}")
            maj["date_limite"] = donnees["date_limite"]
        for cle in ("lot_description", "valeur_estimee", "url_participation", "nb_lots"):
            if not c.get(cle) and donnees.get(cle):
                maj[cle] = donnees[cle]
                if cle == "valeur_estimee":
                    maj["valeur_verifiable"] = donnees.get("valeur_verifiable", 0)
        if not cond.get("verifie_par_utilisateur"):
            for cle in ("gratuit", "eligible_belgique", "mode_participation"):
                if donnees.get(cle) and donnees[cle] != "inconnu":
                    maj[cle] = donnees[cle]
        self.depot.modifier_concours(cid, maj, recalculer=False)

        ancienne = cond.get("empreinte")
        if ancienne and nouvelles["empreinte"] != ancienne:
            changements.append("règlement / conditions modifiés")
            if cond.get("verifie_par_utilisateur"):
                self.depot.enregistrer_conditions(cid, {"verifie_par_utilisateur": 0}, recalculer=False)
                self.depot.ajouter_motif(cid, "reglement_modifie")
        if cond.get("verifie_par_utilisateur") and not (ancienne and nouvelles["empreinte"] != ancienne):
            # règlement vérifié et inchangé : on ne remplace pas les choix de l'utilisateur
            nouvelles = {k: nouvelles[k] for k in ("empreinte", "analyse_le", "captcha") if k in nouvelles}
            nouvelles["captcha"] = int(nouvelles.get("captcha") or cond.get("captcha") or 0)
        else:
            conserver_acceptees(cond, nouvelles)
        self.depot.enregistrer_conditions(cid, nouvelles)
        if changements:
            self.depot.journaliser("avertissement", "actualisation", "Changements : " + " ; ".join(changements), cid)
            return "Changements détectés : " + " ; ".join(changements)
        return "Aucun changement détecté."

    def actualiser_tous(self, heures_min: int = 24, limite: int = 30, progression=_rien) -> list[tuple[int, str]]:
        from datetime import datetime, timedelta
        seuil = (datetime.now() - timedelta(hours=heures_min)).replace(microsecond=0).isoformat()
        lignes = self.depot.base.tous(
            "SELECT id, titre FROM concours WHERE supprime_le IS NULL AND statut IN ('actif','inaccessible') "
            "AND (derniere_verification IS NULL OR derniere_verification < ?) ORDER BY score DESC LIMIT ?", (seuil, limite))
        res = []
        for i, l in enumerate(lignes):
            if self.depot.arret.actif:
                break
            progression(f"Actualisation {i + 1}/{len(lignes)} : {l['titre'][:80]}", i / max(1, len(lignes)))
            try:
                res.append((l["id"], self.actualiser(l["id"])))
            except ArretDemande:
                break
            except Exception as e:
                log.exception("Actualisation impossible")
                res.append((l["id"], f"Erreur : {e}"))
        return res
