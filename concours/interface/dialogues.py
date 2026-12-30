"""Fenêtres de saisie : fiche concours, participation, résultat, lot, vente, profil, source."""
from __future__ import annotations

import json
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..analyse import LIBELLES_MOTIFS, TYPES_LOTS
from ..classement import detail_vers_texte, niveau_confiance, probabilite_texte
from .. import courriels, ia
from ..coffre import LONGUEUR_MINI, CoffreSecrets, protection_systeme_disponible
from ..comptes import CompteGoogle
from ..depot import Depot, ErreurMetier, calcul_montant_net
from ..outils import date_depuis_iso, format_date_fr, parse_date_fr, parse_montant
from ..participation_auto import CHAMPS_PROFIL, Profil
from ..secrets_locaux import ErreurSecret
from .composants import (COULEURS, POLICE_GRAS, Dialogue, Formulaire, Tableau, cle_depuis_libelle, euros, libelle,
                         ouvrir_url)

OUI_NON = ["Oui", "Non", "Inconnu"]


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


class FicheConcours(Dialogue):
    def __init__(self, parent, depot: Depot, cid: int | None = None):
        super().__init__(parent, "Fiche du concours" if cid else "Nouveau concours", largeur=900, hauteur=680)
        self.depot, self.cid = depot, cid
        c = depot.concours(cid) if cid else {}
        k = depot.conditions(cid) if cid else {}
        self.c, self.k = c or {}, k or {}
        if cid:
            depot.marquer_vu(cid)
        onglets = ttk.Notebook(self.corps)
        onglets.pack(fill="both", expand=True)

        # --- Informations
        f1 = ttk.Frame(onglets, padding=10)
        onglets.add(f1, text="Concours")
        self.form = Formulaire(f1, [
            {"cle": "titre", "libelle": "Titre *", "valeur": c.get("titre"), "largeur": 60},
            {"cle": "url", "libelle": "URL du concours *", "valeur": c.get("url"), "largeur": 60},
            {"cle": "url_participation", "libelle": "URL de participation", "valeur": c.get("url_participation"), "largeur": 60},
            {"cle": "organisateur", "libelle": "Organisateur", "valeur": c.get("organisateur")},
            {"cle": "lot_description", "libelle": "Lot annoncé", "valeur": c.get("lot_description"), "largeur": 60},
            {"cle": "lot_type", "libelle": "Type de lot", "type": "liste", "options": list(TYPES_LOTS) + ["autre"],
             "valeur": c.get("lot_type") or "autre"},
            {"cle": "valeur_estimee", "libelle": "Valeur estimée (€)", "valeur": montant_affiche(c.get("valeur_estimee"))},
            {"cle": "valeur_verifiable", "libelle": "Valeur vérifiable", "type": "case", "valeur": c.get("valeur_verifiable"),
             "texte_case": "Valeur annoncée par l'organisateur ou prix public vérifié"},
            {"cle": "date_limite", "libelle": "Date limite (JJ/MM/AAAA)", "valeur": format_date_fr(c.get("date_limite"))},
            {"cle": "date_resultats", "libelle": "Date des résultats", "valeur": format_date_fr(c.get("date_resultats"))},
            {"cle": "gratuit", "libelle": "Gratuit", "type": "liste", "options": OUI_NON, "valeur": libelle("tri", c.get("gratuit") or "inconnu")},
            {"cle": "eligible_belgique", "libelle": "Ouvert aux résidents belges", "type": "liste", "options": OUI_NON,
             "valeur": libelle("tri", c.get("eligible_belgique") or "inconnu")},
            {"cle": "mode_participation", "libelle": "Mode de participation", "type": "liste",
             "options": list(libelle("mode", m) for m in ("formulaire", "reseau_social", "email", "sms", "courrier", "inconnu")),
             "valeur": libelle("mode", c.get("mode_participation") or "inconnu")},
            {"cle": "duree_estimee_min", "libelle": "Temps estimé (minutes)", "valeur": c.get("duree_estimee_min")},
            {"cle": "nb_participations_autorisees", "libelle": "Participations autorisées", "valeur": c.get("nb_participations_autorisees") or 1},
            {"cle": "periode_participation", "libelle": "… par période", "type": "liste",
             "options": [libelle("periode", p) for p in ("total", "jour", "semaine")],
             "valeur": libelle("periode", c.get("periode_participation") or "total")},
            {"cle": "nb_lots", "libelle": "Nombre de lots", "valeur": c.get("nb_lots")},
            {"cle": "nb_participants_connu", "libelle": "Nombre de participants (si publié)", "valeur": c.get("nb_participants_connu")},
            {"cle": "motif_confirmation", "libelle": "Texte de confirmation attendu", "valeur": c.get("motif_confirmation")},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "valeur": c.get("notes"), "hauteur": 3},
        ], colonnes=2)
        self.form.pack(fill="both", expand=True)

        # --- Règlement et conditions
        f2 = ttk.Frame(onglets, padding=10)
        onglets.add(f2, text="Règlement et conditions")
        avert = ttk.Label(f2, wraplength=820, foreground=COULEURS["orange"], font=POLICE_GRAS,
                          text="Choisissez « Autorisée (explicitement) » UNIQUEMENT si le règlement autorise noir sur blanc "
                               "la participation automatisée. Dans le doute, laissez « Inconnue » : le concours restera "
                               "dans l'onglet manuel.")
        avert.pack(fill="x", pady=(0, 8))
        self.form_k = Formulaire(f2, [
            {"cle": "url_reglement", "libelle": "URL du règlement", "valeur": k.get("url_reglement"), "largeur": 60},
            {"cle": "verifie_par_utilisateur", "libelle": "Vérification", "type": "case", "valeur": k.get("verifie_par_utilisateur"),
             "texte_case": "J'ai lu le règlement et vérifié gratuité, pays, date limite et nombre de participations"},
            {"cle": "automatisation", "libelle": "Automatisation", "type": "liste",
             "options": [libelle("automatisation", a) for a in ("inconnue", "interdite", "ambigue", "autorisee")],
             "valeur": libelle("automatisation", k.get("automatisation") or "inconnue")},
            {"cle": "methode_autorisee", "libelle": "Méthode automatisée autorisée", "type": "liste",
             "options": ["Aucune", "Formulaire web (envoi HTTP)"],
             "valeur": "Formulaire web (envoi HTTP)" if k.get("methode_autorisee") == "formulaire_http" else "Aucune"},
            {"cle": "consentement_requis", "libelle": "Consentement requis", "type": "case", "valeur": k.get("consentement_requis"),
             "texte_case": "Le formulaire demande d'accepter le règlement / un traitement de données"},
            {"cle": "consentement_donne", "libelle": "Mon consentement", "type": "case", "valeur": k.get("consentement_donne"),
             "texte_case": "J'accepte le règlement de CE concours (jamais les offres commerciales)"},
            {"cle": "achat_obligatoire", "libelle": "Achat obligatoire", "type": "case", "valeur": k.get("achat_obligatoire")},
            {"cle": "captcha", "libelle": "Captcha", "type": "case", "valeur": k.get("captcha")},
            {"cle": "question_creative", "libelle": "Réponse créative", "type": "case", "valeur": k.get("question_creative")},
            {"cle": "question_culture", "libelle": "Question de culture", "type": "case", "valeur": k.get("question_culture")},
            {"cle": "question_subsidiaire", "libelle": "Question subsidiaire", "type": "case", "valeur": k.get("question_subsidiaire")},
            {"cle": "reseau_social", "libelle": "Via réseau social", "type": "case", "valeur": k.get("reseau_social")},
            {"cle": "compte_requis", "libelle": "Compte requis", "type": "case", "valeur": k.get("compte_requis")},
            {"cle": "robots_interdit", "libelle": "Robots interdits (robots.txt)", "type": "case", "valeur": k.get("robots_interdit")},
            {"cle": "age_minimum", "libelle": "Âge minimum", "valeur": k.get("age_minimum")},
        ], colonnes=2)
        self.form_k.pack(fill="x")
        motifs = k.get("motifs_supplementaires") or []
        cadre_m = ttk.Frame(f2)
        cadre_m.pack(fill="x", pady=6)
        self.var_motifs = tk.BooleanVar(value=False)
        if motifs:
            ttk.Label(cadre_m, text="Motifs ajoutés automatiquement : " + " ; ".join(LIBELLES_MOTIFS.get(m, m) for m in motifs),
                      wraplength=820).pack(anchor="w")
            ttk.Checkbutton(cadre_m, variable=self.var_motifs,
                            text="Effacer ces motifs (je les ai vérifiés)").pack(anchor="w")
        extraits = []
        try:
            extraits = json.loads(k.get("extraits") or "[]")
        except (TypeError, ValueError):
            pass
        ttk.Label(f2, text="Extraits relevés par l'analyse automatique :", font=POLICE_GRAS).pack(anchor="w", pady=(6, 2))
        zone = tk.Text(f2, height=7, wrap="word", relief="solid", borderwidth=1)
        zone.insert("1.0", "\n".join(f"• {e}" for e in extraits) or "Aucun extrait particulier.")
        if k.get("pays_mentionnes"):
            zone.insert("end", f"\n• Pays mentionnés : {', '.join(json.loads(k['pays_mentionnes']))}")
        zone.configure(state="disabled")
        zone.pack(fill="both", expand=True)

        # --- Score
        if cid:
            f3 = ttk.Frame(onglets, padding=10)
            onglets.add(f3, text="Score et probabilité")
            ttk.Label(f3, text=f"Score d'intérêt : {c.get('score', 0):.0f} / 100", font=("Segoe UI", 13, "bold")).pack(anchor="w")
            ttk.Label(f3, text=detail_vers_texte(c.get("score_detail")), wraplength=820).pack(anchor="w", pady=4)
            ttk.Label(f3, text="Le score mesure l'intérêt du concours, PAS vos chances de gagner.",
                      style="Doux.TLabel").pack(anchor="w")
            ttk.Label(f3, text=f"Probabilité de gain : {probabilite_texte(c)}", font=POLICE_GRAS).pack(anchor="w", pady=(10, 2))
            ttk.Label(f3, text=f"Confiance dans les informations : {niveau_confiance(c, k, c.get('fiabilite_source'))}").pack(anchor="w")
            ttk.Label(f3, text=f"Catégorie : {libelle('categorie', c.get('categorie'))} — Statut : {libelle('statut', c.get('statut'))}").pack(anchor="w", pady=(10, 0))
            ttk.Label(f3, text=f"Source : {c.get('source') or '—'} — découvert le {(c.get('decouvert_le') or '')[:10]}"
                               f" — dernière vérification : {(c.get('derniere_verification') or 'jamais')[:16]}").pack(anchor="w")
            if c.get("derniere_erreur"):
                ttk.Label(f3, text=f"Dernière erreur : {c['derniere_erreur']}", foreground=COULEURS["rouge"],
                          wraplength=820).pack(anchor="w", pady=4)

    def valider(self):
        v, k = self.form.valeurs(), self.form_k.valeurs()
        if not v["titre"]:
            raise ErreurMetier("Le titre est obligatoire.")
        if not v["url"]:
            raise ErreurMetier("L'URL est obligatoire.")
        champs = {
            "titre": v["titre"], "url": v["url"], "url_participation": v["url_participation"] or None,
            "lot_description": v["lot_description"] or None, "lot_type": v["lot_type"] or "autre",
            "valeur_estimee": v["valeur_estimee"] or None, "valeur_verifiable": int(v["valeur_verifiable"]),
            "date_limite": date_saisie(v["date_limite"]), "date_resultats": date_saisie(v["date_resultats"]),
            "gratuit": cle_depuis_libelle("tri", v["gratuit"]), "eligible_belgique": cle_depuis_libelle("tri", v["eligible_belgique"]),
            "mode_participation": cle_depuis_libelle("mode", v["mode_participation"]),
            "duree_estimee_min": entier_saisie(v["duree_estimee_min"], "Temps estimé", 0),
            "nb_participations_autorisees": entier_saisie(v["nb_participations_autorisees"], "Participations autorisées", 1) or 1,
            "periode_participation": cle_depuis_libelle("periode", v["periode_participation"]),
            "nb_lots": entier_saisie(v["nb_lots"], "Nombre de lots", 0),
            "nb_participants_connu": entier_saisie(v["nb_participants_connu"], "Nombre de participants", 0),
            "motif_confirmation": v["motif_confirmation"] or None, "notes": v["notes"] or None,
        }
        auto = cle_depuis_libelle("automatisation", k["automatisation"])
        methode = "formulaire_http" if k["methode_autorisee"].startswith("Formulaire") else None
        if auto == "autorisee" and not k["verifie_par_utilisateur"]:
            raise ErreurMetier("Cochez « J'ai lu le règlement » avant d'indiquer que l'automatisation est autorisée.")
        if methode and auto != "autorisee":
            methode = None
        conditions = {
            "url_reglement": k["url_reglement"] or None, "verifie_par_utilisateur": int(k["verifie_par_utilisateur"]),
            "automatisation": auto, "methode_autorisee": methode,
            "consentement_requis": int(k["consentement_requis"]), "consentement_donne": int(k["consentement_donne"]),
            "achat_obligatoire": int(k["achat_obligatoire"]), "captcha": int(k["captcha"]),
            "question_creative": int(k["question_creative"]), "question_culture": int(k["question_culture"]),
            "question_subsidiaire": int(k["question_subsidiaire"]), "reseau_social": int(k["reseau_social"]),
            "compte_requis": int(k["compte_requis"]), "robots_interdit": int(k["robots_interdit"]),
            "age_minimum": entier_saisie(k["age_minimum"], "Âge minimum", 0),
        }
        if self.var_motifs.get():
            conditions["motifs_supplementaires"] = []
        if self.cid:
            self.depot.modifier_concours(self.cid, champs, organisateur=v["organisateur"] or None, recalculer=False)
            self.depot.enregistrer_conditions(self.cid, conditions)
            return self.cid
        donnees = dict(champs, organisateur=v["organisateur"] or None)
        cid, cree = self.depot.ajouter_concours(donnees, self.depot.source_par_type("manuel")["id"], conditions)
        if not cree:
            raise ErreurMetier(f"Ce concours existe déjà (n°{cid}).")
        return cid


