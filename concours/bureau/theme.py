"""Identité visuelle : couleurs claires et sombres, icônes dessinées, feuille de style."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

IMAGES = Path(__file__).with_name("images")

CLAIR = {
    "fond": "#F6F7FB", "carte": "#FFFFFF", "creux": "#ECEEF6", "barre": "#FFFFFF", "bordure": "#DCE0EC", "bord_champ": "#7F879F",
    "texte": "#171B2A", "doux": "#555D75", "accent": "#6C5CE7", "accent_survol": "#5A49D6", "sur_accent": "#FFFFFF",
    "accent_texte": "#5140C9", "accent_fond": "#ECE9FD", "reussite": "#0B6B4B", "reussite_fond": "#DDF4EB",
    "echeance": "#8A4B00", "echeance_fond": "#FCEBD3", "danger": "#B3263A", "danger_fond": "#FBE1E5",
}
SOMBRE = {
    "fond": "#10131F", "carte": "#191E2E", "creux": "#222840", "barre": "#141826", "bordure": "#2E3550", "bord_champ": "#737C99",
    "texte": "#F2F4FA", "doux": "#A9B1C9", "accent": "#6C5CE7", "accent_survol": "#7D6FF0", "sur_accent": "#FFFFFF",
    "accent_texte": "#B3A9FF", "accent_fond": "#2B2754", "reussite": "#5BD6A9", "reussite_fond": "#143A31",
    "echeance": "#F3B663", "echeance_fond": "#3E2D16", "danger": "#FF939E", "danger_fond": "#45202B",
}

# Traits sur une grille de 24 × 24
_ICONES = {
    "tableau": '<rect x="3.5" y="3.5" width="7" height="9" rx="2"/><rect x="13.5" y="3.5" width="7" height="5" rx="2"/>'
               '<rect x="13.5" y="11.5" width="7" height="9" rx="2"/><rect x="3.5" y="15.5" width="7" height="5" rx="2"/>',
    "recherche": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 20.5 20.5"/>',
    "concours": '<path d="M4 7.5a1.5 1.5 0 0 1 1.5-1.5h13A1.5 1.5 0 0 1 20 7.5V10a2 2 0 0 0 0 4v2.5a1.5 1.5 0 0 1-1.5 1.5h-13'
                'A1.5 1.5 0 0 1 4 16.500V14a2 2 0 0 0 0-4z"/><path d="M14 6v2.500M14 11v2M14 15.500V18"/>',
    "participations": '<rect x="4.5" y="4.500" width="15" height="16" rx="2.500"/><path d="M9 3v3M15 3v3M8.500 13.500l2.500 2.500 4.500-5"/>',
    "gains": '<rect x="4" y="9" width="16" height="4" rx="1"/><path d="M5.500 13v7h13v-7M12 9v11M12 9C8 9 7 4 9.500 4S12 9 12 9zM12 9c4 0 5-5 2.500-5S12 9 12 9z"/>',
    "automatisation": '<path d="M13 3 5 13.500h6L10 21l9-11h-6.500z"/>',
    "comptes": '<circle cx="12" cy="8.500" r="4"/><path d="M4.500 20c1-4 4-5.500 7.500-5.500s6.500 1.500 7.500 5.500"/>',
    "notifications": '<path d="M6 16.500V11a6 6 0 0 1 12 0v5.500l1.500 1.500h-15zM10 20.500h4"/>',
    "parametres": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "arret": '<path d="M8.500 3.500h7l5 5v7l-5 5h-7l-5-5v-7z"/><path d="M12 8v5M12 16v.200"/>',
    "ouvrir": '<path d="M13.500 4.500h6v6M19.500 4.500 11 13M18 14v4.500a1.500 1.500 0 0 1-1.500 1.500h-11A1.500 1.500 0 0 1 4 18.500v-11A1.500 1.500 0 0 1 5.500 6H10"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "actualiser": '<path d="M19.500 11a7.500 7.500 0 1 0-1 5M20 5.500V11h-5.500"/>',
    "calendrier": '<rect x="4" y="5.500" width="16" height="15" rx="2.500"/><path d="M4 10.500h16M8.500 3.500v4M15.500 3.500v4"/>',
    "valide": '<circle cx="12" cy="12" r="8.500"/><path d="m8.500 12.500 2.500 2.500 4.500-5.500"/>',
    "attente": '<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>',
    "attention": '<path d="M12 4 2.800 19.500h18.400zM12 10v4.500M12 17v.200"/>',
    "valeur": '<path d="M17.500 6.500A7 7 0 1 0 17.500 17.500M4 10.500h9M4 13.500h8"/>',
    "drapeau": '<path d="M5.500 21V4M5.500 5h12l-2.500 4 2.500 4h-12"/>',
    "email": '<rect x="3.500" y="5.500" width="17" height="13" rx="2.500"/><path d="m4.500 7.500 7.500 6 7.500-6"/>',
    "precedent": '<path d="m14.500 6-6 6 6 6"/>', "suivant": '<path d="m9.500 6 6 6-6 6"/>',
    "bas": '<path d="m6 9.500 6 6 6-6"/>', "coche": '<path d="m5.500 12.500 4.500 4.500 9-10"/>',
}


def _dessiner(svg: str, taille: int, densite: float) -> QPixmap:
    p = QPixmap(round(taille * densite), round(taille * densite))
    p.fill(Qt.GlobalColor.transparent)
    peintre = QPainter(p)
    QSvgRenderer(QByteArray(svg.encode())).render(peintre, QRectF(0, 0, p.width(), p.height()))
    peintre.end()
    p.setDevicePixelRatio(densite)
    return p


@lru_cache(maxsize=400)
def image(nom: str, couleur: str, taille: int = 20, densite: float = 2.0) -> QPixmap:
    return _dessiner(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{couleur}" stroke-width="1.8" '
                     f'stroke-linecap="round" stroke-linejoin="round">{_ICONES[nom]}</svg>', taille, densite)


def icone(nom: str, couleur: str, taille: int = 20) -> QIcon:
    return QIcon(image(nom, couleur, taille))


def logo(taille: int = 64) -> QPixmap:
    return _dessiner((IMAGES / "chancelio.svg").read_text(encoding="utf-8"), taille, 2.0)


def icone_application() -> QIcon:
    i = QIcon()
    for t in (16, 24, 32, 48, 64, 128, 256):
        i.addPixmap(_dessiner((IMAGES / "chancelio.svg").read_text(encoding="utf-8"), t, 1.0))
    return i


class Theme:
    """Thème en cours ; les composants dessinés à la main lisent `Theme.c`."""
    c = dict(CLAIR)
    sombre = False
    echelle = 1.0
    animations = True

    @classmethod
    def px(cls, n: float) -> int:
        return max(1, round(n * cls.echelle))

    @classmethod
    def appliquer(cls, app: QApplication, mode: str = "auto", taille: int = 100, animations: bool = True) -> None:
        cls.sombre = mode == "sombre" or (mode == "auto" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
        cls.c = dict(SOMBRE if cls.sombre else CLAIR)
        cls.echelle, cls.animations = min(150, max(80, taille)) / 100, animations
        c, palette = cls.c, QPalette()
        for role, cle in ((QPalette.ColorRole.Window, "fond"), (QPalette.ColorRole.Base, "carte"), (QPalette.ColorRole.Text, "texte"),
                          (QPalette.ColorRole.WindowText, "texte"), (QPalette.ColorRole.Button, "carte"),
                          (QPalette.ColorRole.ButtonText, "texte"), (QPalette.ColorRole.Highlight, "accent"),
                          (QPalette.ColorRole.HighlightedText, "sur_accent"), (QPalette.ColorRole.PlaceholderText, "doux"),
                          (QPalette.ColorRole.ToolTipBase, "carte"), (QPalette.ColorRole.ToolTipText, "texte"),
                          (QPalette.ColorRole.AlternateBase, "creux"), (QPalette.ColorRole.Link, "accent_texte")):
            palette.setColor(role, QColor(c[cle]))
        style = feuille(c, cls.px)
        if app.styleSheet() == style:
            return
        app.setStyle("Fusion")
        app.setPalette(palette)
        police = app.font()
        police.setPixelSize(cls.px(14))
        app.setFont(police)
        app.setStyleSheet(style)


def _fichier_icone(nom: str, couleur: str) -> str:
    """Les feuilles de style Qt exigent un fichier pour la flèche des listes et la coche."""
    from tempfile import gettempdir
    f = Path(gettempdir()) / f"chancelio-{nom}-{couleur.strip('#')}.png"
    if not f.exists():
        image(nom, couleur, 16, 2.0).save(str(f))
    return f.as_posix()


def feuille(c: dict, px) -> str:
    return f"""
