"""Fenêtre de participation assistée.

La page de l'organisateur s'ouvre, l'utilisateur demande le préremplissage, vérifie,
répond lui-même au reste et envoie lui-même. Chancelio ne clique jamais sur « Envoyer ».

Lancée dans un processus séparé : la demande (adresse et profil) arrive par l'entrée
standard, jamais par la ligne de commande, et rien n'est écrit sur le disque.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import formulaires
from ..outils import domaine, maintenant_iso, sans_accents
from ..participation_auto import MESSAGES_SUCCES

JS = (Path(__file__).with_name("page.js")).read_text(encoding="utf-8")
MONDE = QWebEngineScript.ScriptWorldId.ApplicationWorld.value
CHAMPS = set(formulaires.Champ.__dataclass_fields__)
# « bonne chance » est souvent déjà écrit sur la page du formulaire
SUCCES = tuple(m for m in MESSAGES_SUCCES if m != "bonne chance")
STYLE = """
QMainWindow, QWidget#panneau, QWidget#barre { background:#F6F7FB; color:#171B2A; }
QLabel { color:#171B2A; } QLabel#site { font-weight:600; }
QPushButton { padding:8px 14px; border-radius:8px; border:1px solid #C9CEDD; background:white; color:#171B2A; }
QPushButton:hover { border-color:#6C5CE7; } QPushButton:focus { border:2px solid #6C5CE7; }
QPushButton#principal { background:#5B4BD6; color:white; border-color:#5B4BD6; font-weight:600; }
QPushButton:disabled { color:#8A90A3; background:#ECEEF5; }
QTreeWidget { background:white; color:#171B2A; border:1px solid #DDE1EC; border-radius:8px; }
QTreeWidget::item { padding:4px 2px; }
"""


def adresse_sure(url: QUrl) -> bool:
    """Le profil n'est placé que dans une page chiffrée (ou locale, pour les essais)."""
    return url.scheme() == "https" or (url.scheme() == "http" and url.host() in ("localhost", "127.0.0.1"))


class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self, *a):
        pass  # les messages du site ne nous concernent pas

    def acceptNavigationRequest(self, url, typ, principal):
        return url.scheme() in ("http", "https", "about", "data", "blob")

    def createWindow(self, typ):
        return self  # règlement ou formulaire ouvert « dans un nouvel onglet » : même fenêtre


class FenetreFormulaire(QMainWindow):
    def __init__(self, demande: dict):
        super().__init__()
        self.demande = demande
        self.profil = demande.get("profil") or {}
        self.resultat = {"participation": False}
        self.decisions = []          # [(cadre, Decision)]
        self.textes_avant = ""
        self.setWindowTitle(f"Chancelio — {demande.get('titre') or 'Participation'}")
        self.setStyleSheet(STYLE)
        self.resize(1280, 860)

        # Profil de navigation sans nom : aucun cookie ni historique conservé après fermeture.
        self.navigation = QWebEngineProfile(self)
        self.navigation.setHttpAcceptLanguage("fr-BE,fr;q=0.9,nl;q=0.7,en;q=0.5")
        self.navigation.downloadRequested.connect(lambda d: d.cancel())
        self.page = Page(self.navigation, self)
        self.page.permissionRequested.connect(lambda p: p.deny())
        self.vue = QWebEngineView()
        self.vue.setPage(self.page)

        self.site = QLabel()
        self.site.setObjectName("site")
        self.b_retour = QPushButton("Retour")
        self.b_remplir = QPushButton("Préremplir avec mon profil")
        self.b_remplir.setObjectName("principal")
        self.b_envoye = QPushButton("J'ai envoyé ma participation")
        barre = QWidget()
        barre.setObjectName("barre")
        h = QHBoxLayout(barre)
        h.addWidget(self.b_retour)
        h.addWidget(self.site, 1)
        h.addWidget(self.b_remplir)
        h.addWidget(self.b_envoye)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.liste = QTreeWidget()
        self.liste.setHeaderHidden(True)
        self.liste.setWordWrap(True)
        self.liste.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.liste.setIndentation(12)
        self.liste.setAccessibleName("Champs du formulaire")
        panneau = QWidget()
        panneau.setObjectName("panneau")
        v = QVBoxLayout(panneau)
        v.addWidget(self.info)
        v.addWidget(self.liste, 1)
        division = QSplitter(Qt.Orientation.Horizontal)
        division.addWidget(self.vue)
        division.addWidget(panneau)
        division.setSizes([920, 360])
        division.splitterMoved.connect(lambda *_: self._hauteurs())
        centre = QWidget()
        c = QVBoxLayout(centre)
        c.setContentsMargins(0, 0, 0, 0)
        c.addWidget(barre)
        c.addWidget(division, 1)
        self.setCentralWidget(centre)

        self.b_retour.clicked.connect(self.vue.back)
        self.b_remplir.clicked.connect(lambda: self.preremplir())
        self.b_envoye.clicked.connect(self.confirmer_envoi)
        self.liste.itemActivated.connect(self._montrer)
        self.liste.itemClicked.connect(self._montrer)
        self.vue.urlChanged.connect(self._adresse)
        self.vue.loadFinished.connect(self._chargee)
        self._message("Ouverture de la page…")
        self.vue.load(QUrl(demande["url"]))

    # ------------------------------------------------------------ affichage
    def _message(self, texte: str):
        avis = self.demande.get("avertissements") or []
        self.info.setText("\n\n".join([texte, *(f"⚠ {a}" for a in avis)]))

    def _adresse(self, url: QUrl):
        self.site.setText(f"{url.host()}  ·  {'connexion chiffrée' if url.scheme() == 'https' else 'connexion NON chiffrée'}")

    def _chargee(self, ok: bool):
        self.liste.clear()
        self.decisions = []
        if not ok:
            self._message("La page ne s'est pas ouverte correctement. Vérifie ta connexion.")
            return
        depart, ici = domaine(self.demande["url"]), domaine(self.page.url().toString())
        autre = f" Attention : tu es maintenant sur {ici}, pas sur {depart}." if ici and ici != depart else ""
        self._message("Lis la page, puis clique sur « Préremplir avec mon profil ». Tu vérifies et tu envoies toi-même." + autre)

    # -------------------------------------------------------- préremplissage
    def _cadres(self) -> list:
        """Page principale et cadres intégrés : beaucoup de concours utilisent un formulaire externe."""
        a_voir, cadres = [self.page.mainFrame()], []
        while a_voir:
            c = a_voir.pop(0)
            if c.isValid():
                cadres.append(c)
                a_voir.extend(c.children())
        return [c for c in cadres if adresse_sure(c.url()) or c.url().scheme() == "about"][:12]

    def lire_cadres(self, suite):
        """Appelle suite([(cadre, données)]) quand tous les cadres ont répondu."""
        cadres = self._cadres()
        recus = {}

        def recu(i, brut):
            try:
                recus[i] = json.loads(brut) if brut else None
            except (TypeError, ValueError):
                recus[i] = None
            if len(recus) == len(cadres):
                suite([(cadres[n], recus[n]) for n in sorted(recus) if recus[n]])
        if not cadres:
            suite([])
        for i, cadre in enumerate(cadres):
            cadre.runJavaScript(JS + "\nwindow.__chancelio.lire();", MONDE, lambda brut, i=i: recu(i, brut))

    def preremplir(self, suite=None):
        if not adresse_sure(self.page.url()):
            self._message("Cette page n'est pas chiffrée (https). Par sécurité, ton profil n'y est pas placé.")
            return
        self.b_remplir.setEnabled(False)
        self.lire_cadres(lambda lus: self._remplir(lus, suite))

    def _remplir(self, lus, suite):
        self.decisions, ordres = [], []
        captcha = any(d["captcha"] for _, d in lus)
        self.textes_avant = _texte(lus)
        for cadre, donnees in lus:
            champs = [formulaires.Champ(**{k: v for k, v in c.items() if k in CHAMPS}) for c in donnees["champs"]]
            decisions = formulaires.decider(champs, self.profil)
            self.decisions += [(cadre, d) for d in decisions]
            lot = [{"index": d.champ.index, "action": d.action, "valeur": d.valeur} for d in decisions if d.action != "laisser"]
            if lot:
                ordres.append((cadre, decisions, lot))
        restants = [len(ordres)]

        def applique(decisions, brut):
            faits = dict(json.loads(brut)) if brut else {}
            for d in decisions:
                if d.action != "laisser" and not faits.get(d.champ.index):
                    d.action, d.message = "laisser", "La page a refusé la valeur : à remplir toi-même."
            restants[0] -= 1
            if restants[0] == 0:
                self._fini(captcha, suite)
        for cadre, decisions, lot in ordres:
            cadre.runJavaScript(f"window.__chancelio.appliquer({json.dumps(lot)});", MONDE,
                                lambda brut, d=decisions: applique(d, brut))
        if not ordres:
            self._fini(captcha, suite)

    def _fini(self, captcha: bool, suite):
        self.b_remplir.setEnabled(True)
        self.liste.clear()
        remplis = [d for d in self.decisions if d[1].action == "remplir"]
        accords = [d for d in self.decisions if d[1].sorte in ("accord", "marketing")]
        reste = [d for d in self.decisions if d not in remplis and d not in accords]
        for titre, groupe in ((f"À faire toi-même ({len(reste)})", reste), (f"Accords à lire ({len(accords)})", accords),
                              (f"Rempli, à vérifier ({len(remplis)})", remplis)):
            if not groupe:
                continue
            tete = QTreeWidgetItem([titre])
            self.liste.addTopLevelItem(tete)
            for entree in groupe:
                d = entree[1]
                nom = d.titre.rstrip(" *")
                e = QTreeWidgetItem([f"{nom}{' *' if d.champ.requis or d.titre.endswith('*') else ''}\n{d.message}"])
                e.setToolTip(0, nom)
                e.setData(0, Qt.ItemDataRole.UserRole, self.decisions.index(entree))
                tete.addChild(e)
            tete.setExpanded(True)
        self._hauteurs()
        if not self.decisions:
            texte = "Aucun formulaire trouvé sur cette page. Ouvre d'abord le formulaire, puis réessaie."
        elif not remplis:
            texte = "Aucun champ de ton profil reconnu ici. Remplis la page toi-même."
        else:
            texte = f"{len(remplis)} champ(s) rempli(s). Vérifie tout avant d'envoyer."
            externes = {c.url().host() for c, _ in remplis} - {self.page.url().host(), ""}
            if externes:
                texte += f" Le formulaire est fourni par {', '.join(sorted(externes))}."
        if captcha:
            texte += " Un contrôle anti-robot est présent : c'est à toi de le faire."
        self._message(texte)
        if suite:
            suite()

    def _hauteurs(self):
        """Hauteur de chaque ligne selon la largeur : un accord ne doit jamais être coupé."""
        largeur = max(80, self.liste.viewport().width() - 2 * self.liste.indentation() - 24)
        mesure = self.liste.fontMetrics()
        for i in range(self.liste.topLevelItemCount()):
            tete = self.liste.topLevelItem(i)
            for j in range(tete.childCount()):
                e = tete.child(j)
                boite = mesure.boundingRect(0, 0, largeur, 5000, int(Qt.TextFlag.TextWordWrap), e.text(0))
                e.setSizeHint(0, QSize(largeur, boite.height() + 10))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._hauteurs()

    def _montrer(self, element, _colonne=0):
        i = element.data(0, Qt.ItemDataRole.UserRole)
        if i is not None:
            cadre, d = self.decisions[i]
            if cadre.isValid():
                cadre.runJavaScript(f"window.__chancelio && window.__chancelio.montrer({int(d.champ.index)});", MONDE)

    # ---------------------------------------------------------- après l'envoi
    def confirmer_envoi(self):
        self.lire_cadres(self._demander_envoi)

    def _demander_envoi(self, lus):
        preuve = trouver_confirmation(_texte(lus), self.textes_avant)
        question = (f"La page affiche : « {preuve} »\n\nEnregistrer cette participation comme confirmée ?" if preuve else
                    "Aucun message de confirmation n'a été reconnu.\n\nAs-tu bien envoyé le formulaire ? "
                    "La participation sera enregistrée « à vérifier ».")
        if QMessageBox.question(self, "Participation", question) == QMessageBox.StandardButton.Yes:
            self.terminer(preuve)

    def terminer(self, preuve: str | None):
        self.resultat = {"participation": True, "confirmation": preuve, "domaine": self.page.url().host(),
                         "horodatage": maintenant_iso()}
        self.close()

    def closeEvent(self, e):
        self.vue.setPage(None)
        self.page.deleteLater()
        super().closeEvent(e)


def _texte(lus) -> str:
    return "\n".join(d["texte"] for _, d in lus)


def trouver_confirmation(texte: str, avant: str) -> str | None:
    """Phrase de confirmation apparue depuis le préremplissage."""
    avant = sans_accents(avant).lower()
    for ligne in re.split(r"[\n.!]", texte):
        plate = re.sub(r"\s+", " ", sans_accents(ligne).lower().replace("’", "'"))
        if any(m in plate and m not in avant for m in SUCCES):
            return re.sub(r"\s+", " ", ligne).strip()[:300]
    return None


def lancer() -> int:
    demande = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    app = QApplication.instance() or QApplication(["Chancelio"])
    app.setApplicationName("Chancelio")
    f = FenetreFormulaire(demande)
    f.show()
    app.exec()
    sys.stdout.write(json.dumps(f.resultat) + "\n")
    sys.stdout.flush()
    return 0