class DialogueParticipation(Dialogue):
    def __init__(self, parent, depot: Depot, cid: int, pid: int | None = None):
        super().__init__(parent, "Modifier la participation" if pid else "Enregistrer une participation", largeur=640)
        self.depot, self.cid, self.pid = depot, cid, pid
        c = depot.concours(cid)
        p = depot.participation(pid) if pid else {}
        ttk.Label(self.corps, text=c["titre"], font=POLICE_GRAS, wraplength=600).pack(anchor="w")
        n = depot.compter_participations(cid, _periode(c))
        ttk.Label(self.corps, style="Doux.TLabel",
                  text=f"Participations autorisées : {c['nb_participations_autorisees']} {libelle('periode', c['periode_participation'])}"
                       f" — déjà enregistrées pour la période en cours : {n}").pack(anchor="w", pady=(2, 8))
        statuts = ["en_attente", "confirmee", "a_verifier"] + (["annulee", "echec"] if pid else [])
        self.form = Formulaire(self.corps, [
            {"cle": "statut", "libelle": "Statut", "type": "liste", "options": [libelle("participation", s) for s in statuts],
             "valeur": libelle("participation", p.get("statut") or "en_attente")},
            {"cle": "confirmation_recue", "libelle": "Confirmation", "type": "case", "valeur": p.get("confirmation_recue"),
             "texte_case": "J'ai reçu une confirmation (e-mail ou page)"},
            {"cle": "reference", "libelle": "Référence de confirmation", "valeur": p.get("reference_confirmation")},
            {"cle": "date_resultats", "libelle": "Publication des résultats", "valeur": format_date_fr(p.get("date_resultats_prevue") or c.get("date_resultats"))},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "valeur": p.get("notes"), "hauteur": 3},
        ])
        self.form.pack(fill="x")

    def valider(self):
        v = self.form.valeurs()
        statut = cle_depuis_libelle("participation", v["statut"])
        drp = date_saisie(v["date_resultats"])
        if self.pid:
            self.depot.modifier_participation(self.pid, statut=statut, confirmation_recue=int(v["confirmation_recue"]),
                                              reference_confirmation=v["reference"] or None, date_resultats_prevue=drp,
                                              notes=v["notes"] or None)
            return self.pid
        return self.depot.enregistrer_participation(self.cid, "manuelle", statut=statut,
                                                    confirmation_recue=v["confirmation_recue"], reference=v["reference"] or None,
                                                    date_resultats_prevue=drp, notes=v["notes"] or None)


