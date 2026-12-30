"""Composants réutilisables : cartes, formulaires, tableaux, graphique, messages."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QBoxLayout, QCheckBox, QComboBox, QDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLayout, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

from .. import journal
from ..depot import ErreurMetier
from ..outils import valider_url
from ..secrets_locaux import ErreurSecret
from .theme import Theme, icone, image

log = journal.logger("bureau")


# ------------------------------------------------------------------ messages
class Messages:
    """Boîtes de dialogue, regroupées pour être remplaçables dans les tests."""

    @staticmethod
    def _boite(parent, icone_, titre, texte, boutons, defaut=None):
        b = QMessageBox(icone_, titre, texte, boutons, parent)
        b.setTextFormat(Qt.TextFormat.PlainText)
        for bouton, nom in ((QMessageBox.StandardButton.Yes, "Oui"), (QMessageBox.StandardButton.No, "Non"),
                            (QMessageBox.StandardButton.Ok, "D'accord")):
            if b.button(bouton):
                b.button(bouton).setText(nom)
        if defaut:
            b.setDefaultButton(defaut)
        return b.exec()

    @staticmethod
    def info(parent, titre, texte):
        Messages._boite(parent, QMessageBox.Icon.Information, titre, texte, QMessageBox.StandardButton.Ok)

    @staticmethod
    def alerte(parent, titre, texte):
        Messages._boite(parent, QMessageBox.Icon.Warning, titre, texte, QMessageBox.StandardButton.Ok)

    @staticmethod
    def question(parent, titre, texte) -> bool:
        s = QMessageBox.StandardButton
        return Messages._boite(parent, QMessageBox.Icon.Question, titre, texte, s.Yes | s.No, s.No) == s.Yes


def ouvrir_url(url: str | None, parent=None):
    try:
        QDesktopServices.openUrl(QUrl(valider_url(url or "")))
    except ValueError as e:
        Messages.alerte(parent, "Adresse invalide", str(e))


# ------------------------------------------------------------------ éléments
def texte(contenu: str = "", role: str | None = None, retour: bool = True) -> QLabel:
    l = QLabel(contenu)
    l.setTextFormat(Qt.TextFormat.PlainText)  # les titres viennent de sites extérieurs
    l.setWordWrap(retour)
    if role:
        l.setProperty("role", role)
    return l


def pastille(contenu: str, ton: str = "neutre") -> QLabel:
    l = QLabel(contenu)
    l.setTextFormat(Qt.TextFormat.PlainText)
    l.setProperty("ton", ton)
    l.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return l


def bouton(contenu: str, action=None, genre: str | None = None, nom_icone: str | None = None) -> QPushButton:
    b = QPushButton(contenu)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if genre:
        b.setProperty("genre", genre)
    if nom_icone:
        couleur = {"principal": "sur_accent", "danger": "danger"}.get(genre, "texte")
        b.setIcon(icone(nom_icone, Theme.c[couleur], 18))
        b.setIconSize(QSize(Theme.px(18), Theme.px(18)))
    if action:
        b.clicked.connect(lambda *_: action())
    return b


class Flux(QLayout):
    """Ligne qui passe à la ligne quand la place manque ; les éléments après `ressort` sont alignés à droite."""

    def __init__(self, elements, espace: int, ressort: int | None = None):
        super().__init__()
        self._elements, self._ressort = [], ressort
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(espace)
        for e in elements:
            self.addWidget(e)

    def addItem(self, e):
        self._elements.append(e)

    def count(self):
        return len(self._elements)

    def itemAt(self, i):
        return self._elements[i] if 0 <= i < len(self._elements) else None

    def takeAt(self, i):
        return self._elements.pop(i) if 0 <= i < len(self._elements) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, largeur):
        return self._placer(QRect(0, 0, largeur, 0), False)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._placer(r, True)

    def sizeHint(self):
        t = [e.sizeHint() for e in self._elements if not e.isEmpty()]
        return QSize(sum(x.width() for x in t) + self.spacing() * max(0, len(t) - 1), max([x.height() for x in t] or [0]))

    def minimumSize(self):
        t = [e.minimumSize() for e in self._elements if not e.isEmpty()]
        return QSize(max([x.width() for x in t] or [0]), max([x.height() for x in t] or [0]))

    def _placer(self, r: QRect, appliquer: bool) -> int:
        lignes, x = [[]], 0
        for i, e in enumerate(self._elements):
            if e.isEmpty():
                continue
            t = e.sizeHint()
            if lignes[-1] and x + t.width() > r.width():
                lignes.append([])
                x = 0
            lignes[-1].append((i, e, t))
            x += t.width() + self.spacing()
        y = r.y()
        for ligne in lignes:
            haut = max([t.height() for *_, t in ligne] or [0])
            libre = r.width() - sum(t.width() for *_, t in ligne) - self.spacing() * max(0, len(ligne) - 1)
            x = r.x()
            for i, e, t in ligne:
                if self._ressort is not None and i == self._ressort and len(lignes) == 1:
                    x += max(0, libre)
                if appliquer:
                    e.setGeometry(QRect(x, y + (haut - t.height()) // 2, min(t.width(), r.width()), t.height()))
                x += t.width() + self.spacing()
            y += haut + self.spacing()
        return y - r.y() - self.spacing()


def rangee(*elements, etirer: bool = True, espace: int = 8) -> QLayout:
    """Ligne d'éléments ; None aligne la suite à droite. Elle passe à la ligne si la place manque."""
    if etirer and all(isinstance(e, QWidget) or e is None for e in elements) and elements.count(None) <= 1:
        return Flux([e for e in elements if e is not None], Theme.px(espace), elements.index(None) if None in elements else None)
    h = QHBoxLayout()
    h.setSpacing(Theme.px(espace))
    for e in elements:
        if e is None:
            h.addStretch(1)
        elif isinstance(e, QLayout):
            h.addLayout(e)
        else:
            h.addWidget(e)
    if etirer and None not in elements:
        h.addStretch(1)
    return h