* {{ font-size:{px(14)}px; }}
QMainWindow, QDialog, QWidget#page, QScrollArea, QWidget#contenu, QStackedWidget {{ background:{c['fond']}; color:{c['texte']}; }}
QScrollArea {{ border:none; }}
QLabel, QCheckBox, QRadioButton {{ color:{c['texte']}; background:transparent; }}
QLabel[role="titre"] {{ font-size:{px(24)}px; font-weight:700; }}
QLabel[role="section"] {{ font-size:{px(16)}px; font-weight:600; }}
QLabel[role="nom"] {{ font-size:{px(15)}px; font-weight:600; }}
QLabel[role="chiffre"] {{ font-size:{px(26)}px; font-weight:700; }}
QLabel[role="valeur"] {{ font-size:{px(19)}px; font-weight:700; }}
QLabel[role="doux"] {{ color:{c['doux']}; }}
QLabel[role="petit"] {{ color:{c['doux']}; font-size:{px(12)}px; }}
QLabel[role="danger"] {{ color:{c['danger']}; }}
QLabel[ton] {{ font-size:{px(12)}px; font-weight:600; border-radius:{px(6)}px; padding:{px(3)}px {px(8)}px; }}
QLabel[ton="neutre"] {{ color:{c['doux']}; background:{c['creux']}; }}
QLabel[ton="accent"] {{ color:{c['accent_texte']}; background:{c['accent_fond']}; }}
QLabel[ton="reussite"] {{ color:{c['reussite']}; background:{c['reussite_fond']}; }}
QLabel[ton="echeance"] {{ color:{c['echeance']}; background:{c['echeance_fond']}; }}
QLabel[ton="danger"] {{ color:{c['danger']}; background:{c['danger_fond']}; }}
QFrame#carte {{ background:{c['carte']}; border:1px solid {c['bordure']}; border-radius:{px(12)}px; }}
QFrame#carte[cliquable="true"]:hover {{ border-color:{c['accent']}; }}
QFrame#carte:focus {{ border:2px solid {c['accent']}; }}
QFrame#bandeau {{ background:{c['danger_fond']}; border:1px solid {c['danger']}; border-radius:{px(10)}px; }}
QWidget#lateral {{ background:{c['barre']}; border-right:1px solid {c['bordure']}; }}
QWidget#bas {{ background:{c['barre']}; border-top:1px solid {c['bordure']}; }}
QPushButton {{ background:{c['carte']}; color:{c['texte']}; border:1px solid {c['bord_champ']}; border-radius:{px(8)}px;
  padding:{px(7)}px {px(13)}px; }}