def _periode(c):
    from ..depot import cle_periode
    return cle_periode(c["periode_participation"])


class DialogueResultat(Dialogue):
    def __init__(self, parent, depot: Depot, pid: int, resultat: str = "Perdu", preuve: str = "", notes: str = ""):
        super().__init__(parent, "Déclarer le résultat", largeur=640)
        self.depot, self.pid = depot, pid
        p = depot.participation(pid)
        c = depot.concours(p["concours_id"])
        ttk.Label(self.corps, text=c["titre"], font=POLICE_GRAS, wraplength=600).pack(anchor="w")
        ttk.Label(self.corps, style="Doux.TLabel", wraplength=600,
                  text="Un gain ne peut être enregistré qu'avec une preuve : e-mail de l'organisateur, courrier, "
                       "référence, publication officielle des gagnants…").pack(anchor="w", pady=(2, 8))
        self.form = Formulaire(self.corps, [
            {"cle": "resultat", "libelle": "Résultat", "type": "liste", "options": ["Gagné", "Perdu"], "valeur": resultat},
            {"cle": "preuve", "libelle": "Preuve (obligatoire si gagné)", "type": "multi", "hauteur": 4,
             "valeur": preuve},
            {"cle": "date", "libelle": "Date du résultat", "valeur": datetime.now().strftime("%d/%m/%Y")},
            {"cle": "nom_lot", "libelle": "Lot gagné", "valeur": c.get("lot_description") or c.get("titre")},
            {"cle": "valeur", "libelle": "Valeur commerciale (€)", "valeur": montant_affiche(c.get("valeur_estimee"))},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "hauteur": 2, "valeur": notes},
        ])
        self.form.pack(fill="x")

    def valider(self):
        v = self.form.valeurs()
        res = "gagne" if v["resultat"] == "Gagné" else "perdu"
        lot = self.depot.declarer_resultat(self.pid, res, preuve=v["preuve"] or None, date_resultat=date_saisie(v["date"]),
                                           notes=v["notes"] or None, nom_lot=v["nom_lot"] or None, valeur_lot=v["valeur"] or None)
        return lot or True


