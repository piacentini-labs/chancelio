"""Fenêtre principale : onglets, tâches de fond non bloquantes, arrêt d'urgence, planificateur."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
import traceback
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

from .. import NOM_APPLICATION, VERSION, journal
from ..coffre import CoffreSecrets
from ..comptes import CompteGoogle
from ..courriels import LecteurCourriels
from ..decouverte import Decouverte
from ..depot import Depot, ErreurMetier
from ..ia import LOT_MAX, AssistantIA
from ..participation_auto import MoteurParticipation
from ..reseau import ClientHTTP
from .composants import COULEURS, Notification, appliquer_style
from .dialogues import ouvrir_coffre
from .onglets import (OngletAuto, OngletDecouverte, OngletJournal, OngletLots, OngletManuel, OngletParametres,
                      OngletParticipations, OngletTableauBord)

log = journal.logger("interface")


class Application(tk.Tk):
    def __init__(self, depot: Depot | None = None):
        super().__init__()
        self.title(f"{NOM_APPLICATION} {VERSION} — concours gratuits (Belgique)")
        # Taille adaptée à l'échelle d'affichage Windows (125 %, 150 %…)
        echelle = max(1.0, self.winfo_fpixels("1i") / 96)
        larg = min(int(1420 * echelle), int(self.winfo_screenwidth() * 0.95))
        haut = min(int(880 * echelle), int(self.winfo_screenheight() * 0.90))
        self.geometry(f"{larg}x{haut}+{max(0, (self.winfo_screenwidth() - larg) // 2)}+10")
        self.minsize(int(1000 * min(echelle, 1.3)), int(620 * min(echelle, 1.3)))
        if self.winfo_screenwidth() <= larg * 1.02:
            try:
                self.state("zoomed")
            except tk.TclError:
                pass
        appliquer_style(self)
        self.report_callback_exception = self._erreur_tk
        self.depot = depot or Depot()
        self.client = ClientHTTP(self.depot)
        self.decouverte = Decouverte(self.depot, self.client)
        self.file_ui: queue.Queue = queue.Queue()
        self.tache_en_cours: str | None = None

        barre = ttk.Frame(self, padding=(8, 6))
        barre.pack(side="bottom", fill="x")
        self.onglets_widget = ttk.Notebook(self)
        self.onglets_widget.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.onglets = {}
        for cle, titre, classe in [("tableau", "Tableau de bord", OngletTableauBord),
                                   ("decouverte", "Découverte des concours", OngletDecouverte),
                                   ("auto", "Automatisation autorisée", OngletAuto),
                                   ("manuel", "À faire manuellement", OngletManuel),
                                   ("participations", "Mes participations", OngletParticipations),
                                   ("lots", "Lots et revente", OngletLots),
                                   ("parametres", "Paramètres", OngletParametres),
                                   ("journal", "Journal", OngletJournal)]:
            o = classe(self.onglets_widget, self)
            self.onglets_widget.add(o, text=titre)
            self.onglets[cle] = o
        self.onglets_widget.bind("<<NotebookTabChanged>>", lambda e: self._onglet_courant().rafraichir())

        self.lbl_statut = ttk.Label(barre, text="Prêt.", style="Statut.TLabel")
        self.lbl_statut.pack(side="left", fill="x", expand=True)
        self.progression = ttk.Progressbar(barre, length=220, mode="determinate", maximum=1.0)
        self.progression.pack(side="left", padx=8)
        self.lbl_arret = ttk.Label(barre, text="", style="Arret.TLabel")
        self.btn_arret = ttk.Button(barre, text="ARRÊT D'URGENCE", style="Danger.TButton", command=self.basculer_arret)
        self.btn_arret.pack(side="right")
        self._maj_arret()

        self.protocol("WM_DELETE_WINDOW", self.quitter)
        self.after(150, self._traiter_file_ui)
        self.after(300, self._demarrage)

    # ------------------------------------------------------------ utilitaires
    def _onglet_courant(self):
        return self.nametowidget(self.onglets_widget.select())

    def afficher_onglet(self, cle: str):
        self.onglets_widget.select(self.onglets[cle])

    def rafraichir_tout(self):
        for o in self.onglets.values():
            try:
                o.rafraichir()
            except Exception:
                log.exception("Rafraîchissement impossible")

    def statut(self, texte: str, fraction: float | None = None):
        self.lbl_statut.configure(text=texte)
        if fraction is not None:
            self.progression.configure(value=fraction)

    def notifier(self, titre: str, message: str):
        if self.depot.parametre("notifications") == "1":
            try:
                Notification(self, titre, message)
                self.bell()
            except tk.TclError:
                pass

    def _erreur_tk(self, typ, val, tb):
        log.error("Erreur d'interface : %s", "".join(traceback.format_exception(typ, val, tb)))
        if isinstance(val, ErreurMetier):
            messagebox.showwarning("Action impossible", str(val), parent=self)
        else:
            messagebox.showerror("Erreur", f"Une erreur inattendue s'est produite :\n{val}\n\nDétails dans le journal "
                                           "(donnees/journaux/application.log).", parent=self)

    # ------------------------------------------------------------ démarrage
    def _demarrage(self):
        try:
            self.depot.expirer_concours()
            self.depot.recalculer_tout()
            sauvegarde = self.depot.sauvegarde_auto_si_necessaire()
            if sauvegarde:
                log.info("Sauvegarde automatique : %s", sauvegarde)
        except Exception as e:
            log.exception("Démarrage")
            messagebox.showerror("Démarrage", f"Problème au démarrage : {e}", parent=self)
        self.rafraichir_tout()
        echeances = [e for e in self.depot.echeances_proches(2) if not e["nb_part"]]
        if echeances:
            self.notifier("Dates limites proches", f"{len(echeances)} concours se terminent d'ici 2 jours sans participation "
                                                   "enregistrée. Voir le tableau de bord.")
        n_file = self.decouverte.elements_en_attente()
        if n_file:
            self.statut(f"{n_file} élément(s) de découverte en attente (interruption précédente) : « Reprendre la file ».")
        self.after(60_000, self._planificateur)

    def _planificateur(self):
        try:
            freq = self.depot.parametre_int("frequence_actualisation_heures", 12)
            if freq > 0 and not self.tache_en_cours and not self.depot.arret.actif:
                derniere = self.depot.parametre("derniere_decouverte") or ""
                try:
                    trop_vieux = not derniere or datetime.fromisoformat(derniere) < datetime.now() - timedelta(hours=freq)
                except ValueError:
                    trop_vieux = True
                if trop_vieux:
                    self.lancer_decouverte(automatique=True)
            if not self.tache_en_cours and self._courriels_a_lire():
                self.lire_courriels(automatique=True)
        except Exception:
            log.exception("Tâches périodiques")
        finally:
            self.after(60_000, self._planificateur)

    # ------------------------------------------------------------ tâches de fond
    def _traiter_file_ui(self):
        try:
            while True:
                fonction = self.file_ui.get_nowait()
                try:
                    fonction()
                except Exception:
                    log.exception("Mise à jour d'interface")
        except queue.Empty:
            pass
        self.after(150, self._traiter_file_ui)

    def dans_ui(self, fonction):
        self.file_ui.put(fonction)

    def executer_fond(self, nom: str, travail, fin=None) -> bool:
        """Lance `travail(progression)` dans un fil séparé ; l'interface reste utilisable."""
        if self.tache_en_cours:
            messagebox.showinfo("Tâche en cours", f"« {self.tache_en_cours} » est en cours. Patientez ou utilisez l'arrêt d'urgence.",
                                parent=self)
            return False
        self.tache_en_cours = nom
        self.statut(f"{nom}…", 0)

        def progression(message, fraction=None):
            self.dans_ui(lambda: self.statut(message, fraction))

        def corps():
            resultat, erreur = None, None
            try:
                resultat = travail(progression)
            except Exception as e:  # erreurs affichées proprement
                erreur = e
                log.exception("Tâche « %s » interrompue", nom)
            def terminer():
                self.tache_en_cours = None
                self.progression.configure(value=0)
                if erreur is not None:
                    self.statut(f"{nom} : erreur — {erreur}")
                    messagebox.showerror(nom, f"{erreur}", parent=self)
                elif fin:
                    fin(resultat)
                self.rafraichir_tout()
            self.dans_ui(terminer)

        threading.Thread(target=corps, name=nom, daemon=True).start()
        return True

    # ------------------------------------------------------------ actions
    def _arret_bloque(self) -> bool:
        if self.depot.arret.actif:
            messagebox.showwarning("Arrêt d'urgence actif", "L'arrêt d'urgence est actif : désactivez-le pour lancer "
                                                            "des requêtes réseau.", parent=self)
            return True
        return False

    def lancer_decouverte(self, source_ids=None, automatique=False):
        if not automatique and self._arret_bloque():
            return

        def fin(rapport):
            self.statut("Découverte terminée : " + rapport.resume(), 1)
            if rapport.nouveaux or automatique:
                self.notifier("Découverte terminée", rapport.resume())
            if rapport.erreurs and not automatique:
                messagebox.showinfo("Découverte terminée", rapport.resume() + "\n\nProblèmes rencontrés (les autres sources ont "
                                    "été traitées normalement) :\n• " + "\n• ".join(rapport.erreurs[:12]), parent=self)

        self.executer_fond("Découverte des concours", lambda p: self.decouverte.executer(source_ids, p), fin)

    # ------------------------------------------------------------ compte Google
    def _courriels_a_lire(self) -> bool:
        freq = self.depot.parametre_int("frequence_courriels_heures", 6)
        if freq <= 0 or self.depot.arret.actif or not CompteGoogle(self.depot).connecte:
            return False
        if CoffreSecrets(self.depot.base).etat() != "ouvert":
            return False  # jamais de demande de phrase secrète en arrière-plan
        try:
            return datetime.fromisoformat(self.depot.parametre("derniere_lecture_courriels") or "2000-01-01") < (
                datetime.now() - timedelta(hours=freq))
        except ValueError:
            return True

    def connecter_google(self):
        if self._arret_bloque() or not ouvrir_coffre(self, self.depot):
            return

        def fin(_adresse):
            messagebox.showinfo("Compte Google", "Compte connecté en lecture seule.", parent=self)
            self.after(200, self.lire_courriels)

        self.executer_fond("Connexion Google : réponds dans ton navigateur", lambda p: CompteGoogle(self.depot).connecter(), fin)

    def lire_courriels(self, automatique=False):
        if not automatique and (self._arret_bloque() or not ouvrir_coffre(self, self.depot)):
            return
        if not CompteGoogle(self.depot).connecte:
            messagebox.showinfo("Compte Google", "Connecte d'abord ton compte dans Paramètres → Mon compte Google.", parent=self)
            return

        def travail(p):
            try:
                return LecteurCourriels(self.depot).executer(p)
            except ErreurMetier as e:
                if not automatique:
                    raise
                # en arrière-plan : trace dans le journal, nouvel essai à la prochaine échéance
                self.depot.definir_parametre("derniere_lecture_courriels", datetime.now().isoformat(timespec="seconds"))
                self.depot.journaliser("avertissement", "courriels", str(e))
                return None

        def fin(bilan):
            if bilan is None:
                self.statut("Lecture des e-mails impossible : voir le journal.")
                return
            self.statut("E-mails : " + bilan.resume(), 1)
            if bilan.gains or bilan.confirmes or bilan.a_traiter:
                self.notifier("E-mails des organisateurs", bilan.resume())
            elif not automatique:
                messagebox.showinfo("E-mails des organisateurs", bilan.resume(), parent=self)

        self.executer_fond("Lecture des e-mails", travail, fin)

    # ------------------------------------------------------------ IA facultative
    def analyser_ia(self, ids=None):
        ia = AssistantIA(self.depot)
        if self._arret_bloque() or not ia.active:
            return
        if ia.mode == "en_ligne" and not ouvrir_coffre(self, self.depot):
            return
        ids = ids or ia.a_analyser()
        if not ids:
            messagebox.showinfo("IA", "Aucun concours incomplet à lire.", parent=self)
            return

        def fin(r):
            lus, n, rates = r
            texte = f"{lus} concours lu(s), {n} proposition(s) à vérifier." + (f" {rates} non lu(s) : voir le journal." if rates else "")
            self.statut("IA : " + texte, 1)
            messagebox.showinfo("Lecture par l'IA", texte, parent=self)

        self.executer_fond("Lecture par l'IA", lambda p: ia.analyser_plusieurs(ids[:LOT_MAX], p), fin)

    def traiter_file(self):
        if self._arret_bloque():
            return

        def travail(p):
            r = self.decouverte.traiter_file(progression=p)
            self.depot.expirer_concours()
            return r

        self.executer_fond("Reprise de la file de découverte", travail,
                           lambda r: self.statut("File traitée : " + r.resume(), 1))

    def ajouter_url(self, url: str):
        if self.depot.arret.actif:
            cid, cree, msg = self.decouverte.ajouter_url(url, analyser=False)
            self.statut(msg)
            self.rafraichir_tout()
            return

        def fin(res):
            cid, cree, msg = res
            self.statut(msg)
            messagebox.showinfo("Ajout d'une URL", msg, parent=self)

        self.executer_fond("Analyse de l'URL", lambda p: self.decouverte.ajouter_url(url), fin)

    def importer_fichier(self, chemin: str):
        try:
            ajoutees, connues, invalides = self.decouverte.importer_fichier(chemin)
        except (OSError, UnicodeError) as e:
            messagebox.showerror("Import impossible", f"Lecture du fichier impossible : {e}", parent=self)
            return
        msg = f"{ajoutees} URL ajoutée(s) à la file, {connues} déjà connue(s), {len(invalides)} ligne(s) invalide(s)."
        if invalides:
            msg += "\n\nLignes ignorées : " + ", ".join(invalides[:8])
        if ajoutees and not self.depot.arret.actif:
            msg += "\n\nL'analyse des pages démarre en arrière-plan."
            messagebox.showinfo("Import", msg, parent=self)
            self.traiter_file()
        else:
            messagebox.showinfo("Import", msg, parent=self)
            self.rafraichir_tout()

    def actualiser_concours(self, ids):
        if self._arret_bloque():
            return

        def travail(p):
            res = []
            for i, cid in enumerate(ids):
                if self.depot.arret.actif:
                    break
                p(f"Actualisation {i + 1}/{len(ids)}…", i / len(ids))
                res.append(self.decouverte.actualiser(cid))
            self.depot.expirer_concours()
            return res

        self.executer_fond("Actualisation", travail,
                           lambda res: messagebox.showinfo("Actualisation", "\n".join(f"• {r}" for r in res[:15]) or "Rien à faire.",
                                                           parent=self))

    def actualiser_tous(self):
        if self._arret_bloque():
            return
        self.executer_fond("Actualisation des concours connus",
                           lambda p: self.decouverte.actualiser_tous(heures_min=12, progression=p),
                           lambda res: self.statut(f"Actualisation terminée : {len(res)} concours revérifié(s).", 1))

    def participer(self, ids, simulation: bool):
        if self._arret_bloque():
            return
        if not ouvrir_coffre(self, self.depot):
            return
        moteur = MoteurParticipation(self.depot, self.client)

        def travail(p):
            if simulation:
                return [(cid, moteur.participer(cid, simulation=True)) for cid in ids]
            return moteur.participer_lot(ids, p)

        def fin(resultats):
            lignes = []
            for cid, r in resultats:
                c = self.depot.concours(cid)
                lignes.append(f"■ {c['titre'][:70]} → {r.statut.upper()} : {r.message}")
            texte = "\n\n".join(lignes) or "Aucun résultat."
            self.onglets["auto"].ecrire(texte)
            self.statut(f"{'Simulation' if simulation else 'Participation'} terminée ({len(resultats)} concours).", 1)

        self.executer_fond("Simulation" if simulation else "Participations automatiques", travail, fin)

    # ------------------------------------------------------------ arrêt d'urgence
    def basculer_arret(self):
        if self.depot.arret.actif:
            if messagebox.askyesno("Arrêt d'urgence", "Désactiver l'arrêt d'urgence et autoriser à nouveau les requêtes ?", parent=self):
                self.depot.activer_arret_urgence(False)
        else:
            self.depot.activer_arret_urgence(True)
            self.statut("ARRÊT D'URGENCE : toutes les requêtes et participations en cours sont stoppées.")
        self._maj_arret()
        self.rafraichir_tout()

    def _maj_arret(self):
        if self.depot.arret.actif:
            self.btn_arret.configure(text="Désactiver l'arrêt d'urgence", style="TButton")
            self.lbl_arret.configure(text="ARRÊT D'URGENCE ACTIF")
            self.lbl_arret.pack(side="right", padx=8)
        else:
            self.btn_arret.configure(text="ARRÊT D'URGENCE", style="Danger.TButton")
            self.lbl_arret.pack_forget()

    def quitter(self):
        if self.tache_en_cours and not messagebox.askyesno(
                "Quitter", f"« {self.tache_en_cours} » est en cours. Quitter quand même ?\n"
                           "(La découverte reprendra là où elle s'est arrêtée.)", parent=self):
            return
        self.depot.arret.activer()  # stoppe proprement les fils en cours (non persistant)
        try:
            self.depot.base.fermer()
        finally:
            self.destroy()


def lancer():
    journal.configurer()
    try:
        app = Application()
    except Exception as e:
        log.exception("Lancement impossible")
        racine = tk.Tk()
        racine.withdraw()
        messagebox.showerror(NOM_APPLICATION, f"L'application n'a pas pu démarrer :\n{e}")
        raise
    app.mainloop()
