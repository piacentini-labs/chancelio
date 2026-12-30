"""Fenêtre principale : navigation, tâches de fond, planificateur et arrêt d'urgence."""
from __future__ import annotations

import sys
import threading
import traceback
from datetime import datetime, timedelta

from PySide6.QtCore import QEvent, QLockFile, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar, QStackedWidget,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import AUTEUR, NOM_APPLICATION, VERSION, assistant, chemins, courriels, journal
from ..coffre import CoffreSecrets
from ..comptes import CompteGoogle
from ..courriels import LecteurCourriels
from ..decouverte import Decouverte
from ..depot import Depot, ErreurMetier
from ..ia import LOT_MAX, AssistantIA
from ..participation_auto import MoteurParticipation
from ..reseau import ClientHTTP
from ..secrets_locaux import ErreurSecret
from .composants import Avis, Messages, bouton, ouvrir_url, texte
from .dialogues import DialogueParticipation, DialogueProfil, FicheConcours, ouvrir_coffre
from .pages import PAGES
from .theme import Theme, icone, icone_application, logo

log = journal.logger("bureau")


class Application(QMainWindow):
    dans_ui = Signal(object)

    def __init__(self, depot: Depot | None = None):
        super().__init__()
        self.depot = depot or Depot()
        self.client = ClientHTTP(self.depot)
        self.decouverte = Decouverte(self.depot, self.client)
        self.tache_en_cours: str | None = None
        self._quitter = False
        self.setWindowTitle(NOM_APPLICATION)
        self.setWindowIcon(icone_application())
        self.setMinimumSize(900, 600)
        ecran = self.screen().availableGeometry()
        self.resize(min(1320, int(ecran.width() * 0.92)), min(860, int(ecran.height() * 0.9)))
        self.dans_ui.connect(self._executer_ui, Qt.ConnectionType.QueuedConnection)
        self.page_courante = "tableau"
        self._theme()
        self._construire()
        self._zone_horloge()
        self.minuteur = QTimer(self, interval=60_000)
        self.minuteur.timeout.connect(self.planifier)
        QApplication.styleHints().colorSchemeChanged.connect(self._couleurs_systeme)

    # ------------------------------------------------------------ fenêtre
    def _theme(self):
        p = self.depot.parametres()
        Theme.appliquer(QApplication.instance(), p["theme"], self.depot.parametre_int("taille_texte", 100), p["animations"] == "1")

    def _couleurs_systeme(self, *_):
        if self.depot.parametre("theme") == "auto":
            QTimer.singleShot(0, self.reconstruire)

    def reconstruire(self):
        """Redessine tout après un changement d'apparence ou une restauration."""
        ancien = self.takeCentralWidget()  # inutile de lui appliquer le nouveau thème
        if ancien:
            ancien.hide()
            ancien.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self._theme()
        self._construire()
        self.rafraichir()

    def _construire(self):
        centre = QWidget()
        centre.setObjectName("page")
        h = QHBoxLayout(centre)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        lateral = QWidget()
        lateral.setObjectName("lateral")
        lateral.setFixedWidth(Theme.px(232))
        v = QVBoxLayout(lateral)
        v.setContentsMargins(Theme.px(12), Theme.px(16), Theme.px(12), Theme.px(14))
        v.setSpacing(Theme.px(3))
        marque = QHBoxLayout()
        i = QLabel()
        i.setPixmap(logo(Theme.px(34)))
        marque.addWidget(i)
        marque.addWidget(texte(NOM_APPLICATION, "section", False))
        marque.addStretch(1)
        v.addLayout(marque)
        v.addSpacing(Theme.px(14))
        self.pile = QStackedWidget()
        self.pages, self.navigation = {}, {}
        for cle, nom, classe in PAGES:
            self.pages[cle] = classe(self)
            self.pile.addWidget(self.pages[cle])
            b = bouton(nom, lambda c=cle: self.aller(c), "navigation")
            b.setCheckable(True)
            b.setIconSize(QSize(Theme.px(20), Theme.px(20)))
            self.navigation[cle] = b
            v.addWidget(b)
        v.addStretch(1)
        self.b_arret = bouton("", self.basculer_arret, "danger")
        v.addWidget(self.b_arret)
        h.addWidget(lateral)
        droite = QVBoxLayout()
        droite.setContentsMargins(0, 0, 0, 0)
        droite.setSpacing(0)
        self.bandeau = QFrame()
        self.bandeau.setObjectName("bandeau")
        b = QHBoxLayout(self.bandeau)
        b.addWidget(texte("Arrêt d'urgence actif : Chancelio ne se connecte à aucun site.", "danger"), 1)
        b.addWidget(bouton("Reprendre", self.basculer_arret))
        enveloppe = QVBoxLayout()
        enveloppe.setContentsMargins(Theme.px(20), Theme.px(12), Theme.px(20), 0)
        enveloppe.addWidget(self.bandeau)
        droite.addLayout(enveloppe)
        droite.addWidget(self.pile, 1)
        bas = QWidget()
        bas.setObjectName("bas")
        b = QHBoxLayout(bas)
        b.setContentsMargins(Theme.px(20), Theme.px(8), Theme.px(20), Theme.px(8))
        self.l_statut = texte("Prêt.", "doux", False)
        self.l_statut.setMinimumWidth(10)
        self.progression = QProgressBar(textVisible=False, maximum=1000)
        self.progression.setFixedWidth(Theme.px(180))
        self.progression.setAccessibleName("Avancement")
        self.progression.hide()
        b.addWidget(self.l_statut, 1)
        b.addWidget(self.progression)
        droite.addWidget(bas)
        h.addLayout(droite, 1)
        self.setCentralWidget(centre)
        self._maj_arret()
        self.aller(self.page_courante, False)

    def _zone_horloge(self):
        self.horloge = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.horloge = QSystemTrayIcon(icone_application(), self)
            self.horloge.setToolTip(NOM_APPLICATION)
            m = QMenu(self)
            m.addAction("Ouvrir Chancelio", self.montrer)
            m.addAction("Chercher des concours", self.lancer_decouverte)
            m.addSeparator()
            m.addAction("Quitter", self.quitter)
            self.horloge.setContextMenu(m)
            self.horloge.activated.connect(lambda r: r == QSystemTrayIcon.ActivationReason.Trigger and self.montrer())
            self.horloge.messageClicked.connect(lambda: (self.montrer(), self.aller("notifications")))
            self.horloge.show()

    def montrer(self):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def aller(self, cle: str, rafraichir: bool = True):
        self.page_courante = cle
        self.pile.setCurrentWidget(self.pages[cle])
        for c, b in self.navigation.items():
            b.setChecked(c == cle)
            b.setIcon(icone(c, Theme.c["accent_texte" if c == cle else "doux"], 20))
        if rafraichir:
            self.rafraichir()

    def rafraichir(self):
        """Relit la rubrique affichée ; les autres le sont à leur ouverture."""
        try:
            self.pages[self.page_courante].rafraichir()
            n = self.depot.notifications_non_lues()
            self.navigation["notifications"].setText("Notifications" + (f" ({n})" if n else ""))
        except Exception:
            log.exception("Rafraîchissement impossible")

    def statut(self, message: str, fraction: float | None = None):
        self.l_statut.setText(message)
        self.l_statut.setToolTip(message)
        if fraction is not None:
            self.progression.setValue(int(1000 * fraction))

    def avis(self, titre: str, message: str):
        Avis(self, titre, message)

    def notifier(self, titre: str, message: str):
        """Message près de l'horloge si la fenêtre n'est pas devant, sinon dans la fenêtre."""
        if self.depot.parametre("notifications") != "1":
            return
        if self.horloge and not self.isActiveWindow():
            self.horloge.showMessage(titre, message, icone_application())
        elif self.isVisible():
            self.avis(titre, message)

    def proteger(self, fonction, *args, **kw):
        try:
            return fonction(*args, **kw)
        except (ErreurMetier, ErreurSecret, ValueError) as e:
            Messages.alerte(self, "Action impossible", str(e))

    # ------------------------------------------------------- tâches de fond
    def _executer_ui(self, fonction):
        try:
            fonction()
        except Exception:
            log.exception("Mise à jour de l'interface")

    def executer_fond(self, nom: str, travail, fin=None) -> bool:
        """Lance `travail(progression)` dans un fil séparé ; l'interface reste utilisable."""
        if self.tache_en_cours:
            Messages.info(self, "Tâche en cours", f"« {self.tache_en_cours} » est en cours. Patiente ou utilise l'arrêt d'urgence.")
            return False
        self.tache_en_cours = nom
        self.progression.show()
        self.statut(f"{nom}…", 0)

        def avancer(message, fraction=None):
            self.dans_ui.emit(lambda: self.statut(message, fraction))

        def terminer(resultat, erreur):
            self.tache_en_cours = None
            self.progression.hide()
            if erreur is not None:
                self.statut(f"{nom} : {erreur}")
            else:
                self.statut("Prêt.")
            self.rafraichir()
            if erreur is not None:
                Messages.alerte(self, nom, str(erreur))
            elif fin:
                fin(resultat)
                self.rafraichir()

        def corps():
            resultat = erreur = None
            try:
                resultat = travail(avancer)
            except Exception as e:
                erreur = e
                log.exception("Tâche « %s » interrompue", nom)
            self.dans_ui.emit(lambda: terminer(resultat, erreur))

        threading.Thread(target=corps, name=nom, daemon=True).start()
        return True

    # ------------------------------------------------------------ démarrage
    def demarrer(self):
        try:
            self.depot.expirer_concours()
            self.depot.recalculer_tout()
            self.depot.sauvegarde_auto_si_necessaire()
        except Exception as e:
            log.exception("Démarrage")
            Messages.alerte(self, "Démarrage", f"Problème au démarrage : {e}")
        self.signaler()
        self.rafraichir()
        self.minuteur.start()

    def signaler(self):
        nouvelles = self.depot.actualiser_notifications()
        if len(nouvelles) == 1:
            self.notifier(nouvelles[0]["titre"], nouvelles[0]["message"])
        elif nouvelles:
            self.notifier("Chancelio", f"{len(nouvelles)} nouvelles notifications.")

    def _du(self, dernier: str, heures: str, defaut: int) -> bool:
        freq = self.depot.parametre_int(heures, defaut)
        if freq <= 0 or self.depot.arret.actif:
            return False
        try:
            return datetime.fromisoformat(self.depot.parametre(dernier) or "2000-01-01") < datetime.now() - timedelta(hours=freq)
        except ValueError:
            return True

    def planifier(self):
        try:
            if self.tache_en_cours or QApplication.activeModalWidget():
                return
            if self._du("derniere_decouverte", "frequence_actualisation_heures", 12):
                self.lancer_decouverte(automatique=True)
            elif CompteGoogle(self.depot).connecte and CoffreSecrets(self.depot.base).etat() == "ouvert" and self._du(
                    "derniere_lecture_courriels", "frequence_courriels_heures", 6):
                self.lire_courriels(automatique=True)
            else:
                self.depot.expirer_concours()
                self.depot.sauvegarde_auto_si_necessaire()
                self.signaler()
        except Exception:
            log.exception("Tâches périodiques")

    def _bloque(self) -> bool:
        if self.depot.arret.actif:
            Messages.alerte(self, "Arrêt d'urgence actif", "Désactive d'abord l'arrêt d'urgence.")
            return True
        return False

    # ------------------------------------------------------------ recherche
    def lancer_decouverte(self, source_ids=None, automatique=False):
        if not automatique and self._bloque():
            return

        def fin(r):
            if r.nouveaux:
                self.depot.ajouter_notification(f"nouveaux:{datetime.now():%Y%m%d%H%M%S}", "nouveaux", f"{r.nouveaux} nouveau(x) concours", r.resume())
                self.notifier("Recherche terminée", r.resume())
            self.statut("Recherche terminée : " + r.resume())
            self.signaler()
            if r.erreurs and not automatique:
                Messages.info(self, "Recherche terminée", r.resume() + "\n\nCertaines sources n'ont pas répondu :\n• " + "\n• ".join(r.erreurs[:10]))
        self.executer_fond("Recherche de concours", lambda p: self.decouverte.executer(source_ids, p), fin)

    def traiter_file(self):
        if not self._bloque():
            self.executer_fond("Reprise de la recherche", lambda p: self.decouverte.traiter_file(progression=p), lambda r: self.statut(r.resume()))

    def ajouter_url(self, url: str):
        if self.depot.arret.actif:
            self.statut(self.decouverte.ajouter_url(url, analyser=False)[2])
            self.rafraichir()
            return

        def fin(r):
            self.statut(r[2])
            self.fiche(r[0])
        self.executer_fond("Lecture du concours", lambda p: self.decouverte.ajouter_url(url), fin)

    def importer_fichier(self, chemin: str):
        try:
            ajoutees, connues, invalides = self.decouverte.importer_fichier(chemin)
        except (OSError, UnicodeError) as e:
            Messages.alerte(self, "Import impossible", str(e))
            return
        Messages.info(self, "Import", f"{ajoutees} adresse(s) ajoutée(s), {connues} déjà connue(s), {len(invalides)} ligne(s) ignorée(s)." +
                      ("\n\nLignes ignorées : " + ", ".join(invalides[:8]) if invalides else ""))
        self.rafraichir()
        if ajoutees and not self.depot.arret.actif:
            self.traiter_file()

    def actualiser_concours(self, ids):
        if self._bloque():
            return

        def travail(p):
            r = []
            for i, cid in enumerate(ids):
                self.depot.arret.verifier()
                p(f"Vérification {i + 1}/{len(ids)}…", i / len(ids))
                r.append(self.decouverte.actualiser(cid))
            return r
        self.executer_fond("Vérification", travail, lambda r: self.avis("Vérification terminée", "\n".join(r[:3])))

    def actualiser_tous(self):
        if not self._bloque():
            self.executer_fond("Vérification des concours connus", lambda p: self.decouverte.actualiser_tous(heures_min=12, progression=p),
                               lambda r: self.statut(f"{len(r)} concours vérifié(s)."))

    # -------------------------------------------------------- participation
    def fiche(self, cid: int):
        if self.depot.concours(cid) and FicheConcours(self, self.depot, cid).afficher():
            self.statut("Fiche enregistrée.")
        self.rafraichir()

    def voir_tache(self, cid: int):
        self.aller("automatisation")
        p = self.pages["automatisation"]
        p.onglets.setCurrentIndex(0)
        tid = next((t["id"] for t in p.lignes.values() if t["concours_id"] == cid), None)
        if tid:
            p.taches.choisir(tid)

    def ouvrir_profil(self):
        if ouvrir_coffre(self, self.depot):
            d = self.proteger(DialogueProfil, self, self.depot)
            if d and d.afficher():
                self.statut("Profil enregistré.")
            self.rafraichir()

    def reprendre(self):
        """Copie les données de ConcoursAutomatisés ; l'ancien dossier n'est pas modifié."""
        if self.tache_en_cours:
            Messages.alerte(self, "Patiente", "Une tâche est en cours. Attends sa fin.")
            return
        dossier = QFileDialog.getExistingDirectory(self, "Dossier de l'ancienne application")
        if not dossier or not Messages.question(self, "Reprendre mon ancienne version", "Copier ses concours, participations, gains et réglages "
                                                "dans Chancelio ?\n\nIls remplacent les données actuelles, dont une copie est faite avant. L'ancien "
                                                "dossier n'est pas modifié."):
            return
        try:
            self.depot.base.reprendre(dossier)
        except Exception as e:
            log.exception("Reprise impossible")
            Messages.alerte(self, "Reprise impossible", str(e))
            return
        self.depot.recalculer_tout()
        n = self.depot.tableau_de_bord()["total"]
        self.depot.journaliser("info", "sauvegarde", f"Données de l'ancienne version reprises : {n} concours")
        Messages.info(self, "Reprise terminée", f"{n} concours repris. Ton ancien dossier est intact.")
        QTimer.singleShot(0, self.reconstruire)

    def ouvrir_concours(self, cid: int):
        c = self.depot.concours(cid)
        self.depot.marquer_vu(cid)
        ouvrir_url(c.get("url_participation") or c["url"], self)

    def declarer_participation(self, cid: int):
        try:
            self.depot.verifier_participation_possible(cid, "manuelle")
        except ErreurMetier as e:
            Messages.alerte(self, "Participation impossible", str(e))
            return
        if DialogueParticipation(self, self.depot, cid).afficher():
            self.statut("Participation enregistrée.")
            self.rafraichir()

    def participer_assiste(self, cid: int):
        """Ouvre le formulaire dans Chancelio ; l'utilisateur vérifie et envoie lui-même."""
        if self._bloque() or not ouvrir_coffre(self, self.depot):
            return
        demande = self.proteger(assistant.preparer, self.depot, cid)
        if demande:
            self.depot.marquer_vu(cid)
            self.executer_fond("Participation en cours", lambda p: assistant.enregistrer(self.depot, cid, assistant.ouvrir_fenetre(demande)),
                               lambda r: self.statut("Participation enregistrée." if r else "Aucune participation enregistrée."))

    def participer_auto(self, ids, simulation: bool):
        if self._bloque() or not ouvrir_coffre(self, self.depot):
            return
        moteur = MoteurParticipation(self.depot, self.client)

        def fin(r):
            self.pages["automatisation"].sortie.setPlainText("\n\n".join(
                f"{self.depot.concours(cid)['titre'][:80]}\n{libelle_resultat(x.statut)} : {x.message}" for cid, x in r) or "Aucun résultat.")
        self.executer_fond("Simulation" if simulation else "Envoi des participations", lambda p: [
            (cid, moteur.participer(cid, simulation=True)) for cid in ids] if simulation else moteur.participer_lot(ids, p), fin)

    # --------------------------------------------------------------- Google
    def connecter_google(self):
        if not self._bloque() and ouvrir_coffre(self, self.depot):
            self.executer_fond("Connexion Google : réponds dans ton navigateur", lambda p: CompteGoogle(self.depot).connecter(), self._google_connecte)

    def _google_connecte(self, _adresse):
        self.montrer()
        self.avis("Compte Google", "Compte connecté en lecture seule.")
        QTimer.singleShot(500, self.lire_courriels)

    def effacer_google(self):
        compte = CompteGoogle(self.depot)
        connecte, annule = compte.connecte, compte.deconnecter()
        compte.coffre.supprimer(compte.CLE_APPLICATION)
        courriels.tout_oublier(self.depot)
        if connecte and not annule:
            Messages.info(self, "Déconnecté ici", "L'accès est effacé de cet ordinateur, mais Google n'a pas confirmé son annulation. Retire aussi "
                          "Chancelio sur myaccount.google.com/connections.")

    def lire_courriels(self, automatique=False):
        if not automatique and (self._bloque() or not ouvrir_coffre(self, self.depot)):
            return

        def travail(p):
            try:
                return LecteurCourriels(self.depot).executer(p)
            except ErreurMetier as e:
                if not automatique:
                    raise
                self.depot.definir_parametre("derniere_lecture_courriels", datetime.now().isoformat(timespec="seconds"))
                self.depot.journaliser("avertissement", "courriels", str(e))

        def fin(b):
            if b is None:
                self.statut("Lecture des e-mails impossible : voir le journal.")
                return
            self.statut("E-mails : " + b.resume())
            self.signaler()
            if not automatique:
                self.avis("E-mails des organisateurs", b.resume())
        self.executer_fond("Lecture des e-mails", travail, fin)

    # ------------------------------------------------------------------- IA
    def analyser_ia(self, ids=None):
        ia = AssistantIA(self.depot)
        if self._bloque() or not ia.active or (ia.mode == "en_ligne" and not ouvrir_coffre(self, self.depot)):
            return
        ids = ids or ia.a_analyser()
        if not ids:
            Messages.info(self, "IA", "Aucun concours incomplet à lire.")
            return
        self.executer_fond("Lecture par l'IA", lambda p: ia.analyser_plusieurs(ids[:LOT_MAX], p), lambda r: self.avis(
            "Lecture par l'IA", f"{r[0]} concours lu(s), {r[1]} proposition(s) à vérifier." + (f" {r[2]} non lu(s)." if r[2] else "")))

    # ------------------------------------------------------ arrêt et sortie
    def basculer_arret(self):
        if not self.depot.arret.actif:
            self.depot.activer_arret_urgence(True)
            self.statut("Arrêt d'urgence : toutes les tâches sont stoppées.")
        elif Messages.question(self, "Arrêt d'urgence", "Désactiver l'arrêt d'urgence et autoriser à nouveau les connexions ?"):
            self.depot.activer_arret_urgence(False)
            self.statut("Prêt.")
        self._maj_arret()
        self.rafraichir()

    def _maj_arret(self):
        actif = self.depot.arret.actif
        self.bandeau.setVisible(actif)
        self.b_arret.setText("Reprendre" if actif else "Arrêt d'urgence")
        self.b_arret.setIcon(icone("arret", Theme.c["danger"], 20))

    def quitter(self):
        self._quitter = True
        self.close()

    def closeEvent(self, e):
        if not self._quitter and self.horloge and self.depot.parametre("arriere_plan") == "1":
            e.ignore()
            self.hide()
            return
        if self.tache_en_cours and not Messages.question(self, "Quitter", f"« {self.tache_en_cours} » est en cours. Quitter quand même ?"):
            self._quitter = False
            e.ignore()
            return
        self.minuteur.stop()
        self.depot.arret.activer()  # stoppe proprement les fils en cours, sans l'enregistrer
        if self.horloge:
            self.horloge.hide()
        self.depot.base.fermer()
        e.accept()
        QApplication.quit()