class DialogueLot(Dialogue):
    def __init__(self, parent, depot: Depot, lid: int | None = None):
        super().__init__(parent, "Lot" if lid else "Nouveau lot", largeur=620)
        self.depot, self.lid = depot, lid
        l = depot.lot(lid) if lid else {}
        statuts = ["a_recevoir", "recu", "a_vendre", "en_vente", "conserve"] + (["vendu"] if l.get("statut") == "vendu" else [])
        self.form = Formulaire(self.corps, [
            {"cle": "nom", "libelle": "Nom du lot *", "valeur": l.get("nom"), "largeur": 50},
            {"cle": "valeur_commerciale", "libelle": "Valeur commerciale estimée (€)", "valeur": montant_affiche(l.get("valeur_commerciale"))},
            {"cle": "valeur_revente", "libelle": "Valeur de revente réaliste (€)", "valeur": montant_affiche(l.get("valeur_revente"))},
            {"cle": "date_reception", "libelle": "Date de réception", "valeur": format_date_fr(l.get("date_reception"))},
            {"cle": "etat", "libelle": "État du produit", "type": "liste",
             "options": ["Neuf sous blister", "Neuf, emballage ouvert", "Très bon état", "Bon état", "Défectueux"],
             "valeur": l.get("etat") or ""},
            {"cle": "frais", "libelle": "Frais pour obtenir le lot (€)", "valeur": montant_affiche(l.get("frais") or 0)},
            {"cle": "statut", "libelle": "Statut", "type": "liste", "options": [libelle("lot", s) for s in statuts],
             "valeur": libelle("lot", l.get("statut") or "a_recevoir")},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "valeur": l.get("notes"), "hauteur": 3},
        ])
        self.form.pack(fill="x")
        ttk.Label(self.corps, style="Doux.TLabel", wraplength=580,
                  text="Pour passer un lot en « Vendu », utilisez « Enregistrer une vente » (prix et frais).").pack(anchor="w", pady=6)

    def valider(self):
        v = self.form.valeurs()
        champs = dict(valeur_commerciale=v["valeur_commerciale"], valeur_revente=v["valeur_revente"],
                      date_reception=date_saisie(v["date_reception"]), etat=v["etat"] or None, frais=v["frais"],
                      statut=cle_depuis_libelle("lot", v["statut"]), notes=v["notes"] or None)
        if self.lid:
            self.depot.modifier_lot(self.lid, nom=v["nom"], **champs)
            return self.lid
        return self.depot.ajouter_lot(v["nom"], **champs)