def vider(mise_en_page: QLayout):
    while mise_en_page.count():
        e = mise_en_page.takeAt(0)
        if e.widget():
            e.widget().hide()
            e.widget().deleteLater()
        elif e.layout():
            vider(e.layout())


class Carte(QFrame):
    cliquee = Signal()

    def __init__(self, cliquable: bool = False, marge: int = 16, nom: str = ""):
        super().__init__()
        self.setObjectName("carte")
        self._cliquable = cliquable
        if cliquable:
            self.setProperty("cliquable", "true")
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setAccessibleName(nom)
        self.v = QVBoxLayout(self)
        m = Theme.px(marge)
        self.v.setContentsMargins(m, m, m, m)
        self.v.setSpacing(Theme.px(8))

    def mouseReleaseEvent(self, e):
        if self._cliquable and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.cliquee.emit()

    def keyPressEvent(self, e):
        if self._cliquable and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.cliquee.emit()
        else:
            super().keyPressEvent(e)


class Chiffre(Carte):
    """Indicateur du tableau de bord."""

    def __init__(self, libelle: str, nom_icone: str, ton: str = "accent_texte"):
        super().__init__(True, 14, libelle)
        self.libelle = libelle
        i = QLabel()
        i.setPixmap(image(nom_icone, Theme.c[ton], Theme.px(20)))
        self.valeur = texte("—", "chiffre", False)
        self.v.setSpacing(Theme.px(3))
        self.v.addLayout(rangee(self.valeur, None, i))
        self.v.addWidget(texte(libelle, "doux"))

    def definir(self, v):
        self.valeur.setText(str(v))
        self.setAccessibleName(f"{self.libelle} : {v}")