QPushButton:hover {{ border-color:{c['accent']}; background:{c['creux']}; }}
QPushButton:focus {{ border:2px solid {c['accent']}; padding:{px(7) - 1}px {px(13) - 1}px; }}
QPushButton:disabled {{ color:{c['doux']}; border-color:{c['bordure']}; background:{c['creux']}; }}
QPushButton[genre="principal"] {{ background:{c['accent']}; color:{c['sur_accent']}; border-color:{c['accent']}; font-weight:600; }}
QPushButton[genre="principal"]:hover {{ background:{c['accent_survol']}; }}
QPushButton[genre="principal"]:focus {{ border-color:{c['texte']}; }}
QPushButton[genre="principal"]:disabled {{ background:{c['creux']}; color:{c['doux']}; border-color:{c['bordure']}; }}
QPushButton[genre="danger"] {{ color:{c['danger']}; border-color:{c['danger']}; font-weight:600; }}
QPushButton[genre="danger"]:hover {{ background:{c['danger_fond']}; }}
QPushButton[genre="navigation"] {{ text-align:left; border:2px solid transparent; background:transparent; padding:{px(9)}px {px(10)}px;
  border-radius:{px(9)}px; color:{c['doux']}; font-weight:500; }}
QPushButton[genre="navigation"]:hover {{ background:{c['creux']}; color:{c['texte']}; }}
QPushButton[genre="navigation"]:checked {{ background:{c['accent_fond']}; color:{c['accent_texte']}; font-weight:600; }}
QPushButton[genre="navigation"]:focus {{ border-color:{c['accent']}; }}
QPushButton[menu="true"] {{ padding-right:{px(28)}px; }}
QPushButton::menu-indicator {{ image:url({_fichier_icone('bas', c['doux'])}); width:{px(14)}px; height:{px(14)}px;
  subcontrol-origin:padding; subcontrol-position:right center; right:{px(8)}px; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox {{ background:{c['carte']}; color:{c['texte']}; border:1px solid {c['bord_champ']};
  border-radius:{px(8)}px; padding:{px(6)}px {px(9)}px; selection-background-color:{c['accent']}; selection-color:{c['sur_accent']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border:2px solid {c['accent']};
  padding:{px(6) - 1}px {px(9) - 1}px; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color:{c['doux']}; background:{c['creux']}; border-color:{c['bordure']}; }}
QComboBox::drop-down {{ border:none; width:{px(26)}px; }}
QComboBox::down-arrow {{ image:url({_fichier_icone('bas', c['doux'])}); width:{px(14)}px; height:{px(14)}px; }}
QComboBox QAbstractItemView {{ background:{c['carte']}; color:{c['texte']}; border:1px solid {c['bordure']}; outline:none;
  selection-background-color:{c['accent_fond']}; selection-color:{c['accent_texte']}; }}
QCheckBox {{ spacing:{px(8)}px; padding:{px(3)}px; border-radius:{px(4)}px; }}
QCheckBox::indicator {{ width:{px(18)}px; height:{px(18)}px; border:1px solid {c['bord_champ']}; border-radius:{px(5)}px; background:{c['carte']}; }}
QCheckBox::indicator:checked {{ background:{c['accent']}; border-color:{c['accent']}; image:url({_fichier_icone('coche', c['sur_accent'])}); }}
QCheckBox::indicator:focus {{ border:2px solid {c['accent']}; }}
QCheckBox::indicator:checked:focus {{ border:2px solid {c['texte']}; }}
QTreeWidget {{ background:{c['carte']}; color:{c['texte']}; border:1px solid {c['bordure']}; border-radius:{px(8)}px; }}
QTreeWidget::item {{ padding:{px(4)}px 2px; }}
QTreeWidget::item:selected {{ background:{c['accent_fond']}; color:{c['accent_texte']}; }}
QTableWidget {{ background:{c['carte']}; alternate-background-color:{c['fond']}; color:{c['texte']}; border:1px solid {c['bordure']};
  border-radius:{px(10)}px; gridline-color:transparent; selection-background-color:{c['accent_fond']}; selection-color:{c['accent_texte']}; }}
QTableWidget:focus {{ border-color:{c['accent']}; }}
QTableWidget::item {{ padding:{px(5)}px {px(8)}px; border:none; }}
QHeaderView {{ background:transparent; }}
QHeaderView::section {{ background:{c['creux']}; color:{c['doux']}; border:none; padding:{px(7)}px {px(8)}px; font-weight:600; }}
QTabWidget::pane {{ border:none; }}
QTabBar::tab {{ background:transparent; color:{c['doux']}; padding:{px(8)}px {px(14)}px; border-bottom:3px solid transparent; font-weight:600; }}
QTabBar::tab:selected {{ color:{c['accent_texte']}; border-bottom-color:{c['accent']}; }}
QTabBar::tab:hover, QTabBar::tab:focus {{ color:{c['texte']}; }}
QProgressBar {{ background:{c['creux']}; border:none; border-radius:{px(3)}px; max-height:{px(6)}px; min-height:{px(6)}px; }}
QProgressBar::chunk {{ background:{c['accent']}; border-radius:{px(3)}px; }}
QScrollBar:vertical {{ background:transparent; width:{px(12)}px; margin:0; }}
QScrollBar:horizontal {{ background:transparent; height:{px(12)}px; margin:0; }}
QScrollBar::handle {{ background:{c['bord_champ']}; border-radius:{px(4)}px; margin:2px; min-height:{px(30)}px; min-width:{px(30)}px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background:none; border:none; width:0; height:0; }}
QToolTip {{ background:{c['carte']}; color:{c['texte']}; border:1px solid {c['bordure']}; padding:{px(5)}px; }}
QMenu {{ background:{c['carte']}; color:{c['texte']}; border:1px solid {c['bordure']}; padding:{px(5)}px; }}
QMenu::item {{ padding:{px(7)}px {px(18)}px; border-radius:{px(6)}px; }}
QMenu::item:selected {{ background:{c['accent_fond']}; color:{c['accent_texte']}; }}
QMenu::item:disabled {{ color:{c['doux']}; }}
QSplitter::handle {{ background:transparent; }}
"""