class DialogueVente(Dialogue):
    def __init__(self, parent, depot: Depot, lid: int):
        super().__init__(parent, "Vente du lot", largeur=620)
        self.depot, self.lid = depot, lid
        l, r = depot.lot(lid), depot.revente(lid) or {}
        ttk.Label(self.corps, text=l["nom"], font=POLICE_GRAS, wraplength=580).pack(anchor="w", pady=(0, 6))
        self.form = Formulaire(self.corps, [
            {"cle": "plateforme", "libelle": "Plateforme", "type": "liste",
             "options": ["2ememain.be", "Vinted", "Facebook Marketplace", "eBay", "Leboncoin", "Vente directe", "Autre"],
             "valeur": r.get("plateforme") or ""},
            {"cle": "url", "libelle": "URL de l'annonce", "valeur": r.get("url_annonce"), "largeur": 50},
            {"cle": "prix", "libelle": "Prix de vente (€)", "valeur": montant_affiche(r.get("prix_vente"))},
            {"cle": "frais_plateforme", "libelle": "Frais de plateforme (€)", "valeur": montant_affiche(r.get("frais_plateforme") or 0)},
            {"cle": "autres_frais", "libelle": "Autres frais (envoi…) (€)", "valeur": montant_affiche(r.get("autres_frais") or 0)},
            {"cle": "vendu", "libelle": "Vente conclue", "type": "case", "valeur": l["statut"] == "vendu",
             "texte_case": "L'argent est réellement encaissé"},
            {"cle": "date_vente", "libelle": "Date de vente", "valeur": format_date_fr(r.get("date_vente")) or datetime.now().strftime("%d/%m/%Y")},
        ])
        self.form.pack(fill="x")
        self.lbl_net = ttk.Label(self.corps, font=("Segoe UI", 12, "bold"))
        self.lbl_net.pack(anchor="w", pady=8)
        ttk.Label(self.corps, style="Doux.TLabel", wraplength=580,
                  text=f"Montant net = prix − frais de plateforme − autres frais − frais du lot ({euros(l['frais']) or '0 €'}). "
                       "Seules les ventes conclues comptent dans les revenus encaissés.").pack(anchor="w")
        self.frais_lot = l["frais"] or 0
        for cle in ("prix", "frais_plateforme", "autres_frais"):
            self.form.vars[cle].trace_add("write", lambda *a: self._maj_net())
        self._maj_net()

    def _maj_net(self):
        v = self.form.valeurs()
        try:
            prix = parse_montant(v["prix"]) if v["prix"] else None
            net = calcul_montant_net(prix, parse_montant(v["frais_plateforme"] or 0), parse_montant(v["autres_frais"] or 0),
                                     self.frais_lot) if prix is not None else None
            self.lbl_net.configure(text=f"Montant net : {euros(net)}" if net is not None else "Montant net : —",
                                   foreground=COULEURS["vert"] if (net or 0) >= 0 else COULEURS["rouge"])
        except ValueError:
            self.lbl_net.configure(text="Montant net : saisie invalide", foreground=COULEURS["rouge"])

    def valider(self):
        v = self.form.valeurs()
        return self.depot.enregistrer_revente(self.lid, prix_vente=v["prix"], frais_plateforme=v["frais_plateforme"],
                                              autres_frais=v["autres_frais"], plateforme=v["plateforme"] or None,
                                              url_annonce=v["url"] or None, date_vente=date_saisie(v["date_vente"]),
                                              vendu=v["vendu"]) or True


def ouvrir_coffre(parent, depot: Depot) -> bool:
    """Ouvre le coffre, en demandant la phrase secrète si nécessaire. False si l'utilisateur renonce."""
    coffre = CoffreSecrets(depot.base)
    if coffre.etat() == "ouvert" or (coffre.etat() == "vide" and protection_systeme_disponible()):
        return True
    if coffre.etat() == "vide":
        return bool(DialoguePhrase(parent, depot).afficher())
    while True:
        phrase = simpledialog.askstring("Coffre verrouillé", "Phrase secrète :", show="•", parent=parent)
        if phrase is None:
            return False
        try:
            coffre.deverrouiller(phrase)
            return True
        except ErreurSecret as e:
            messagebox.showwarning("Coffre verrouillé", str(e), parent=parent)


class DialoguePhrase(Dialogue):
    def __init__(self, parent, depot: Depot):
        super().__init__(parent, "Phrase secrète", largeur=560)
        self.coffre = CoffreSecrets(depot.base)
        systeme = protection_systeme_disponible()
        ttk.Label(self.corps, wraplength=520, style="Doux.TLabel",
                  text="La phrase secrète permet de relire ton profil sur un autre ordinateur, après une restauration ou avec "
                       f"la version portable. Au moins {LONGUEUR_MINI} caractères. Si tu l'oublies, personne ne peut la "
                       "retrouver.").pack(anchor="w", pady=(0, 8))
        self.v = [tk.StringVar(), tk.StringVar()]
        for texte, var in zip(("Phrase secrète", "La même, une seconde fois"), self.v):
            ttk.Label(self.corps, text=texte).pack(anchor="w")
            ttk.Entry(self.corps, textvariable=var, show="•", width=50).pack(anchor="w", pady=(0, 6))
        self.exiger = tk.BooleanVar(value=not systeme)
        if systeme:
            ttk.Checkbutton(self.corps, variable=self.exiger, text="Me la demander à chaque ouverture").pack(anchor="w")

    def valider(self):
        if self.v[0].get() != self.v[1].get():
            raise ErreurMetier("Les deux phrases sont différentes.")
        try:
            self.coffre.definir_phrase(self.v[0].get(), self.exiger.get())
        except ErreurSecret as e:
            raise ErreurMetier(str(e)) from e
        return True


class DialogueProfil(Dialogue):
    def __init__(self, parent, depot: Depot):
        super().__init__(parent, "Mon profil de participant", largeur=600)
        self.profil = Profil(depot)
        try:
            p = self.profil.lire()
        except Exception as e:
            messagebox.showerror("Profil illisible", str(e), parent=self)
            p = {}
        ttk.Label(self.corps, wraplength=560, style="Doux.TLabel",
                  text="Ces données servent à préremplir les formulaires que tu ouvres, et à participer automatiquement quand "
                       "le règlement l'autorise. Elles sont chiffrées et ne sont jamais écrites en clair, ni dans la base, "
                       "ni dans les journaux, ni dans les exports. Laisse vide ce que tu ne veux pas donner.").pack(anchor="w", pady=(0, 8))
        self.form = Formulaire(self.corps, [
            {"cle": cle, "libelle": lib, "valeur": p.get(cle, "Belgique" if cle == "pays" else "")}
            for cle, lib in CHAMPS_PROFIL.items()])
        self.form.pack(fill="x")
        b = ttk.Button(self.barre, text="Effacer le profil", command=self._effacer)
        b.pack(side="left")

    def _effacer(self):
        if messagebox.askyesno("Effacer", "Effacer définitivement le profil enregistré ?", parent=self):
            self.profil.effacer()
            self.resultat = True
            self.destroy()

    def valider(self):
        self.profil.enregistrer(self.form.valeurs())
        return True