class Grille(QWidget):
    """Place des cartes de largeur égale, en autant de colonnes que la largeur le permet."""

    def __init__(self, largeur_mini: int, etendre: bool = False, maxi: int = 12):
        super().__init__()
        self.maxi = maxi
        self.etendre = etendre  # la dernière carte occupe la fin de sa ligne
        self.largeur_mini, self.cartes, self._colonnes = largeur_mini, [], 0
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(Theme.px(12))

    def remplir(self, cartes: list[QWidget]):
        vider(self.g)
        self.cartes, self._colonnes = cartes, 0
        self._placer()

    def _placer(self):
        n = min(self.maxi, max(1, self.width() // Theme.px(self.largeur_mini)))
        if n == self._colonnes:
            return
        for i in range(max(n, self._colonnes)):
            self.g.setColumnStretch(i, 1 if i < n else 0)
        self._colonnes = n
        for i, c in enumerate(self.cartes):
            dernier = self.etendre and i == len(self.cartes) - 1
            self.g.addWidget(c, i // n, i % n, 1, n - i % n if dernier else 1)
            c.show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer()

    def minimumSizeHint(self):
        return QSize(Theme.px(min(self.largeur_mini, 260)), super().minimumSizeHint().height())


class Page(QScrollArea):
    """Rubrique : titre, sous-titre, actions, puis contenu défilant."""

    def __init__(self, app, titre: str, sous_titre: str = ""):
        super().__init__()
        self.app, self.depot = app, app.depot
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        contenu = QWidget()
        contenu.setObjectName("contenu")
        self.v = QVBoxLayout(contenu)
        m = Theme.px(24)
        self.v.setContentsMargins(m, Theme.px(20), m, m)
        self.v.setSpacing(Theme.px(14))
        textes = QVBoxLayout()
        textes.setSpacing(Theme.px(2))
        textes.addWidget(texte(titre, "titre", False))
        if sous_titre:
            textes.addWidget(texte(sous_titre, "doux"))
        self.entete = QHBoxLayout()
        self.entete.setSpacing(Theme.px(10))
        self.entete.addLayout(textes, 1)
        self.b_actions = QHBoxLayout()
        self.b_actions.setSpacing(Theme.px(8))
        self.entete.addLayout(self.b_actions)
        self.v.addLayout(self.entete)
        self.setWidget(contenu)

    def actions(self, *boutons):
        for b in boutons:
            self.b_actions.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        etroit = self.viewport().width() < Theme.px(720)
        self.entete.setDirection(QBoxLayout.Direction.TopToBottom if etroit else QBoxLayout.Direction.LeftToRight)
        self.b_actions.setAlignment(Qt.AlignmentFlag.AlignLeft if etroit else Qt.AlignmentFlag.AlignRight)

    def rafraichir(self):
        pass


# ------------------------------------------------------------------- tableau
class Tableau(QTableWidget):
    active = Signal(int)
    choisi = Signal()

    def __init__(self, colonnes: list[tuple[str, int]], multiple: bool = False, hauteur: int = 260):
        super().__init__(0, len(colonnes))
        self.setHorizontalHeaderLabels([c for c, _ in colonnes])
        for i, (_, l) in enumerate(colonnes):
            self.setColumnWidth(i, Theme.px(l))
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(Theme.px(36))
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if multiple else
                              QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setTabKeyNavigation(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMinimumHeight(Theme.px(hauteur))
        self.cellActivated.connect(lambda l, _c: self.active.emit(self._id(l)))
        self.itemSelectionChanged.connect(self.choisi)

    def _id(self, ligne: int) -> int:
        return self.item(ligne, 0).data(Qt.ItemDataRole.UserRole)

    def remplir(self, lignes: list[tuple[int, tuple, str | None]]):
        """[(identifiant, valeurs, ton)] ; la sélection est gardée."""
        garder = set(self.ids())
        self.blockSignals(True)
        self.clearSelection()
        self.setRowCount(len(lignes))
        for l, (ident, valeurs, ton) in enumerate(lignes):
            for c, v in enumerate(valeurs):
                v = "" if v is None else str(v)
                e = QTableWidgetItem(v)
                e.setToolTip(v if len(v) > 24 else "")
                e.setData(Qt.ItemDataRole.UserRole, ident)
                if ton:
                    e.setForeground(QColor(Theme.c[ton]))
                self.setItem(l, c, e)
        mode = self.selectionMode()
        self.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for l, (ident, *_ ) in enumerate(lignes):
            if ident in garder:
                self.selectRow(l)
        self.setSelectionMode(mode)
        self.blockSignals(False)
        self.choisi.emit()

    def ids(self) -> list[int]:
        return [self._id(i.row()) for i in self.selectionModel().selectedRows()] if self.selectionModel() else []

    def id(self) -> int | None:
        return (self.ids() or [None])[0]

    def choisir(self, ident: int):
        for l in range(self.rowCount()):
            if self._id(l) == ident:
                self.selectRow(l)
                self.scrollToItem(self.item(l, 0))
                return


# ---------------------------------------------------------------- formulaire
class Formulaire(QWidget):
    """Champs : {cle, libelle, valeur, type: texte|liste|case|multi|secret, options, texte_case, aide}."""

    def __init__(self, champs: list[dict], colonnes: int = 1):
        super().__init__()
        self.champs: dict[str, QWidget] = {}
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(Theme.px(14))
        g.setVerticalSpacing(Theme.px(10))
        ligne = colonne = 0
        for c in champs:
            genre, v = c.get("type", "texte"), c.get("valeur")
            if genre == "liste":
                w = QComboBox()
                w.addItems([str(o) for o in c["options"]])
                if v and str(v) not in [str(o) for o in c["options"]]:
                    w.addItem(str(v))
                w.setCurrentText(str(v or ""))
                if not v and "" not in c["options"]:
                    w.setCurrentIndex(0)
            elif genre == "case":
                w = QCheckBox(c.get("texte_case") or c["libelle"])
                w.setChecked(bool(v))
            elif genre == "multi":
                w = QPlainTextEdit(str(v or ""))
                w.setTabChangesFocus(True)
                w.setFixedHeight(Theme.px(26 + 20 * c.get("hauteur", 3)))
            else:
                w = QLineEdit("" if v is None else str(v))
                w.setCursorPosition(0)
                if genre == "secret":
                    w.setEchoMode(QLineEdit.EchoMode.Password)
            w.setAccessibleName(c["libelle"])
            self.champs[c["cle"]] = w
            bloc = QVBoxLayout()
            bloc.setSpacing(Theme.px(3))
            if genre != "case":
                etiquette = texte(c["libelle"], "doux")
                etiquette.setBuddy(w)
                bloc.addWidget(etiquette)
            bloc.addWidget(w)
            if c.get("aide"):
                bloc.addWidget(texte(c["aide"], "petit"))
            bloc.addStretch(1)
            large = colonnes if genre == "multi" or c.get("large") else 1
            if colonne + large > colonnes:
                ligne, colonne = ligne + 1, 0
            g.addLayout(bloc, ligne, colonne, 1, large)
            colonne += large
            if colonne >= colonnes:
                ligne, colonne = ligne + 1, 0
        for i in range(colonnes):
            g.setColumnStretch(i, 1)

    def valeurs(self) -> dict:
        r = {}
        for cle, w in self.champs.items():
            r[cle] = (w.isChecked() if isinstance(w, QCheckBox) else w.currentText() if isinstance(w, QComboBox) else
                      w.toPlainText().strip() if isinstance(w, QPlainTextEdit) else w.text().strip())
        return r

    def definir(self, cle: str, v):
        w = self.champs[cle]
        if isinstance(w, QCheckBox):
            w.setChecked(bool(v))
        elif isinstance(w, QComboBox):
            w.setCurrentText(str(v))
        elif isinstance(w, QPlainTextEdit):
            w.setPlainText(str(v))
        else:
            w.setText(str(v))


class Dialogue(QDialog):
    """Fenêtre de saisie ; elle reste ouverte tant que la saisie est refusée."""

    def __init__(self, parent, titre: str, largeur: int = 620, hauteur: int | None = None, valider: str | None = "Enregistrer"):
        super().__init__(parent)
        self.setWindowTitle(titre)
        self.resultat = None
        v = QVBoxLayout(self)
        m = Theme.px(20)
        v.setContentsMargins(m, m, m, m)
        v.setSpacing(Theme.px(14))
        zone = QScrollArea()
        zone.setWidgetResizable(True)
        interieur = QWidget()
        interieur.setObjectName("contenu")
        self.corps = QVBoxLayout(interieur)
        self.corps.setContentsMargins(0, 0, Theme.px(4), 0)
        self.corps.setSpacing(Theme.px(10))
        zone.setWidget(interieur)
        self._zone, self._interieur, self._hauteur = zone, interieur, hauteur
        v.addWidget(zone, 1)
        self.barre = QHBoxLayout()
        self.barre.addStretch(1)
        self.b_fermer = bouton("Annuler" if valider else "Fermer", self.reject)
        self.b_fermer.setAutoDefault(False)
        self.barre.addWidget(self.b_fermer)
        self.b_valider = bouton(valider or "", self._valider, "principal")
        self.b_valider.setVisible(bool(valider))
        self.b_valider.setDefault(bool(valider))
        if valider:
            self.barre.addWidget(self.b_valider)
        v.addLayout(self.barre)
        self.resize(Theme.px(largeur), Theme.px(hauteur or 200))

    def ajouter(self, *elements):
        for e in elements:
            self.corps.addLayout(e) if isinstance(e, QLayout) else self.corps.addWidget(e)

    def ajuster(self):
        ecran = self.screen().availableGeometry()
        self.resize(min(self.width(), ecran.width() - 40), min(self.height(), ecran.height() - 60))
        if self._hauteur is None:
            self._interieur.layout().activate()
            largeur = self.width() - Theme.px(56)
            besoin = max(self._interieur.heightForWidth(largeur), self._interieur.minimumSizeHint().height())
            self.resize(self.width(), min(ecran.height() - 60, besoin + Theme.px(110)))

    def afficher(self):
        self.ajuster()
        self.exec()
        return self.resultat

    def _valider(self):
        try:
            self.resultat = self.valider()
        except (ErreurMetier, ErreurSecret, ValueError) as e:
            Messages.alerte(self, "Saisie à corriger", str(e))
            return
        if self.resultat is not None:
            self.accept()

    def valider(self):
        return True


# ---------------------------------------------------------------- graphique
class Barres(QWidget):
    """Barres horizontales d'une seule série : une couleur, valeur écrite au bout, infobulle."""
    choisie = Signal(str)

    def __init__(self, nom: str, vide: str):
        super().__init__()
        self.nom, self.vide, self.donnees = nom, vide, []
        self.setMouseTracking(True)
        self.definir([])

    def definir(self, donnees: list[tuple[str, int]]):
        self.donnees = donnees
        self.setMinimumHeight(Theme.px(30 * max(1, len(donnees)) + 6))
        self.setAccessibleName(self.nom + " : " + (", ".join(f"{l} {n}" for l, n in donnees) or self.vide))
        self.update()

    def _zones(self):
        haut, mesure = Theme.px(30), self.fontMetrics()
        gauche = min(self.width() // 2, max([mesure.horizontalAdvance(l) for l, _ in self.donnees] or [0]) + Theme.px(12))
        droite = Theme.px(46)
        maxi = max([n for _, n in self.donnees] or [1]) or 1
        for i, (l, n) in enumerate(self.donnees):
            yield l, n, QRectF(gauche, i * haut + Theme.px(8), max(0, (self.width() - gauche - droite) * n / maxi), haut - Theme.px(14)), gauche

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not any(n for _, n in self.donnees):
            p.setPen(QColor(Theme.c["doux"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self.vide)
            return
        r = Theme.px(4)
        for l, n, z, gauche in self._zones():
            ligne = QRectF(0, z.y() - Theme.px(4), gauche - Theme.px(10), z.height() + Theme.px(8))
            p.setPen(QColor(Theme.c["doux"]))
            p.drawText(ligne, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       self.fontMetrics().elidedText(l, Qt.TextElideMode.ElideRight, int(ligne.width())))
            if n:
                forme = QPainterPath()  # bout arrondi, base droite
                forme.setFillRule(Qt.FillRule.WindingFill)
                forme.addRoundedRect(z, r, r)
                forme.addRect(QRectF(z.x(), z.y(), min(r, z.width() / 2), z.height()))
                p.fillPath(forme, QColor(Theme.c["accent"]))
            p.setPen(QColor(Theme.c["texte"]))
            p.drawText(QRectF(z.right() + Theme.px(8), ligne.y(), Theme.px(46), ligne.height()), Qt.AlignmentFlag.AlignVCenter, str(n))
        p.setPen(QPen(QColor(Theme.c["bordure"]), 1))
        x = next(self._zones())[2].x()
        p.drawLine(QPoint(int(x), Theme.px(4)), QPoint(int(x), Theme.px(30) * len(self.donnees)))

    def _a(self, pos):
        i = int(pos.y() // Theme.px(30))
        return self.donnees[i] if 0 <= i < len(self.donnees) else None

    def mouseMoveEvent(self, e):
        d = self._a(e.position())
        if d:
            QToolTip.showText(e.globalPosition().toPoint(), f"{d[0]} : {d[1]}", self)

    def mouseReleaseEvent(self, e):
        d = self._a(e.position())
        if d:
            self.choisie.emit(d[0])


# ------------------------------------------------------------ avis passager
class Avis(QFrame):
    """Petit message en bas à droite de la fenêtre ; il disparaît seul."""

    def __init__(self, fenetre: QWidget, titre: str, message: str):
        super().__init__(fenetre)
        self.setObjectName("carte")
        h = QHBoxLayout(self)
        i = QLabel()
        i.setPixmap(image("notifications", Theme.c["accent_texte"], Theme.px(22)))
        h.addWidget(i, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.addWidget(texte(titre, "nom"))
        v.addWidget(texte(message, "doux"))
        h.addLayout(v, 1)
        self.setFixedWidth(Theme.px(340))
        self.adjustSize()
        self.move(fenetre.width() - self.width() - Theme.px(20), fenetre.height() - self.height() - Theme.px(56))
        self.show()
        self.raise_()
        if Theme.animations:
            effet = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effet)
            self._anim = QPropertyAnimation(effet, b"opacity", self)
            self._anim.setDuration(180)
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._anim.start()
        QTimer.singleShot(7000, self.deleteLater)

    def mousePressEvent(self, _e):
        self.hide()
