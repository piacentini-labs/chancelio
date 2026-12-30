"""Onglets de l'application."""
from __future__ import annotations

import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..analyse import TYPES_LOTS
from ..classement import niveau_confiance, probabilite_texte
from .. import assistant, ia
from ..coffre import CoffreSecrets
from ..depot import ErreurMetier
from ..outils import format_horodatage_fr, jours_restants, valider_url
from .composants import (COULEURS, POLICE_GRAS, Tableau, cle_depuis_libelle, date_fr, demander_confirmation, euros,
                         libelle, ouvrir_url, texte_jours)
from .dialogues import (DialogueCompteGoogle, DialogueIA, DialoguePropositions, DialogueCourriels, DialogueLot, DialogueParticipation, DialoguePhrase, DialogueProfil, DialogueResultat, DialogueSource,
                        DialogueVente, FicheConcours, ouvrir_coffre)


def _tags_concours(c: dict) -> tuple:
    if c.get("supprime_le") or c.get("statut") in ("expire", "termine", "non_eligible"):
        return ("gris",)
    j = jours_restants(c.get("date_limite"))
    if j is not None and 0 <= j <= 3:
        return ("urgent",)
    if c.get("categorie") == "automatisable":
        return ("auto",)
    if not c.get("vu"):
        return ("nouveau",)
    return ()