class DialogueSource(Dialogue):
    def __init__(self, parent, depot: Depot, sid: int | None = None, testeur=None):
        super().__init__(parent, "Source de concours", largeur=700)
        self.depot, self.sid = depot, sid
        s = depot.source(sid) if sid else {}
        self.form = Formulaire(self.corps, [
            {"cle": "nom", "libelle": "Nom *", "valeur": s.get("nom"), "largeur": 50},
            {"cle": "type", "libelle": "Type", "type": "liste", "options": ["rss", "page"], "valeur": s.get("type") or "rss"},
            {"cle": "url", "libelle": "URL *", "valeur": s.get("url"), "largeur": 60},
            {"cle": "motif_liens", "libelle": "Motif des liens (type page)", "valeur": s.get("motif_liens"),
             "largeur": 50},
            {"cle": "analyser_pages", "libelle": "Analyse", "type": "case", "valeur": s.get("analyser_pages", 1),
             "texte_case": "Ouvrir et analyser chaque page de concours"},
            {"cle": "actif", "libelle": "Active", "type": "case", "valeur": s.get("actif", 1)},
            {"cle": "fiabilite", "libelle": "Fiabilité (0-100)", "valeur": s.get("fiabilite", 50)},
            {"cle": "description", "libelle": "Description", "type": "multi", "valeur": s.get("description"), "hauteur": 3},
        ])
        self.form.pack(fill="x")
        ttk.Label(self.corps, style="Doux.TLabel", wraplength=660,
                  text="RSS : adresse d'un flux RSS/Atom. Page : page de liste publique ; le motif (expression régulière) "
                       "sélectionne les liens de concours, ex. /concours/. Le fichier robots.txt de chaque site est toujours respecté.").pack(anchor="w", pady=6)

    def valider(self):
        v = self.form.valeurs()
        fiab = entier_saisie(v["fiabilite"], "Fiabilité", 0) or 0
        if fiab > 100:
            raise ErreurMetier("La fiabilité doit être comprise entre 0 et 100.")
        if self.sid:
            self.depot.modifier_source(self.sid, nom=v["nom"], url=v["url"], motif_liens=v["motif_liens"] or None,
                                       analyser_pages=int(v["analyser_pages"]), actif=int(v["actif"]), fiabilite=fiab,
                                       description=v["description"] or None)
            return self.sid
        return self.depot.ajouter_source(v["nom"], v["type"], v["url"], actif=v["actif"], fiabilite=fiab,
                                         description=v["description"] or None, motif_liens=v["motif_liens"] or None,
                                         analyser_pages=v["analyser_pages"])


class DialogueCompteGoogle(Dialogue):
    """État du compte, fichier d'accès, connexion et déconnexion."""

    def __init__(self, parent, app):
        super().__init__(parent, "Mon compte Google", largeur=640)
        self.app, self.compte = app, CompteGoogle(app.depot)
        self.bouton_ok.pack_forget()
        ttk.Label(self.corps, wraplength=600, style="Doux.TLabel",
                  text="Sert uniquement à retrouver les e-mails des organisateurs auprès desquels tu as participé. Chancelio ne "
                       "peut ni envoyer, ni modifier, ni supprimer un message. Ton mot de passe reste chez Google.").pack(anchor="w")
        self.etat = ttk.Label(self.corps, font=POLICE_GRAS, wraplength=600)
        self.etat.pack(anchor="w", pady=10)
        for texte, action in (("1. Choisir le fichier d'accès Google…", self._fichier), ("2. Connecter mon compte", self._connecter),
                              ("Lire les e-mails maintenant", self._lire), ("Déconnecter et effacer l'accès", self._deconnecter)):
            ttk.Button(self.corps, text=texte, command=action).pack(fill="x", pady=2)
        ttk.Label(self.corps, wraplength=600, style="Doux.TLabel",
                  text="Le guide « docs/CONNEXION_GOOGLE.md » explique comment obtenir ce fichier gratuitement.").pack(anchor="w", pady=6)
        self._montrer()

    def _montrer(self):
        if self.compte.connecte:
            texte = f"Connecté en lecture seule : {self.compte.adresse()}"
        else:
            texte = "Fichier d'accès enregistré. Il reste à connecter ton compte." if self.compte.configure else "Aucun compte connecté."
        self.etat.configure(text=texte)

    def _essayer(self, action):
        try:
            action()
        except (ErreurMetier, ErreurSecret) as e:
            messagebox.showwarning("Compte Google", str(e), parent=self)
        self._montrer()

    def _fichier(self):
        f = filedialog.askopenfilename(parent=self, title="Fichier d'accès Google", filetypes=[("Fichier JSON", "*.json")])
        if f:
            def action():
                self.compte.importer_application(f)
                messagebox.showinfo("Compte Google", "Accès enregistré dans le coffre chiffré. Tu peux maintenant supprimer le "
                                    f"fichier téléchargé :\n{f}", parent=self)
            self._essayer(action)

    def _connecter(self):
        if not self.compte.configure:
            messagebox.showinfo("Compte Google", "Choisis d'abord le fichier d'accès.", parent=self)
            return
        self.destroy()
        self.app.connecter_google()

    def _lire(self):
        self.destroy()
        self.app.lire_courriels()

    def _deconnecter(self):
        if not (self.compte.connecte or self.compte.configure) or not messagebox.askyesno(
                "Déconnecter", "Effacer l'accès Google et la liste des e-mails reconnus ?\n\n"
                "Tes participations et tes gains sont conservés.", parent=self):
            return

        def action():
            etait_connecte = self.compte.connecte
            annule = self.compte.deconnecter()
            self.compte.coffre.supprimer(self.compte.CLE_APPLICATION)
            courriels.tout_oublier(self.app.depot)
            if etait_connecte and not annule:
                messagebox.showinfo("Déconnecté ici", "L'accès est effacé de cet ordinateur, mais Google n'a pas confirmé son "
                                    "annulation. Retire aussi Chancelio sur myaccount.google.com/connections.", parent=self)
        self._essayer(action)