def libelle_resultat(statut: str) -> str:
    from ..libelles import libelle
    return libelle("participation", statut).capitalize()


def lancer() -> int:
    journal.configurer()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PiacentiniLabs.Chancelio")
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DisableShaderDiskCache)  # aucune trace hors du dossier de données
    app = QApplication(sys.argv)
    app.setApplicationName(NOM_APPLICATION)
    app.setApplicationVersion(VERSION)
    app.setOrganizationName(AUTEUR)
    app.setDesktopFileName("chancelio")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icone_application())
    try:
        verrou = QLockFile(str(chemins.dossier_donnees() / "chancelio.lock"))
    except OSError as e:
        Messages.alerte(None, NOM_APPLICATION, f"Impossible d'écrire les données ici. Place Chancelio dans un dossier modifiable.\n\n{e}")
        return 1
    if not verrou.tryLock(200):
        Messages.info(None, NOM_APPLICATION, "Chancelio est déjà ouvert.")
        return 0

    def erreur(typ, val, tb):
        log.error("Erreur d'interface : %s", "".join(traceback.format_exception(typ, val, tb)))
        Messages.alerte(QApplication.activeWindow(), "Erreur inattendue", f"{val}\n\nLes détails sont dans le journal technique.")
    sys.excepthook = erreur
    try:
        fenetre = Application()
    except Exception as e:
        log.exception("Lancement impossible")
        QMessageBox.critical(None, NOM_APPLICATION, f"Chancelio n'a pas pu démarrer :\n{e}")
        return 1
    fenetre.show()
    QTimer.singleShot(200, fenetre.demarrer)
    return app.exec()