class OngletBase(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        self.depot = app.depot

    def rafraichir(self):
        pass

    def barre(self, parent=None) -> ttk.Frame:
        b = ttk.Frame(parent or self)
        b.pack(fill="x", pady=(0, 8))
        return b

    def fiche(self, cid):
        if cid is None:
            messagebox.showinfo("Sélection", "Sélectionnez d'abord un concours.", parent=self)
            return
        if FicheConcours(self, self.depot, cid).afficher():
            self.app.rafraichir_tout()

    def ouvrir_profil(self):
        if ouvrir_coffre(self, self.depot):
            DialogueProfil(self, self.depot).afficher()

    def proteger(self, fonction, *args):
        """Exécute une action et affiche les erreurs métier de façon lisible."""
        try:
            return fonction(*args)
        except ErreurMetier as e:
            messagebox.showwarning("Action impossible", str(e), parent=self)
        except ValueError as e:
            messagebox.showwarning("Saisie invalide", str(e), parent=self)
        return None


# =================================================================== tableau de bord
class OngletTableauBord(OngletBase):
    CARTES = [
        ("total", "Concours enregistrés", "KPI"), ("nouveaux", "Nouveaux (non consultés)", "KPI"),
        ("automatisables", "Automatisation autorisée", "KPI"), ("a_traiter_manuellement", "À traiter manuellement", "KPI"),
        ("participations_attente", "Participations en attente", "KPI"), ("participations_effectuees", "Participations effectuées", "KPI"),
        ("termines", "Concours terminés / expirés", "KPI"), ("lots_gagnes", "Lots gagnés", "KPI"),
        ("valeur_lots", "Valeur estimée des lots (théorique)", "KPI"), ("encaisse", "Revenus réellement encaissés", "KPIVert"),
    ]

    def __init__(self, parent, app):
        super().__init__(parent, app)
        haut = self.barre()
        ttk.Label(haut, text="Tableau de bord", style="Titre.TLabel").pack(side="left")
        ttk.Button(haut, text="Actualiser", command=self.rafraichir).pack(side="right")
        ttk.Button(haut, text="Lancer la découverte", style="Accent.TButton",
                   command=app.lancer_decouverte).pack(side="right", padx=6)
        grille = ttk.Frame(self)
        grille.pack(fill="x")
        self.valeurs = {}
        for i, (cle, titre, style) in enumerate(self.CARTES):
            carte = ttk.Frame(grille, style="Carte.TFrame", padding=(12, 8))
            carte.grid(row=i // 5, column=i % 5, sticky="nsew", padx=4, pady=4)
            lbl = ttk.Label(carte, text="—", style=f"{style}.TLabel")
            lbl.pack(anchor="w")
            ttk.Label(carte, text=titre, style="CarteDoux.TLabel", wraplength=200).pack(anchor="w")
            self.valeurs[cle] = lbl
        for col in range(5):
            grille.columnconfigure(col, weight=1)
        self.info_lots = ttk.Label(self, style="Doux.TLabel")
        self.info_lots.pack(anchor="w", pady=(4, 8))
        bas = ttk.Frame(self)
        bas.pack(fill="both", expand=True)
        g = ttk.LabelFrame(bas, text="Actions prioritaires du jour", padding=6)
        g.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.actions = Tableau(g, [("prio", "Priorité", 80), ("texte", "Action", 520), ("date", "Date limite", 95)], hauteur=12)
        self.actions.pack(fill="both", expand=True)
        self.actions.lier_double_clic(self._ouvrir_action)
        d = ttk.LabelFrame(bas, text="Dates limites dans les 7 jours", padding=6)
        d.pack(side="left", fill="both", expand=True)
        self.echeances = Tableau(d, [("titre", "Concours", 330), ("date", "Date limite", 95), ("jours", "Reste", 80),
                                     ("cat", "Catégorie", 150), ("part", "Participé", 80)], hauteur=12)
        self.echeances.pack(fill="both", expand=True)
        self.echeances.lier_double_clic(lambda: self.fiche(self.echeances.id_selectionne()))
        self._actions = {}

    def rafraichir(self):
        s = self.depot.tableau_de_bord()
        for cle, lbl in self.valeurs.items():
            v = s.get(cle, 0)
            lbl.configure(text=euros(v) if cle in ("valeur_lots", "encaisse") else str(v))
        self.info_lots.configure(
            text=f"Valeur de revente estimée des lots non vendus : {euros(s['valeur_revente_attente']) or '0,00 €'} "
                 f"(non disponible tant que les lots ne sont pas vendus). Nouveaux concours sur 7 jours : {s['nouveaux_7j']}.")
        lignes, self._actions = [], {}
        for i, a in enumerate(self.depot.actions_du_jour()):
            self._actions[str(i)] = a
            lignes.append((i, (libelle("priorite", a["priorite"]), a["texte"], date_fr(a["date_limite"])),
                           ("urgent",) if a["priorite"] == 1 else ()))
        self.actions.remplir(lignes)
        self.echeances.remplir([(e["id"], (e["titre"], date_fr(e["date_limite"]), texte_jours(e["date_limite"]),
                                           libelle("categorie", e["categorie"]), "oui" if e["nb_part"] else "non"),
                                 ("urgent",) if (jours_restants(e["date_limite"]) or 9) <= 2 else ())
                                for e in self.depot.echeances_proches(7)])

    def _ouvrir_action(self):
        s = self.actions.selection()
        if not s:
            return
        a = self._actions.get(s[0])
        if not a:
            return
        onglet = {"manuel": "manuel", "verifier": "participations", "resultat": "participations", "auto": "auto",
                  "courriel": "participations"}[a["type"]]
        self.app.afficher_onglet(onglet)
        if a["type"] == "manuel":
            self.app.onglets["manuel"].selectionner_concours(a["concours_id"])


# =================================================================== découverte
class OngletDecouverte(OngletBase):
    COLONNES = [("score", "Score", 60), ("titre", "Titre", 300), ("orga", "Organisateur", 140), ("lot", "Lot", 200),
                ("valeur", "Valeur", 90), ("date", "Date limite", 95), ("jours", "Reste", 70),
                ("cat", "Catégorie", 150), ("statut", "Statut", 95), ("gratuit", "Gratuit", 70), ("be", "Belgique", 75),
                ("conf", "Confiance", 80), ("proba", "Probabilité", 140), ("source", "Source", 150), ("decouvert", "Découvert", 95)]

    def __init__(self, parent, app):
        super().__init__(parent, app)
        b = self.barre()
        ttk.Button(b, text="Lancer la découverte", style="Accent.TButton", command=app.lancer_decouverte).pack(side="left")
        ttk.Button(b, text="Ajouter une URL…", command=self.ajouter_url).pack(side="left", padx=4)
        ttk.Button(b, text="Importer un fichier TXT/CSV…", command=self.importer).pack(side="left", padx=4)
        ttk.Button(b, text="Saisie manuelle…", command=self.nouveau).pack(side="left", padx=4)
        self.btn_file = ttk.Button(b, text="Reprendre la file", command=app.traiter_file)
        self.btn_file.pack(side="left", padx=4)
        ttk.Button(b, text="Actualiser les concours connus", command=app.actualiser_tous).pack(side="left", padx=4)

        f = ttk.LabelFrame(self, text="Filtres", padding=6)
        f.pack(fill="x", pady=(0, 6))
        self.v = {k: tk.StringVar() for k in ("texte", "lot_type", "valeur_min", "valeur_max", "jours_max", "organisateur",
                                               "mode", "confiance", "categorie", "statut")}
        self.v_masquer = tk.BooleanVar(value=self.depot.parametre("masquer_non_eligibles") == "1")
        self.v_nouveaux = tk.BooleanVar(value=False)
        self.v_corbeille = tk.BooleanVar(value=False)
        champs = [("Recherche", "texte", None, 18), ("Type de lot", "lot_type", [""] + list(TYPES_LOTS) + ["autre"], 14),
                  ("Valeur min €", "valeur_min", None, 7), ("max €", "valeur_max", None, 7),
                  ("Échéance ≤ jours", "jours_max", None, 5), ("Organisateur", "organisateur", None, 14),
                  ("Mode", "mode", [""] + [libelle("mode", m) for m in ("formulaire", "reseau_social", "email", "sms", "courrier", "inconnu")], 13),
                  ("Confiance", "confiance", ["", "haute", "moyenne", "basse"], 8),
                  ("Catégorie", "categorie", ["", "Automatisation autorisée", "Manuel", "À vérifier"], 20),
                  ("Statut", "statut", ["", "Actif", "Expiré", "Terminé", "Inaccessible", "Non éligible"], 11)]
        for i, (lib, cle, options, larg) in enumerate(champs):
            ttk.Label(f, text=lib).grid(row=i // 5, column=(i % 5) * 2, sticky="e", padx=(6, 2), pady=2)
            if options:
                w = ttk.Combobox(f, textvariable=self.v[cle], values=options, state="readonly", width=larg)
                w.bind("<<ComboboxSelected>>", lambda e: self.rafraichir())
            else:
                w = ttk.Entry(f, textvariable=self.v[cle], width=larg)
                w.bind("<Return>", lambda e: self.rafraichir())
            w.grid(row=i // 5, column=(i % 5) * 2 + 1, sticky="w", pady=2)
        cases = ttk.Frame(f)
        cases.grid(row=2, column=0, columnspan=10, sticky="w", pady=(4, 0))
        ttk.Checkbutton(cases, text="Masquer non éligibles (payants / hors Belgique)", variable=self.v_masquer,
                        command=self.rafraichir).pack(side="left", padx=4)
        ttk.Checkbutton(cases, text="Nouveaux uniquement", variable=self.v_nouveaux, command=self.rafraichir).pack(side="left", padx=4)
        ttk.Checkbutton(cases, text="Afficher la corbeille", variable=self.v_corbeille, command=self.rafraichir).pack(side="left", padx=4)
        ttk.Button(cases, text="Appliquer", command=self.rafraichir).pack(side="left", padx=8)
        ttk.Button(cases, text="Effacer les filtres", command=self.effacer_filtres).pack(side="left")
        self.compte = ttk.Label(cases, style="Doux.TLabel")
        self.compte.pack(side="left", padx=12)

        self.tableau = Tableau(self, self.COLONNES, hauteur=16, selection="extended")
        self.tableau.pack(fill="both", expand=True)
        self.tableau.lier_double_clic(lambda: self.fiche(self.tableau.id_selectionne()))
        b2 = ttk.Frame(self)
        b2.pack(fill="x", pady=(6, 0))
        ttk.Button(b2, text="Fiche / modifier", command=lambda: self.fiche(self.tableau.id_selectionne())).pack(side="left")
        ttk.Button(b2, text="Ouvrir le concours", command=self.ouvrir).pack(side="left", padx=4)
        ttk.Button(b2, text="J'ai participé…", command=self.participer).pack(side="left", padx=4)
        ttk.Button(b2, text="Actualiser la sélection", command=self.actualiser_selection).pack(side="left", padx=4)
        ttk.Button(b2, text="Supprimer (corbeille)", command=self.supprimer).pack(side="left", padx=4)
        ttk.Button(b2, text="Restaurer", command=self.restaurer).pack(side="left", padx=4)
        ttk.Label(b2, text="Fond bleu : nouveau · vert : automatisation autorisée · rouge : ≤ 3 jours · gris : inactif",
                  style="Doux.TLabel").pack(side="right")
        b2.pack_configure(side="bottom")
        self.tableau.pack_forget()
        self.tableau.pack(fill="both", expand=True)
        self.barre_ia = ttk.Frame(self)  # visible seulement si l'IA est activée
        ttk.Button(self.barre_ia, text="Lire la sélection avec l'IA", command=self.lire_ia).pack(side="left")
        ttk.Button(self.barre_ia, text="Lire les concours incomplets", command=app.analyser_ia).pack(side="left", padx=4)
        self.btn_propositions = ttk.Button(self.barre_ia, command=self.propositions)
        self.btn_propositions.pack(side="left", padx=4)

    def lire_ia(self):
        ids = self.tableau.ids_selectionnes()
        if len(ids) > ia.LOT_MAX:
            messagebox.showinfo("Sélection", f"Sélectionnez {ia.LOT_MAX} concours au maximum.", parent=self)
        elif ids:
            self.app.analyser_ia(ids)
        else:
            messagebox.showinfo("Sélection", "Sélectionnez un ou plusieurs concours.", parent=self)

    def propositions(self):
        DialoguePropositions(self, self.app).afficher()

    def effacer_filtres(self):
        for v in self.v.values():
            v.set("")
        self.v_nouveaux.set(False)
        self.rafraichir()

    def filtres(self) -> dict:
        v = {k: x.get().strip() for k, x in self.v.items()}
        for k in ("valeur_min", "valeur_max", "jours_max"):
            if v[k]:
                try:
                    float(v[k].replace(",", "."))
                    v[k] = v[k].replace(",", ".")
                except ValueError:
                    v[k] = ""
        return {
            "texte": v["texte"], "lot_type": v["lot_type"], "valeur_min": v["valeur_min"], "valeur_max": v["valeur_max"],
            "jours_max": int(float(v["jours_max"])) if v["jours_max"] else None, "organisateur": v["organisateur"],
            "mode_participation": cle_depuis_libelle("mode", v["mode"]) if v["mode"] else None,
            "confiance": v["confiance"], "categorie": cle_depuis_libelle("categorie", v["categorie"]) if v["categorie"] else None,
            "statut": cle_depuis_libelle("statut", v["statut"]) if v["statut"] else None,
            "masquer_non_eligibles": self.v_masquer.get(), "nouveaux": self.v_nouveaux.get(),
            "inclure_supprimes": self.v_corbeille.get(),
        }

    def rafraichir(self):
        lignes = self.depot.lister_concours(self.filtres())
        if self.v_corbeille.get():
            lignes = [l for l in lignes if l.get("supprime_le")]
        self.tableau.remplir([(c["id"], (
            f"{c['score']:.0f}", c["titre"], c.get("organisateur") or "", c.get("lot_description") or "", euros(c.get("valeur_estimee")),
            date_fr(c.get("date_limite")), texte_jours(c.get("date_limite")), libelle("categorie", c["categorie"]),
            libelle("statut", c["statut"]) + (" (corbeille)" if c.get("supprime_le") else ""), libelle("tri", c["gratuit"]),
            libelle("tri", c["eligible_belgique"]), niveau_confiance(c, c, c.get("fiabilite_source")), probabilite_texte(c),
            c.get("source") or "", (c.get("decouvert_le") or "")[:10]), _tags_concours(c)) for c in lignes])
        propositions = ia.lister(self.depot)
        if propositions or ia.AssistantIA(self.depot).active:
            self.btn_propositions.configure(text=f"Propositions à vérifier ({len(propositions)})")
            self.barre_ia.pack(side="bottom", fill="x", pady=(6, 0), before=self.tableau)
        else:
            self.barre_ia.pack_forget()
        n_file = self.app.decouverte.elements_en_attente()
        self.btn_file.configure(text=f"Reprendre la file ({n_file} en attente)")
        self.compte.configure(text=f"{len(lignes)} concours affiché(s)")

    def ajouter_url(self):
        url = simpledialog.askstring("Ajouter une URL", "Adresse du concours (https://…) :", parent=self)
        if not url:
            return
        try:
            valider_url(url)
        except ValueError as e:
            messagebox.showerror("Adresse invalide", str(e), parent=self)
            return
        self.app.ajouter_url(url)

    def importer(self):
        chemin = filedialog.askopenfilename(parent=self, title="Liste d'URL",
                                            filetypes=[("Texte ou CSV", "*.txt *.csv"), ("Tous les fichiers", "*.*")])
        if chemin:
            self.app.importer_fichier(chemin)

    def nouveau(self):
        if FicheConcours(self, self.depot).afficher():
            self.app.rafraichir_tout()

    def ouvrir(self):
        cid = self.tableau.id_selectionne()
        if cid:
            c = self.depot.concours(cid)
            self.depot.marquer_vu(cid)
            ouvrir_url(c.get("url_participation") or c["url"], self)
            self.rafraichir()

    def participer(self):
        cid = self.tableau.id_selectionne()
        if cid is None:
            messagebox.showinfo("Sélection", "Sélectionnez un concours.", parent=self)
            return
        try:
            self.depot.verifier_participation_possible(cid, "manuelle")
        except ErreurMetier as e:
            messagebox.showwarning("Participation impossible", str(e), parent=self)
            return
        if self.proteger(lambda: DialogueParticipation(self, self.depot, cid).afficher()):
            self.app.rafraichir_tout()

    def actualiser_selection(self):
        ids = self.tableau.ids_selectionnes()
        if not ids:
            messagebox.showinfo("Sélection", "Sélectionnez un ou plusieurs concours.", parent=self)
            return
        self.app.actualiser_concours(ids)

    def supprimer(self):
        ids = self.tableau.ids_selectionnes()
        if ids and demander_confirmation(self, "Corbeille", f"Placer {len(ids)} concours dans la corbeille ?\n"
                                                            "(Suppression logique : ils restent restaurables.)"):
            for cid in ids:
                self.depot.supprimer_concours(cid)
            self.app.rafraichir_tout()

    def restaurer(self):
        for cid in self.tableau.ids_selectionnes():
            self.depot.restaurer_concours(cid)
        self.app.rafraichir_tout()


# =================================================================== automatisation autorisée
class OngletAuto(OngletBase):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        ttk.Label(self, wraplength=1250, style="Doux.TLabel",
                  text="Seuls apparaissent ici les concours dont VOUS avez vérifié le règlement et qui autorisent explicitement "
                       "la participation automatisée par formulaire web, gratuits et ouverts aux résidents belges. Avant chaque "
                       "envoi, l'application revérifie tout (captcha, champs inconnus, consentement, limites) et renvoie le "
                       "concours vers l'onglet manuel au moindre doute. « Simuler » montre ce qui serait envoyé, sans rien envoyer.").pack(anchor="w", pady=(0, 6))
        b = self.barre()
        ttk.Button(b, text="Simuler (sans envoi)", command=lambda: self.lancer(True)).pack(side="left")
        ttk.Button(b, text="Participer (sélection)", style="Succes.TButton", command=lambda: self.lancer(False)).pack(side="left", padx=4)
        ttk.Button(b, text="Participer à tous les éligibles", command=self.tous).pack(side="left", padx=4)
        ttk.Button(b, text="Renvoyer en manuel", command=self.vers_manuel).pack(side="left", padx=4)
        ttk.Button(b, text="Fiche", command=lambda: self.fiche(self.tableau.id_selectionne())).pack(side="left", padx=4)
        ttk.Button(b, text="Ouvrir le concours", command=self.ouvrir).pack(side="left", padx=4)
        ttk.Button(b, text="Mon profil…", command=self.ouvrir_profil).pack(side="right")
        self.tableau = Tableau(self, [
            ("titre", "Concours", 230), ("orga", "Organisateur", 120), ("lot", "Lot", 170), ("valeur", "Valeur", 85),
            ("date", "Date limite", 90), ("url", "URL", 200), ("elig", "Éligibilité", 110), ("regl", "Règlement", 120),
            ("methode", "Méthode", 110), ("part", "Participations", 110), ("derniere", "Dernière tentative", 260)],
            hauteur=12, selection="extended")
        self.tableau.pack(fill="both", expand=True)
        self.tableau.lier_double_clic(lambda: self.fiche(self.tableau.id_selectionne()))
        self.sortie = tk.Text(self, height=8, wrap="word", relief="solid", borderwidth=1)
        self.sortie.pack(side="bottom", fill="x")
        ttk.Label(self, text="Résultat de la dernière opération :", font=POLICE_GRAS).pack(side="bottom", anchor="w", pady=(8, 2))
        self.tableau.pack_forget()
        self.tableau.pack(fill="both", expand=True)

    def rafraichir(self):
        lignes = []
        for c in self.depot.lister_concours({"categorie": "automatisable", "statut": "actif"}):
            parts = self.depot.participations(cid=c["id"])
            actives = [p for p in parts if p["statut"] not in ("annulee", "echec")]
            autos = [p for p in parts if p["methode"] == "automatique"]
            derniere = ""
            if autos:
                p = autos[0]
                derniere = f"{format_horodatage_fr(p['horodatage'])} — {libelle('participation', p['statut'])}"
                if p.get("notes"):
                    derniere += f" ({p['notes'][:60]})"
            lignes.append((c["id"], (
                c["titre"], c.get("organisateur") or "", c.get("lot_description") or "", euros(c.get("valeur_estimee")),
                date_fr(c.get("date_limite")), c.get("url_participation") or c["url"],
                f"BE : {libelle('tri', c['eligible_belgique'])}, gratuit : {libelle('tri', c['gratuit'])}",
                "Vérifié" if c.get("verifie_par_utilisateur") else "Non vérifié",
                "Formulaire web" if c.get("methode_autorisee") == "formulaire_http" else "—",
                f"{len(actives)} / {c['nb_participations_autorisees']} {libelle('periode', c['periode_participation'])}",
                derniere), _tags_concours(c)))
        self.tableau.remplir(lignes)

    def ecrire(self, texte: str):
        self.sortie.delete("1.0", "end")
        self.sortie.insert("1.0", texte)

    def lancer(self, simulation: bool):
        ids = self.tableau.ids_selectionnes()
        if not ids:
            messagebox.showinfo("Sélection", "Sélectionnez au moins un concours.", parent=self)
            return
        if not simulation and not demander_confirmation(
                self, "Confirmer l'envoi", f"Envoyer {len(ids)} participation(s) avec VOS informations de profil ?\n\n"
                                           "Seuls les concours autorisant l'automatisation sont traités ; tout doute renvoie "
                                           "le concours vers l'onglet manuel."):
            return
        self.app.participer(ids, simulation)

    def tous(self):
        ids = [c["id"] for c in self.depot.lister_concours({"categorie": "automatisable", "statut": "actif"})]
        if not ids:
            messagebox.showinfo("Rien à faire", "Aucun concours en automatisation autorisée.", parent=self)
            return
        if demander_confirmation(self, "Confirmer l'envoi", f"Participer automatiquement à {len(ids)} concours autorisé(s) ?\n"
                                                           "Les limites quotidiennes et par concours sont appliquées."):
            self.app.participer(ids, False)

    def vers_manuel(self):
        for cid in self.tableau.ids_selectionnes():
            self.depot.ajouter_motif(cid, "formulaire_non_reconnu")
            self.depot.journaliser("info", "manuel", "Renvoyé manuellement vers l'onglet manuel", cid)
        self.app.rafraichir_tout()

    def ouvrir(self):
        cid = self.tableau.id_selectionne()
        if cid:
            c = self.depot.concours(cid)
            ouvrir_url(c.get("url_participation") or c["url"], self)


# =================================================================== à faire manuellement
class OngletManuel(OngletBase):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        haut = self.barre()
        ttk.Label(haut, text="Concours nécessitant votre intervention", style="Titre.TLabel").pack(side="left")
        self.v_tous = tk.BooleanVar(value=False)
        ttk.Checkbutton(haut, text="Afficher aussi les tâches traitées / expirées", variable=self.v_tous,
                        command=self.rafraichir).pack(side="right")
        panneau = ttk.PanedWindow(self, orient="horizontal")
        panneau.pack(fill="both", expand=True)
        gauche = ttk.Frame(panneau)
        self.tableau = Tableau(gauche, [("prio", "Priorité", 75), ("titre", "Concours", 260), ("lot", "Lot", 170),
                                        ("valeur", "Valeur", 85), ("date", "Date limite", 90), ("jours", "Reste", 70),
                                        ("motif", "Motif", 300), ("etat", "État", 80)], hauteur=20)
        self.tableau.pack(fill="both", expand=True)
        self.tableau.lier_selection(self.afficher_detail)
        self.tableau.lier_double_clic(self.ouvrir)
        panneau.add(gauche, weight=3)
        droite = ttk.Frame(panneau, padding=(10, 0, 0, 0))
        panneau.add(droite, weight=2)
        self.lbl_titre = ttk.Label(droite, text="Sélectionnez une tâche", font=("Segoe UI", 12, "bold"), wraplength=520)
        self.lbl_titre.pack(anchor="w")
        self.lbl_info = ttk.Label(droite, wraplength=520, justify="left")
        self.lbl_info.pack(anchor="w", pady=4)
        self.lbl_url = tk.Label(droite, fg=COULEURS["accent"], cursor="hand2", bg=COULEURS["fond"], wraplength=480,
                                justify="left", font=("Segoe UI", 9, "underline"))
        self.lbl_url.pack(anchor="w")
        self.lbl_url.bind("<Button-1>", lambda e: self.ouvrir())
        boutons = ttk.Frame(droite)
        boutons.pack(fill="x", pady=8)
        ttk.Button(boutons, text="Participer avec mon profil…", style="Accent.TButton", command=self.assister).grid(
            row=2, column=0, columnspan=3, sticky="we", padx=2, pady=2)
        ttk.Button(boutons, text="Ouvrir le concours", command=self.ouvrir).grid(row=0, column=0, sticky="we", padx=2, pady=2)
        ttk.Button(boutons, text="J'ai participé…", style="Succes.TButton", command=self.participe).grid(row=0, column=1, sticky="we", padx=2, pady=2)
        ttk.Button(boutons, text="Marquer comme traité", command=self.traite).grid(row=0, column=2, sticky="we", padx=2, pady=2)
        ttk.Button(boutons, text="Enregistrer les notes", command=self.enregistrer_notes).grid(row=1, column=0, sticky="we", padx=2, pady=2)
        ttk.Button(boutons, text="Fiche du concours", command=lambda: self.fiche(self._cid())).grid(row=1, column=1, sticky="we", padx=2, pady=2)
        ligne = ttk.Frame(boutons)
        ligne.grid(row=1, column=2, sticky="we", padx=2)
        ttk.Label(ligne, text="Priorité :").pack(side="left")
        self.v_prio = tk.StringVar()
        cb = ttk.Combobox(ligne, textvariable=self.v_prio, values=["Haute", "Normale", "Basse"], state="readonly", width=9)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.enregistrer_notes())
        for col in range(3):
            boutons.columnconfigure(col, weight=1)
        ttk.Label(droite, text="Motif de l'intervention :", font=POLICE_GRAS).pack(anchor="w", pady=(4, 0))
        self.lbl_motif = ttk.Label(droite, wraplength=520, foreground=COULEURS["orange"])
        self.lbl_motif.pack(anchor="w")
        ttk.Label(droite, text="Notes :", font=POLICE_GRAS).pack(anchor="w", pady=(6, 0))
        self.notes = tk.Text(droite, height=3, wrap="word", relief="solid", borderwidth=1, bg="white")
        self.notes.pack(fill="x")
        ttk.Label(droite, text="Étapes à accomplir :", font=POLICE_GRAS).pack(anchor="w", pady=(6, 0))
        self.etapes = tk.Text(droite, height=8, wrap="word", relief="solid", borderwidth=1, bg="white")
        self.etapes.pack(fill="both", expand=True)
        self._taches = {}

    def _tache(self):
        tid = self.tableau.id_selectionne()
        return self._taches.get(tid) if tid else None

    def _cid(self):
        t = self._tache()
        return t["concours_id"] if t else None

    def rafraichir(self):
        taches = self.depot.taches(None if self.v_tous.get() else "a_faire")
        self._taches = {t["id"]: t for t in taches}
        etat = {"a_faire": "À faire", "traitee": "Traitée", "expiree": "Expirée"}
        lignes = []
        for t in taches:
            tags = ("gris",) if t["statut"] != "a_faire" else (("urgent",) if t["priorite"] == 1 else ())
            lignes.append((t["id"], (libelle("priorite", t["priorite"]), t["titre"], t.get("lot_description") or "",
                                     euros(t.get("valeur_estimee")), date_fr(t.get("date_limite")),
                                     texte_jours(t.get("date_limite")), t["motif"], etat[t["statut"]]), tags))
        self.tableau.remplir(lignes)
        self.afficher_detail()

    def selectionner_concours(self, cid):
        for tid, t in self._taches.items():
            if t["concours_id"] == cid:
                self.tableau.arbre.selection_set(str(tid))
                self.tableau.arbre.see(str(tid))
                break

    def afficher_detail(self):
        t = self._tache()
        self.etapes.configure(state="normal")
        self.etapes.delete("1.0", "end")
        self.notes.delete("1.0", "end")
        if not t:
            self.lbl_titre.configure(text="Sélectionnez une tâche")
            for w in (self.lbl_info, self.lbl_url, self.lbl_motif):
                w.configure(text="")
            self.etapes.configure(state="disabled")
            return
        self.lbl_titre.configure(text=t["titre"])
        self.lbl_info.configure(text=f"Lot : {t.get('lot_description') or '—'}\nValeur estimée : {euros(t.get('valeur_estimee')) or 'inconnue'}"
                                     f"\nDate limite : {date_fr(t.get('date_limite')) or 'inconnue'} {('(' + texte_jours(t.get('date_limite')) + ')') if t.get('date_limite') else ''}"
                                     f"\nOrganisateur : {t.get('organisateur') or '—'}")
        self.lbl_url.configure(text=t.get("url_participation") or t["url"])
        self.lbl_motif.configure(text=t["motif"])
        self.etapes.insert("1.0", "\n".join(f"{i}. {e}" for i, e in enumerate(t["etapes"], 1)))
        self.etapes.configure(state="disabled")
        self.notes.insert("1.0", t.get("notes") or "")
        self.v_prio.set(libelle("priorite", t["priorite"]))

    def ouvrir(self):
        t = self._tache()
        if t:
            self.depot.marquer_vu(t["concours_id"])
            ouvrir_url(t.get("url_participation") or t["url"], self)

    def assister(self):
        """Ouvre le formulaire dans Chancelio ; l'utilisateur vérifie et envoie lui-même."""
        t = self._tache()
        if not t or not ouvrir_coffre(self, self.depot):
            return
        if not assistant.disponible():
            messagebox.showinfo("Participation assistée", "Le composant PySide6 n'est pas installé.", parent=self)
            return
        cid = t["concours_id"]
        demande = self.proteger(assistant.preparer, self.depot, cid)
        if demande:
            self.depot.marquer_vu(cid)
            self.app.executer_fond("Participation assistée",
                                   lambda p: assistant.enregistrer(self.depot, cid, assistant.ouvrir_fenetre(demande)))

    def participe(self):
        t = self._tache()
        if not t:
            return
        try:
            self.depot.verifier_participation_possible(t["concours_id"], "manuelle")
        except ErreurMetier as e:
            messagebox.showwarning("Participation impossible", str(e), parent=self)
            return
        if self.proteger(lambda: DialogueParticipation(self, self.depot, t["concours_id"]).afficher()):
            self.app.rafraichir_tout()

    def traite(self):
        t = self._tache()
        if t and t["statut"] == "a_faire":
            self.depot.marquer_tache_traitee(t["id"], self.notes.get("1.0", "end").strip())
            self.app.rafraichir_tout()

    def enregistrer_notes(self):
        t = self._tache()
        if t:
            prio = {"Haute": 1, "Normale": 2, "Basse": 3}.get(self.v_prio.get())
            self.depot.modifier_tache(t["id"], notes=self.notes.get("1.0", "end").strip(), priorite=prio)
            self.rafraichir()


# =================================================================== participations
class OngletParticipations(OngletBase):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        b = self.barre()
        ttk.Label(b, text="Statut :").pack(side="left")
        self.v_statut = tk.StringVar(value="")
        cb = ttk.Combobox(b, textvariable=self.v_statut, state="readonly", width=14,
                          values=[""] + [libelle("participation", s) for s in
                                         ("en_attente", "confirmee", "a_verifier", "gagnee", "perdue", "annulee", "echec")])
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.rafraichir())
        ttk.Button(b, text="Modifier…", command=self.modifier).pack(side="left", padx=(12, 4))
        ttk.Button(b, text="Déclarer le résultat…", style="Accent.TButton", command=self.resultat).pack(side="left", padx=4)
        ttk.Button(b, text="E-mails des organisateurs…", command=self.courriels).pack(side="left", padx=4)
        ttk.Button(b, text="Annuler la participation", command=self.annuler).pack(side="left", padx=4)
        ttk.Button(b, text="Ouvrir le concours", command=self.ouvrir).pack(side="left", padx=4)
        self.tableau = Tableau(self, [
            ("date", "Date et heure", 130), ("titre", "Concours", 280), ("methode", "Méthode", 90), ("statut", "Statut", 95),
            ("conf", "Confirmation", 90), ("ref", "Référence", 120), ("nb", "N° / autorisées", 110),
            ("res", "Résultats prévus", 110), ("resultat", "Résultat", 90), ("preuve", "Preuve / notes", 300)], hauteur=20)
        self.tableau.pack(fill="both", expand=True)
        self.tableau.lier_double_clic(self.modifier)
        ttk.Label(self, style="Doux.TLabel", wraplength=1200,
                  text="Une participation ne passe en « Confirmée » qu'avec une confirmation ou une référence ; « Gagnée » exige "
                       "une preuve. Les participations « À vérifier » bloquent tout nouvel envoi automatique pour ce concours.").pack(side="bottom", anchor="w", pady=4)
        self.tableau.pack_forget()
        self.tableau.pack(fill="both", expand=True)

    def rafraichir(self):
        statut = cle_depuis_libelle("participation", self.v_statut.get()) if self.v_statut.get() else None
        lignes = []
        for p in self.depot.participations(statut=statut):
            preuve = ""
            if p.get("preuve_resultat"):
                preuve = "Preuve du gain : " + p["preuve_resultat"][:80]
            elif p.get("preuve"):
                try:
                    pj = json.loads(p["preuve"])
                    origine = f"HTTP {pj['http']}" if pj.get("http") else pj.get("origine") or "preuve"
                    preuve = f"{origine} — « {pj.get('message_trouve') or pj.get('confirmation') or 'aucun message reconnu'} »"
                except (TypeError, ValueError):
                    preuve = p["preuve"][:80]
            if p.get("notes"):
                preuve = (preuve + " · " if preuve else "") + p["notes"][:120]
            tags = ("urgent",) if p["statut"] == "a_verifier" else (("auto",) if p["statut"] == "gagnee" else
                                                                     (("gris",) if p["statut"] in ("annulee", "echec", "perdue") else ()))
            lignes.append((p["id"], (format_horodatage_fr(p["horodatage"]), p["titre"], p["methode"],
                                     libelle("participation", p["statut"]), "oui" if p["confirmation_recue"] else "non",
                                     p.get("reference_confirmation") or "",
                                     f"{p['numero']} / {p['nb_participations_autorisees']} {libelle('periode', p['periode_participation'])}",
                                     date_fr(p.get("date_resultats_prevue")),
                                     {"gagne": "Gagné", "perdu": "Perdu"}.get(p.get("resultat"), ""), preuve), tags))
        self.tableau.remplir(lignes)

    def courriels(self):
        DialogueCourriels(self, self.app).afficher()

    def _p(self):
        pid = self.tableau.id_selectionne()
        if pid is None:
            messagebox.showinfo("Sélection", "Sélectionnez une participation.", parent=self)
        return pid

    def modifier(self):
        pid = self._p()
        if pid:
            p = self.depot.participation(pid)
            if p["statut"] in ("gagnee", "perdue"):
                messagebox.showinfo("Résultat déjà déclaré", "Le résultat de cette participation est déjà enregistré.", parent=self)
                return
            if self.proteger(lambda: DialogueParticipation(self, self.depot, p["concours_id"], pid).afficher()):
                self.app.rafraichir_tout()

    def resultat(self):
        pid = self._p()
        if pid:
            p = self.depot.participation(pid)
            if p["statut"] in ("gagnee", "perdue", "annulee", "echec"):
                messagebox.showinfo("Impossible", "Cette participation a déjà un résultat ou n'est pas valide.", parent=self)
                return
            lot = DialogueResultat(self, self.depot, pid).afficher()
            if lot:
                if isinstance(lot, int) and lot is not True:
                    messagebox.showinfo("Félicitations", "Gain enregistré. Le lot a été ajouté à l'onglet « Lots et revente » "
                                                         "(statut : à recevoir).", parent=self)
                self.app.rafraichir_tout()

    def annuler(self):
        pid = self._p()
        if pid and demander_confirmation(self, "Annuler", "Marquer cette participation comme annulée ?"):
            self.proteger(self.depot.modifier_participation, pid, **{"statut": "annulee"})
            self.app.rafraichir_tout()

    def ouvrir(self):
        pid = self._p()
        if pid:
            c = self.depot.concours(self.depot.participation(pid)["concours_id"])
            ouvrir_url(c.get("url_participation") or c["url"], self)


# =================================================================== lots et revente
class OngletLots(OngletBase):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        resume = ttk.Frame(self)
        resume.pack(fill="x", pady=(0, 8))
        self.cartes = {}
        for i, (cle, titre, style) in enumerate([
                ("valeur_commerciale_totale", "Valeur commerciale des lots (théorique)", "KPI"),
                ("valeur_revente_en_attente", "Revente estimée des lots non vendus (non encaissée)", "KPI"),
                ("encaisse", "Argent réellement encaissé (ventes conclues)", "KPIVert")]):
            carte = ttk.Frame(resume, style="Carte.TFrame", padding=(12, 8))
            carte.grid(row=0, column=i, sticky="nsew", padx=4)
            lbl = ttk.Label(carte, text="—", style=f"{style}.TLabel")
            lbl.pack(anchor="w")
            ttk.Label(carte, text=titre, style="CarteDoux.TLabel").pack(anchor="w")
            self.cartes[cle] = lbl
            resume.columnconfigure(i, weight=1)
        b = self.barre()
        ttk.Button(b, text="Nouveau lot…", command=self.nouveau).pack(side="left")
        ttk.Button(b, text="Modifier…", command=self.modifier).pack(side="left", padx=4)
        ttk.Button(b, text="Enregistrer une vente…", style="Accent.TButton", command=self.vente).pack(side="left", padx=4)
        ttk.Button(b, text="Ouvrir l'annonce", command=self.annonce).pack(side="left", padx=4)
        self.tableau = Tableau(self, [
            ("nom", "Lot", 220), ("concours", "Concours", 200), ("valeur", "Valeur comm.", 95), ("revente", "Revente réaliste", 105),
            ("recu", "Reçu le", 85), ("etat", "État", 120), ("frais", "Frais", 70), ("statut", "Statut", 90),
            ("prix", "Prix de vente", 95), ("fp", "Frais plateforme", 100), ("net", "Montant net", 95),
            ("plateforme", "Plateforme", 110), ("annonce", "Annonce", 200)], hauteur=16)
        self.tableau.pack(fill="both", expand=True)
        self.tableau.lier_double_clic(self.modifier)

    def rafraichir(self):
        bilan = self.depot.bilan_lots()
        for cle, lbl in self.cartes.items():
            lbl.configure(text=euros(bilan[cle]) or "0,00 €")
        self.tableau.remplir([(l["id"], (
            l["nom"], l.get("concours") or "", euros(l.get("valeur_commerciale")), euros(l.get("valeur_revente")),
            date_fr(l.get("date_reception")), l.get("etat") or "", euros(l.get("frais")), libelle("lot", l["statut"]),
            euros(l.get("prix_vente")), euros(l.get("frais_plateforme")), euros(l.get("montant_net")) if l["statut"] == "vendu" else "",
            l.get("plateforme") or "", l.get("url_annonce") or ""),
            ("auto",) if l["statut"] == "vendu" else ()) for l in self.depot.lots()])

    def nouveau(self):
        if self.proteger(lambda: DialogueLot(self, self.depot).afficher()):
            self.app.rafraichir_tout()

    def modifier(self):
        lid = self.tableau.id_selectionne()
        if lid and self.proteger(lambda: DialogueLot(self, self.depot, lid).afficher()):
            self.app.rafraichir_tout()

    def vente(self):
        lid = self.tableau.id_selectionne()
        if lid is None:
            messagebox.showinfo("Sélection", "Sélectionnez un lot.", parent=self)
            return
        if self.proteger(lambda: DialogueVente(self, self.depot, lid).afficher()) is not None:
            self.app.rafraichir_tout()

    def annonce(self):
        lid = self.tableau.id_selectionne()
        if lid:
            r = self.depot.revente(lid)
            ouvrir_url(r.get("url_annonce") if r else None, self)


# =================================================================== paramètres
class OngletParametres(OngletBase):
    CHAMPS = [
        ("pays_residence", "Pays de résidence", ["Belgique", "France", "Luxembourg", "Pays-Bas", "Suisse"]),
        ("langue", "Langue de l'interface", ["fr"]),
        ("frequence_actualisation_heures", "Découverte automatique toutes les … heures (0 = jamais)", None),
        ("frequence_courriels_heures", "Lecture des e-mails toutes les … heures (0 = jamais)", None),
        ("max_elements_par_source", "Éléments lus par source et par découverte", None),
        ("max_participations_jour", "Participations automatiques maximum par jour", None),
        ("delai_min_par_site_s", "Délai minimum entre deux requêtes vers un même site (s)", None),
        ("max_requetes_par_site_heure", "Requêtes maximum par site et par heure", None),
        ("delai_entre_participations_s", "Délai entre deux participations automatiques (s)", None),
    ]

    def __init__(self, parent, app):
        super().__init__(parent, app)
        haut = ttk.Frame(self)
        haut.pack(fill="x")
        g = ttk.LabelFrame(haut, text="Réglages", padding=8)
        g.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.vars = {}
        for i, (cle, lib, options) in enumerate(self.CHAMPS):
            ttk.Label(g, text=lib).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar()
            w = ttk.Combobox(g, textvariable=v, values=options, state="readonly", width=12) if options else ttk.Entry(g, textvariable=v, width=10)
            w.grid(row=i, column=1, sticky="w", padx=6)
            self.vars[cle] = v
        self.v_notif = tk.BooleanVar()
        self.v_sauv = tk.BooleanVar()
        n = len(self.CHAMPS)
        ttk.Checkbutton(g, text="Notifications locales (fin de découverte, échéances)", variable=self.v_notif).grid(row=n, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(g, text="Sauvegarde automatique quotidienne de la base", variable=self.v_sauv).grid(row=n + 1, column=0, columnspan=2, sticky="w")
        ttk.Label(g, style="Doux.TLabel", wraplength=520,
                  text="Aucune dépense n'est jamais engagée : l'application refuse les concours payants et n'utilise aucun service payant.").grid(row=n + 2, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Button(g, text="Enregistrer les réglages", style="Accent.TButton", command=self.enregistrer).grid(row=n + 3, column=0, sticky="w", pady=4)

        d = ttk.LabelFrame(haut, text="Données et sécurité", padding=8)
        d.pack(side="left", fill="both", expand=True)
        for texte, cmd in [("Mon profil de participant (chiffré)…", self.ouvrir_profil),
                           ("Mon compte Google (e-mails de confirmation)…", self.compte_google),
                           ("IA facultative…", self.reglages_ia),
                           ("Phrase secrète du coffre…", self.phrase_secrete),
                           ("Sauvegarder la base maintenant", self.sauvegarder),
                           ("Restaurer une sauvegarde…", self.restaurer),
                           ("Exporter en CSV (tableur)", self.export_csv),
                           ("Exporter en JSON", self.export_json),
                           ("Ouvrir le dossier des données", self.ouvrir_dossier)]:
            ttk.Button(d, text=texte, command=cmd).pack(fill="x", pady=2)
        self.lbl_donnees = ttk.Label(d, style="Doux.TLabel", wraplength=760)
        self.lbl_donnees.pack(anchor="w", pady=6)

        s = ttk.LabelFrame(self, text="Sources de recherche", padding=8)
        s.pack(fill="both", expand=True, pady=(8, 0))
        haut.pack_configure(side="top")
        bs = ttk.Frame(s)
        bs.pack(fill="x", pady=(0, 6))
        ttk.Button(bs, text="Ajouter une source…", command=self.ajouter_source).pack(side="left")
        ttk.Button(bs, text="Modifier…", command=self.modifier_source).pack(side="left", padx=4)
        ttk.Button(bs, text="Activer / désactiver", command=self.basculer_source).pack(side="left", padx=4)
        ttk.Button(bs, text="Lancer cette source", command=self.lancer_source).pack(side="left", padx=4)
        ttk.Button(bs, text="Supprimer", command=self.supprimer_source).pack(side="left", padx=4)
        self.sources = Tableau(s, [("nom", "Nom", 260), ("type", "Type", 60), ("url", "URL", 330), ("actif", "Active", 60),
                                   ("fiab", "Fiabilité", 70), ("derniere", "Dernière lecture", 130), ("etat", "Résultat", 260)], hauteur=6)
        self.sources.pack(fill="both", expand=True)
        self.sources.lier_double_clic(self.modifier_source)

    def rafraichir(self):
        p = self.depot.parametres()
        for cle, v in self.vars.items():
            v.set(p.get(cle, ""))
        self.v_notif.set(p.get("notifications") == "1")
        self.v_sauv.set(p.get("sauvegarde_auto") == "1")
        from .. import chemins
        self.lbl_donnees.configure(text=f"Dossier des données : {chemins.dossier_donnees()}\n"
                                        f"Dernière sauvegarde auto : {format_horodatage_fr(p.get('derniere_sauvegarde_auto')) or 'aucune'}\n"
                                        f"Dernière découverte : {format_horodatage_fr(p.get('derniere_decouverte')) or 'jamais'}")
        self.sources.remplir([(s["id"], (s["nom"], s["type"], s.get("url") or "(interne)", "oui" if s["actif"] else "non",
                                         s["fiabilite"], format_horodatage_fr(s.get("derniere_execution")),
                                         s.get("derniere_erreur") or s.get("dernier_statut") or ""),
                               ("gris",) if not s["actif"] else (("urgent",) if s.get("derniere_erreur") else ()))
                              for s in self.depot.sources()])

    def enregistrer(self):
        bornes = {"frequence_actualisation_heures": (0, 720), "frequence_courriels_heures": (0, 720), "max_elements_par_source": (1, 500),
                  "max_participations_jour": (0, 500), "delai_min_par_site_s": (1, 3600),
                  "max_requetes_par_site_heure": (1, 3600), "delai_entre_participations_s": (5, 3600)}
        valeurs = {}
        for cle, v in self.vars.items():
            val = v.get().strip()
            if cle in bornes:
                try:
                    n = int(val)
                except ValueError:
                    messagebox.showerror("Réglage invalide", f"Valeur entière attendue : {dict((c, l) for c, l, _ in self.CHAMPS)[cle]}", parent=self)
                    return
                mini, maxi = bornes[cle]
                if not mini <= n <= maxi:
                    messagebox.showerror("Réglage invalide", f"{dict((c, l) for c, l, _ in self.CHAMPS)[cle]} : entre {mini} et {maxi}.", parent=self)
                    return
                val = str(n)
            valeurs[cle] = val
        for cle, val in valeurs.items():
            self.depot.definir_parametre(cle, val)
        self.depot.definir_parametre("notifications", "1" if self.v_notif.get() else "0")
        self.depot.definir_parametre("sauvegarde_auto", "1" if self.v_sauv.get() else "0")
        self.depot.journaliser("info", "parametres", "Réglages enregistrés")
        messagebox.showinfo("Réglages", "Réglages enregistrés.", parent=self)
        self.rafraichir()

    def reglages_ia(self):
        if DialogueIA(self, self.app).afficher():
            self.app.rafraichir_tout()

    def compte_google(self):
        if ouvrir_coffre(self, self.depot):
            DialogueCompteGoogle(self, self.app).afficher()

    def phrase_secrete(self):
        coffre = CoffreSecrets(self.depot.base)
        if coffre.etat() == "verrouille" and not ouvrir_coffre(self, self.depot):
            if messagebox.askyesno("Phrase oubliée ?", "Effacer définitivement le profil chiffré pour repartir avec une nouvelle "
                                   "phrase ?\n\nTes concours, participations et gains sont conservés.", default="no",
                                   icon="warning", parent=self):
                self.depot.base.sauvegarder()
                coffre.tout_effacer()
            else:
                return
        if DialoguePhrase(self, self.depot).afficher():
            messagebox.showinfo("Phrase secrète", "Phrase secrète enregistrée. Garde-la en lieu sûr.", parent=self)

    def sauvegarder(self):
        chemin = self.depot.base.sauvegarder()
        self.depot.journaliser("info", "sauvegarde", f"Sauvegarde manuelle : {chemin.name}")
        messagebox.showinfo("Sauvegarde", f"Sauvegarde créée :\n{chemin}", parent=self)
        self.rafraichir()

    def restaurer(self):
        from .. import chemins
        if self.app.tache_en_cours:
            messagebox.showwarning("Patientez", "Une tâche est en cours. Attendez sa fin avant de restaurer.", parent=self)
            return
        f = filedialog.askopenfilename(parent=self, initialdir=str(chemins.dossier_sauvegardes()), title="Sauvegarde à restaurer",
                                       filetypes=[("Base SQLite", "*.db"), ("Tous", "*.*")])
        if not f:
            return
        if not demander_confirmation(self, "Restaurer", "Remplacer les données actuelles par cette sauvegarde ?\n"
                                                        "(Une copie de sécurité de l'état actuel est faite avant.)"):
            return
        try:
            securite = self.depot.base.restaurer(f)
        except Exception as e:
            messagebox.showerror("Restauration impossible", str(e), parent=self)
            return
        self.depot.journaliser("avertissement", "sauvegarde", f"Base restaurée depuis {os.path.basename(f)}")
        messagebox.showinfo("Restauration", f"Restauration terminée.\nCopie de sécurité : {securite}", parent=self)
        self.app.rafraichir_tout()

    def export_csv(self):
        d = self.depot.exporter_csv()
        messagebox.showinfo("Export", f"Fichiers CSV créés dans :\n{d}", parent=self)

    def export_json(self):
        f = self.depot.exporter_json()
        messagebox.showinfo("Export", f"Fichier créé :\n{f}", parent=self)

    def ouvrir_dossier(self):
        from .. import chemins
        os.startfile(str(chemins.dossier_donnees()))

    def ajouter_source(self):
        if self.proteger(lambda: DialogueSource(self, self.depot).afficher()):
            self.rafraichir()

    def modifier_source(self):
        sid = self.sources.id_selectionne()
        if sid is None:
            return
        s = self.depot.source(sid)
        if s["type"] in ("manuel", "import"):
            messagebox.showinfo("Source interne", "Cette source interne n'est pas modifiable.", parent=self)
            return
        if self.proteger(lambda: DialogueSource(self, self.depot, sid).afficher()):
            self.rafraichir()

    def basculer_source(self):
        sid = self.sources.id_selectionne()
        if sid:
            s = self.depot.source(sid)
            self.depot.modifier_source(sid, actif=0 if s["actif"] else 1)
            self.rafraichir()

    def lancer_source(self):
        sid = self.sources.id_selectionne()
        if sid:
            s = self.depot.source(sid)
            if s["type"] not in ("rss", "page"):
                return
            if not s["actif"]:
                messagebox.showinfo("Source inactive", "Activez d'abord cette source.", parent=self)
                return
            self.app.lancer_decouverte([sid])

    def supprimer_source(self):
        sid = self.sources.id_selectionne()
        if sid and demander_confirmation(self, "Supprimer", "Supprimer cette source ? Les concours déjà trouvés sont conservés."):
            self.proteger(self.depot.supprimer_source, sid)
            self.rafraichir()


# =================================================================== journal
class OngletJournal(OngletBase):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        b = self.barre()
        ttk.Label(b, text="Niveau :").pack(side="left")
        self.v_niveau = tk.StringVar(value="")
        cb = ttk.Combobox(b, textvariable=self.v_niveau, values=["", "info", "avertissement", "erreur"], state="readonly", width=14)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.rafraichir())
        ttk.Button(b, text="Actualiser", command=self.rafraichir).pack(side="left", padx=4)
        ttk.Label(b, text="Les secrets et données personnelles sont masqués dans le journal.", style="Doux.TLabel").pack(side="right")
        self.tableau = Tableau(self, [("date", "Date", 130), ("niveau", "Niveau", 100), ("cat", "Catégorie", 110),
                                      ("msg", "Message", 800), ("cid", "Concours n°", 90)], hauteur=24)
        self.tableau.pack(fill="both", expand=True)
        self.tableau.lier_double_clic(lambda: self._fiche())

    def _fiche(self):
        s = self.tableau.selection()
        if s:
            cid = self.tableau.arbre.set(s[0], "cid")
            if cid:
                self.fiche(int(cid))

    def rafraichir(self):
        self.tableau.remplir([(h["id"], (format_horodatage_fr(h["horodatage"]), h["niveau"], h["categorie"], h["message"],
                                         h.get("concours_id") or ""),
                               ("urgent",) if h["niveau"] == "erreur" else ())
                              for h in self.depot.historique(800, self.v_niveau.get() or None)])