class DialogueCourriels(Dialogue):
    """E-mails reconnus : l'utilisateur contrôle et décide."""

    def __init__(self, parent, app):
        super().__init__(parent, "E-mails des organisateurs", largeur=1000, hauteur=620)
        self.app, self.depot = app, app.depot
        self.bouton_ok.pack_forget()
        self.v_tous = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.corps, text="Afficher aussi les messages déjà traités", variable=self.v_tous,
                        command=self.rafraichir).pack(anchor="w")
        self.tableau = Tableau(self.corps, [("date", "Reçu le", 90), ("sorte", "Nature", 120), ("domaine", "Expéditeur", 150),
                                            ("sujet", "Objet", 280), ("titre", "Concours", 240), ("avant", "Répondre avant", 100)], hauteur=10)
        self.tableau.pack(fill="both", expand=True, pady=6)
        self.tableau.lier_selection(self._detail)
        self.detail = ttk.Label(self.corps, wraplength=950, justify="left")
        self.detail.pack(anchor="w", pady=4)
        b = ttk.Frame(self.corps)
        b.pack(fill="x")
        for texte, action in (("Voir le message dans Gmail", self._gmail), ("Confirmer la participation", self._confirmer),
                              ("Déclarer le résultat…", self._resultat), ("Marquer comme traité", self._traite)):
            ttk.Button(b, text=texte, command=action).pack(side="left", padx=(0, 6))
        self.rafraichir()

    def rafraichir(self):
        self.messages = courriels.lister(self.depot, self.v_tous.get())
        self.tableau.remplir([(i, (format_date_fr(m["recu_le"][:10]), courriels.SORTES[m["sorte"]], m["domaine"], m["sujet"] or "",
                                   m["titre"] or "à déterminer", format_date_fr(m["repondre_avant"]) if m["repondre_avant"] else ""),
                               ("urgent",) if m["alertes"] else ()) for i, m in enumerate(self.messages, 1)])
        self._detail()

    def _choisi(self):
        i = self.tableau.id_selectionne()
        return self.messages[i - 1] if i and i <= len(self.messages) else None

    def _detail(self):
        m = self._choisi()
        if not m:
            self.detail.configure(text="Sélectionne un message." if self.messages else "Aucun message à regarder.")
            return
        self.detail.configure(text=f"« {m['extrait'] or ''} »" + "".join(f"\n⚠ {courriels.ALERTES[a]}" for a in m["alertes"]))

    def _agir(self, action):
        m = self._choisi()
        if m:
            try:
                action(m)
            except ErreurMetier as e:
                messagebox.showwarning("Action impossible", str(e), parent=self)
            self.rafraichir()
            self.app.rafraichir_tout()

    def _gmail(self):
        m = self._choisi()
        if m:
            ouvrir_url(courriels.lien_gmail(m["id_message"]), self)

    def _confirmer(self):
        self._agir(lambda m: courriels.confirmer(self.depot, m))

    def _traite(self):
        self._agir(lambda m: courriels.terminer(self.depot, m["id_message"]))

    def _resultat(self):
        def action(m):
            if not m["participation_id"]:
                raise ErreurMetier("Concours incertain : déclare le résultat depuis « Mes participations ».")
            if m["alertes"] and not messagebox.askyesno("Message à contrôler", "\n".join(courriels.ALERTES[a] for a in m["alertes"]) +
                                                        "\n\nAs-tu vérifié ce message ?", default="no", icon="warning", parent=self):
                return
            notes = f"Répondre avant le {format_date_fr(m['repondre_avant'])}" if m["repondre_avant"] else ""
            if DialogueResultat(self, self.depot, m["participation_id"], "Gagné" if m["sorte"] == "gain" else "Perdu",
                                f"E-mail de {m['domaine']} du {format_date_fr(m['recu_le'][:10])} : {m['sujet']}\n{m['extrait']}",
                                notes).afficher():
                courriels.terminer(self.depot, m["id_message"])
        self._agir(action)


class DialogueIA(Dialogue):
    """Réglage de l'IA facultative."""

    def __init__(self, parent, app):
        super().__init__(parent, "IA facultative", largeur=680)
        self.app, self.depot, self.ia = app, app.depot, ia.AssistantIA(app.depot)
        ttk.Label(self.corps, wraplength=640, style="Doux.TLabel",
                  text="Chancelio fonctionne entièrement sans IA. Si tu l'actives, elle lit le texte public d'un concours et propose "
                       "les informations manquantes avec la phrase qui les prouve. Tu décides toujours. Ton profil, tes participations "
                       "et tes e-mails ne lui sont jamais transmis.").pack(anchor="w", pady=(0, 8))
        g = ttk.Frame(self.corps)
        g.pack(fill="x")
        self.v_mode = tk.StringVar(value=ia.MODES[self.ia.mode])
        self.v_modele = tk.StringVar(value=self.depot.parametre("ia_modele"))
        self.v_adresse = tk.StringVar(value=self.depot.parametre("ia_adresse"))
        self.v_cle, self.v_max = tk.StringVar(), tk.StringVar(value=self.depot.parametre("ia_max_jour"))
        mode = ttk.Combobox(g, textvariable=self.v_mode, values=list(ia.MODES.values()), state="readonly", width=40)
        mode.bind("<<ComboboxSelected>>", lambda e: self._etat())
        self.c_modele = ttk.Combobox(g, textvariable=self.v_modele, width=40)
        self.b_detecter = ttk.Button(g, text="Détecter", command=self._detecter)
        self.enligne = [ttk.Entry(g, textvariable=self.v_adresse, width=42), ttk.Entry(g, textvariable=self.v_cle, show="•", width=42),
                        ttk.Entry(g, textvariable=self.v_max, width=8)]
        cle = "Clé (laisser vide pour garder l'actuelle)" if self.ia.cle_enregistree else "Clé du service"
        for i, (texte, w) in enumerate((("Mode", mode), ("Modèle", self.c_modele), ("Adresse du service", self.enligne[0]),
                                        (cle, self.enligne[1]), ("Demandes par jour, maximum", self.enligne[2]))):
            ttk.Label(g, text=texte, wraplength=190).grid(row=i, column=0, sticky="w", pady=3, padx=(0, 8))
            w.grid(row=i, column=1, sticky="w")
        self.b_detecter.grid(row=1, column=2, padx=6)
        self.aide = ttk.Label(self.corps, wraplength=640, style="Doux.TLabel")
        self.aide.pack(anchor="w", pady=8)
        self.b_oublier = ttk.Button(self.corps, text="Effacer la clé enregistrée", command=self._oublier)
        self.b_oublier.pack(anchor="w")
        self._etat()

    def _mode(self):
        return next(k for k, v in ia.MODES.items() if v == self.v_mode.get())

    def _etat(self):
        m = self._mode()
        self.c_modele.configure(state="disabled" if m == "desactivee" else "normal")
        self.b_detecter.configure(state="normal" if m == "locale" else "disabled")
        for w in self.enligne:
            w.configure(state="normal" if m == "en_ligne" else "disabled")
        self.b_oublier.configure(state="normal" if self.ia.cle_enregistree else "disabled")
        self.aide.configure(text={
            "desactivee": "Aucun texte n'est transmis.\n",
            "locale": "Gratuit et sans envoi sur Internet. Ollama doit être installé : voir docs/IA_FACULTATIVE.md.\n",
            "en_ligne": "Le texte public du concours est envoyé à ce service. Certains services sont payants : vérifie ses tarifs "
                        "avant de l'utiliser. La clé est gardée dans le coffre chiffré."}[m])

    def _detecter(self):
        try:
            modeles = self.ia.modeles_locaux()
        except ErreurMetier as e:
            messagebox.showwarning("Ollama", str(e), parent=self)
            return
        self.c_modele.configure(values=modeles)
        if modeles and self.v_modele.get() not in modeles:
            self.v_modele.set(modeles[0])
        messagebox.showinfo("Ollama", f"{len(modeles)} modèle(s) installé(s).", parent=self)

    def _oublier(self):
        self.ia.oublier_cle()
        self._etat()

    def valider(self):
        m, n = self._mode(), self.v_max.get().strip()
        if m == "en_ligne":
            if not n.isdigit() or not 1 <= int(n) <= 500:
                raise ErreurMetier("Nombre de demandes par jour : entre 1 et 500.")
            if self.v_cle.get().strip() and not ouvrir_coffre(self, self.depot):
                return None
        self.ia.configurer(m, self.v_modele.get(), self.v_adresse.get(), self.v_cle.get())
        if m == "en_ligne":
            self.depot.definir_parametre("ia_max_jour", n)
        return True


class DialoguePropositions(Dialogue):
    """Propositions de l'IA : l'utilisateur lit la phrase et décide."""

    def __init__(self, parent, app):
        super().__init__(parent, "Propositions de l'IA", largeur=960, hauteur=560)
        self.app, self.depot = app, app.depot
        self.bouton_ok.pack_forget()
        self.tableau = Tableau(self.corps, [("titre", "Concours", 380), ("champ", "Information", 180), ("valeur", "Proposition", 160),
                                            ("note", "Remarque", 200)], hauteur=11)
        self.tableau.pack(fill="both", expand=True, pady=(0, 6))
        self.tableau.lier_selection(self._detail)
        self.detail = ttk.Label(self.corps, wraplength=910, justify="left")
        self.detail.pack(anchor="w", pady=4)
        b = ttk.Frame(self.corps)
        b.pack(fill="x")
        for texte, action in (("Accepter", lambda: self._agir(ia.accepter)), ("Refuser", lambda: self._agir(ia.refuser)),
                              ("Ouvrir le règlement", self._ouvrir)):
            ttk.Button(b, text=texte, command=action).pack(side="left", padx=(0, 6))
        self._remplir()

    def _remplir(self):
        self.lignes = {p["id"]: p for p in ia.lister(self.depot)}
        self.tableau.remplir([(i, (p["titre"], ia.CHAMPS[p["champ"]], ia.libelle_valeur(p["champ"], p["valeur"]),
                                   "Contredit la fiche" if p["contredit"] else ""), ("urgent",) if p["contredit"] else ())
                              for i, p in self.lignes.items()])
        self._detail()

    def _detail(self):
        p = self.lignes.get(self.tableau.id_selectionne())
        self.detail.configure(text=f"Phrase du règlement : « {p['citation']} »" if p else
                              "Sélectionne une proposition." if self.lignes else "Aucune proposition à vérifier.")

    def _agir(self, action):
        pid = self.tableau.id_selectionne()
        if pid in self.lignes:
            try:
                action(self.depot, pid)
            except ErreurMetier as e:
                messagebox.showwarning("Action impossible", str(e), parent=self)
            self._remplir()
            self.app.rafraichir_tout()

    def _ouvrir(self):
        p = self.lignes.get(self.tableau.id_selectionne())
        if p:
            ouvrir_url(p["url_reglement"] or p["url"], self)
