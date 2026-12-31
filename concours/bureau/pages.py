"""Les neuf rubriques de Chancelio."""
from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QFileDialog, QInputDialog, QLabel, QLineEdit, QMenu, QPlainTextEdit, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import chemins, ia
from ..analyse import TYPES_LOTS
from ..coffre import CoffreSecrets
from ..comptes import CompteGoogle
from ..depot import ErreurMetier
from ..libelles import libelle
from ..outils import format_date_fr, format_horodatage_fr, jours_restants, valider_url
from ..secrets_locaux import ErreurSecret
from .composants import (Barres, Carte, Chiffre, Formulaire, Grille, Messages, Page, Tableau, bouton, ouvrir_url, pastille, rangee, texte,
                         vider)
from .dialogues import (DialogueCourriels, DialogueGuide, DialogueIA, DialogueLot, DialogueParticipation, DialoguePhrase, DialogueProfil, DialoguePropositions,
                        DialogueResultat, DialogueSource, DialogueVente, FicheConcours, euros, ouvrir_coffre)
from .theme import Theme, icone, image

NOMS_TYPES = {"jeux video": "Consoles et jeux", "televiseur": "Téléviseurs", "electromenager": "Électroménager", "smartphone": "Smartphones",
              "ordinateur": "Ordinateurs", "bon d'achat": "Bons d'achat", "mode/luxe": "Vêtements et mode", "billet d'avion": "Billets d'avion",
              "billets/sorties": "Places et sorties", "voyage": "Voyages et séjours", "maison/jardin": "Maison et jardin", "beaute": "Beauté",
              "immobilier": "Maisons", "livres/culture": "Livres et culture", "high-tech": "High-tech", "voiture": "Voitures",
              "argent": "Argent", "alimentation": "Alimentation", "autre": "Cadeaux divers"}
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def nom_type(t: str) -> str:
    return NOMS_TYPES.get(t, t.capitalize())


def reste(date_limite: str | None) -> tuple[str, str]:
    """(texte, ton) de l'échéance."""
    j = jours_restants(date_limite)
    if j is None:
        return "Date inconnue", "neutre"
    if j < 0:
        return "Terminé", "neutre"
    return ("Dernier jour" if j == 0 else "Encore 1 jour" if j == 1 else f"Encore {j} jours"), ("danger" if j <= 2 else "echeance" if j <= 7 else "neutre")


# ========================================================== tableau de bord
class PageTableau(Page):
    def __init__(self, app):
        super().__init__(app, "Tableau de bord", "Tes concours en un coup d'œil.")
        self.actions(bouton("Chercher des concours", app.lancer_decouverte, "principal", "recherche"))
        self.bienvenue = Carte()
        self.bienvenue.v.addWidget(texte("Pour commencer", "section"))
        self.bienvenue.v.addWidget(texte("Complète ton profil pour préremplir les formulaires, puis lance une recherche.", "doux"))
        self.bienvenue.v.addLayout(rangee(bouton("Compléter mon profil", app.ouvrir_profil, "principal", "comptes"),
                                       bouton("Reprendre mon ancienne version…", app.reprendre)))
        self.v.addWidget(self.bienvenue)
        self.chiffres = {c: Chiffre(l, i, t) for c, l, i, t in (
            ("total", "Concours détectés", "recherche", "accent_texte"), ("actifs", "Disponibles", "concours", "accent_texte"),
            ("participations_effectuees", "Participations", "participations", "accent_texte"),
            ("participations_attente", "En attente", "attente", "echeance"), ("termines", "Terminés", "drapeau", "doux"),
            ("lots_gagnes", "Gains", "gains", "reussite"), ("valeur_lots", "Valeur des gains", "valeur", "reussite"))}
        cibles = {"participations_effectuees": "participations", "participations_attente": "participations", "lots_gagnes": "gains",
                  "valeur_lots": "gains"}
        for c, w in self.chiffres.items():
            w.cliquee.connect(lambda c=c: self._aller(c, cibles.get(c, "concours")))
        g = Grille(230, True)
        g.remplir(list(self.chiffres.values()))
        self.v.addWidget(g)
        self.a_faire, self.echeances = Carte(), Carte()
        deux = Grille(400)
        self.mois, self.types = Barres("Participations par mois", "Aucune participation enregistrée."), Barres(
            "Concours disponibles par lot", "Aucun concours disponible.")
        self.types.choisie.connect(self._type)
        cartes = [self.a_faire, self.echeances]
        for titre, b in (("Mes participations par mois", self.mois), ("Concours disponibles par lot", self.types)):
            c = Carte()
            c.v.addWidget(texte(titre, "section"))
            c.v.addWidget(b)
            c.v.addStretch(1)
            cartes.append(c)
        deux.remplir(cartes)
        self.v.addWidget(deux)
        self.v.addStretch(1)

    def _aller(self, cle, page):
        if page == "concours":
            self.app.pages["concours"].montrer({"actifs": "Disponibles", "termines": "Terminés"}.get(cle, "Tous"))
        elif page == "participations":
            self.app.pages["participations"].montrer("a_suivre" if cle == "participations_attente" else "")
        self.app.aller(page)

    def _type(self, nom):
        self.app.pages["concours"].montrer("Disponibles", next((t for t in [*TYPES_LOTS, "autre"] if nom_type(t) == nom), ""))
        self.app.aller("concours")

    def _liste(self, carte: Carte, titre: str, lignes: list[tuple[str, str, str, object]], vide: str):
        vider(carte.v)
        carte.v.addWidget(texte(titre, "section"))
        for contenu, detail, ton, action in lignes:
            b = bouton("Voir", action)
            b.setAccessibleName(f"Voir : {contenu}")
            v = QVBoxLayout()
            v.setSpacing(Theme.px(3))
            v.addWidget(texte(contenu))
            v.addLayout(rangee(pastille(detail, ton)))
            h = rangee(etirer=False)
            h.addLayout(v, 1)
            h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
            carte.v.addLayout(h)
        if not lignes:
            carte.v.addWidget(texte(vide, "doux"))
        carte.v.addStretch(1)

    def rafraichir(self):
        t, ouverts = self.depot.tableau_de_bord(), self.depot.lister_concours(PageConcours.ETATS["Disponibles"])
        t["actifs"] = len(ouverts)
        for c, w in self.chiffres.items():
            w.definir(euros(t[c]) or "0 €" if c == "valeur_lots" else t[c])
        self.bienvenue.setVisible(self.depot.base.un("SELECT 1 FROM secrets WHERE cle='profil'") is None)
        noms = {"manuel": ("À faire toi-même", "accent"), "verifier": ("Participation à vérifier", "echeance"), "resultat": ("Résultat", "accent"),
                "auto": ("Envoi autorisé", "reussite"), "courriel": ("E-mail", "echeance")}
        cibles = {"manuel": lambda a: self.app.voir_tache(a["concours_id"]), "auto": lambda a: self.app.aller("automatisation"),
                  "courriel": lambda a: DialogueCourriels(self.app, self.app).afficher()}
        actions = []
        for a in self.depot.actions_du_jour()[:6]:
            detail, ton = noms[a["type"]]
            if a["date_limite"]:
                detail += f" · {reste(a['date_limite'])[0].lower()}"
            contenu = a["texte"].split("] ", 1)[-1].split(" — ")[0]
            actions.append((contenu, detail, ton, lambda a=a: cibles.get(a["type"], lambda _a: self.app.aller("participations"))(a)))
        self._liste(self.a_faire, "À faire", actions, "Rien à faire pour l'instant.")
        self._liste(self.echeances, "Dates limites, 7 prochains jours", [
            (e["titre"], reste(e["date_limite"])[0] + (" · déjà participé" if e["nb_part"] else ""), "reussite" if e["nb_part"] else
             reste(e["date_limite"])[1], lambda e=e: self.app.fiche(e["id"])) for e in self.depot.echeances_proches(7)[:6]],
            "Aucune date limite connue dans les 7 jours.")
        self.mois.definir([(f"{MOIS[int(m[5:]) - 1]} {m[:4]}", n) for m, n in self.depot.participations_par_mois()])
        types: dict[str, int] = {}
        for c in ouverts:
            types[c["lot_type"]] = types.get(c["lot_type"], 0) + 1
        ordre = sorted(types.items(), key=lambda x: -x[1])
        self.types.definir([(nom_type(t), n) for t, n in ordre[:7]] + ([("Autres lots", sum(n for _, n in ordre[7:]))] if len(ordre) > 7 else []))


# ================================================================ recherche
class PageRecherche(Page):
    def __init__(self, app):
        super().__init__(app, "Recherche de concours", "Chancelio lit les sources choisies et respecte les règles de chaque site.")
        self.actions(bouton("Lancer la recherche", app.lancer_decouverte, "principal", "recherche"))
        c = Carte()
        c.v.addWidget(texte("Ajouter un concours", "section"))
        self.adresse = QLineEdit()
        self.adresse.setPlaceholderText("Adresse du concours, https://…")
        self.adresse.setAccessibleName("Adresse du concours")
        self.adresse.returnPressed.connect(self.ajouter)
        h = rangee(etirer=False)
        h.addWidget(self.adresse, 1)
        h.addWidget(bouton("Ajouter", self.ajouter, "principal"))
        c.v.addLayout(h)
        c.v.addLayout(rangee(bouton("Importer une liste (TXT, CSV)…", self.importer), bouton("Saisir à la main…", self.saisir)))
        self.v.addWidget(c)
        c = Carte()
        c.v.addWidget(texte("État de la recherche", "section"))
        self.etat = texte("", "doux")
        c.v.addWidget(self.etat)
        self.b_file = bouton("Reprendre la recherche interrompue", app.traiter_file, None, "actualiser")
        c.v.addLayout(rangee(self.b_file, bouton("Revérifier les concours connus", app.actualiser_tous, None, "actualiser")))
        self.v.addWidget(c)
        self.v.addWidget(texte("Sources", "section"))
        self.sources = Tableau([("Nom", 250), ("Active", 70), ("Fiabilité", 80), ("Dernière lecture", 140), ("Résultat", 260), ("Adresse", 300)], hauteur=300)
        self.sources.active.connect(lambda _i: self.modifier())
        self.v.addLayout(rangee(bouton("Ajouter…", lambda: self._dialogue(None), None, "plus"), bouton("Modifier…", self.modifier),
                                bouton("Activer ou désactiver", self.basculer), bouton("Lire cette source", self.lire),
                                bouton("Supprimer", self.supprimer)))
        self.v.addWidget(self.sources, 1)

    def rafraichir(self):
        n = app_file = self.app.decouverte.elements_en_attente()
        derniere = format_horodatage_fr(self.depot.parametre("derniere_decouverte") or None) or "jamais"
        freq = self.depot.parametre_int("frequence_actualisation_heures", 12)
        self.etat.setText(f"Dernière recherche : {derniere}. " + (f"Recherche automatique toutes les {freq} heures, quand Chancelio est ouvert."
                          if freq else "Recherche automatique désactivée.") + (f" {n} page(s) restent à lire." if n else ""))
        self.b_file.setVisible(bool(app_file))
        self.sources.remplir([(s["id"], (s["nom"], "Oui" if s["actif"] else "Non", s["fiabilite"], format_horodatage_fr(s.get("derniere_execution")),
                                         s.get("derniere_erreur") or s.get("dernier_statut") or "", s.get("url") or "Interne"),
                               "danger" if s.get("derniere_erreur") else None if s["actif"] else "doux") for s in self.depot.sources()])

    def ajouter(self):
        url = self.adresse.text().strip()
        try:
            valider_url(url)
        except ValueError as e:
            Messages.alerte(self, "Adresse invalide", str(e))
            return
        self.adresse.clear()
        self.app.ajouter_url(url)

    def importer(self):
        f, _ = QFileDialog.getOpenFileName(self, "Liste d'adresses", "", "Texte ou CSV (*.txt *.csv);;Tous les fichiers (*)")
        if f:
            self.app.importer_fichier(f)

    def saisir(self):
        cid = FicheConcours(self.app, self.depot).afficher()
        if cid:
            self.app.rafraichir()

    def _dialogue(self, sid):
        if DialogueSource(self.app, self.depot, sid).afficher():
            self.rafraichir()

    def _source(self):
        s = self.depot.source(self.sources.id()) if self.sources.id() else None
        if s is None:
            Messages.info(self, "Sélection", "Choisis d'abord une source.")
        elif s["type"] in ("manuel", "import"):
            Messages.info(self, "Source interne", "Cette source interne n'est pas modifiable.")
            s = None
        return s

    def modifier(self):
        s = self._source()
        if s:
            self._dialogue(s["id"])

    def basculer(self):
        s = self._source()
        if s:
            self.depot.modifier_source(s["id"], actif=0 if s["actif"] else 1)
            self.rafraichir()

    def lire(self):
        s = self._source()
        if s and not s["actif"]:
            Messages.info(self, "Source inactive", "Active d'abord cette source.")
        elif s:
            self.app.lancer_decouverte([s["id"]])

    def supprimer(self):
        s = self._source()
        if s and Messages.question(self, "Supprimer", f"Supprimer la source « {s['nom']} » ? Les concours déjà trouvés sont conservés."):
            self.app.proteger(self.depot.supprimer_source, s["id"])
            self.rafraichir()


# ==================================================== concours disponibles
class CarteConcours(Carte):
    def __init__(self, page, c: dict, participe: bool):
        super().__init__(True, 16, c["titre"])
        app = page.app
        self.cid = c["id"]
        etat, ton = reste(c["date_limite"]) if c["statut"] == "actif" else (libelle("statut", c["statut"]), "neutre")
        self.v.addLayout(rangee(pastille(nom_type(c["lot_type"]), "accent"), None, pastille(etat, ton)))
        titre = c["titre"] if len(c["titre"]) <= 95 else c["titre"][:92].rstrip() + "…"
        t = texte(titre, "nom")
        t.setToolTip(c["titre"])
        self.v.addWidget(t)
        self.v.addWidget(texte(c.get("organisateur") or "Organisateur inconnu", "doux"))
        self.v.addStretch(1)
        self.v.addWidget(texte(euros(c.get("valeur_estimee")) or "Valeur inconnue", "valeur" if c.get("valeur_estimee") else "doux", False))
        infos = []
        if participe:
            infos.append(pastille("Déjà participé", "reussite"))
        elif not c["vu"]:
            infos.append(pastille("Nouveau", "accent"))
        for oui, non, inconnu, cle in (("Gratuit", "Payant", "Gratuité ?", "gratuit"), ("Belgique", "Hors Belgique", "Belgique ?", "eligible_belgique")):
            infos.append(pastille({"oui": oui, "non": non}.get(c[cle], inconnu), {"oui": "reussite", "non": "danger"}.get(c[cle], "neutre")))
        self.v.addLayout(rangee(*infos, espace=5))
        plus = bouton("Autres actions")
        plus.setProperty("menu", "true")
        menu = QMenu(plus)
        if c.get("supprime_le"):
            menu.addAction("Restaurer", lambda: page.agir(self.depot_restaurer, app, c["id"]))
        else:
            menu.addAction("Ouvrir le concours", lambda: app.ouvrir_concours(c["id"]))
            menu.addAction("J'ai participé…", lambda: app.declarer_participation(c["id"]))
            menu.addAction("Revérifier la page", lambda: app.actualiser_concours([c["id"]]))
            if ia.AssistantIA(app.depot).active:
                menu.addAction("Lire avec l'IA", lambda: app.analyser_ia([c["id"]]))
            menu.addSeparator()
            menu.addAction("Mettre à la corbeille", lambda: page.agir(self.depot_supprimer, app, c["id"]))
        plus.setMenu(menu)
        participer = bouton("Participer", lambda: app.participer_assiste(c["id"]), "principal")
        participer.setEnabled(c["statut"] == "actif" and not c.get("supprime_le"))
        self.v.addLayout(rangee(participer, plus))
        self.cliquee.connect(lambda: app.fiche(c["id"]))

    @staticmethod
    def depot_supprimer(app, cid):
        app.depot.supprimer_concours(cid)

    @staticmethod
    def depot_restaurer(app, cid):
        app.depot.restaurer_concours(cid)


class PageConcours(Page):
    PAR_PAGE = 24
    TRIS = {"Les plus intéressants": None, "Date limite proche": lambda c: c["date_limite"] or "9999",
            "Valeur la plus haute": lambda c: -(c["valeur_estimee"] or 0), "Les plus récents": lambda c: [-ord(x) for x in c["decouvert_le"]]}
    ETATS = {"Disponibles": {"statut": "actif", "sans_participation": True}, "Disponibles et déjà joués": {"statut": "actif"},
             "Nouveaux": {"statut": "actif", "nouveaux": True}, "Terminés": {"statut": ("expire", "termine")},
             "Écartés ou inaccessibles": {"statut": ("non_eligible", "inaccessible")}, "Tous": {}, "Corbeille": {"inclure_supprimes": True}}

    def __init__(self, app):
        super().__init__(app, "Concours disponibles", "Clique sur une carte pour voir la preuve de chaque information.")
        self.b_ia = bouton("Compléter avec l'IA", app.analyser_ia)
        self.b_propositions = bouton("", self._propositions)
        self.actions(self.b_ia, self.b_propositions)
        f = Carte(marge=12)
        g, champs = Grille(165, maxi=4), []
        f.v.addWidget(g)
        self.texte_, self.mini, self.maxi, self.orga = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.etat, self.type_, self.pays, self.jours, self.tri = (QComboBox() for _ in range(5))
        self.etat.addItems(self.ETATS)
        self.type_.addItem("Tous les lots", "")
        for t in sorted([*TYPES_LOTS, "autre"], key=nom_type):
            self.type_.addItem(nom_type(t), t)
        for l, d in (("Toutes les dates", None), ("2 jours", 2), ("7 jours", 7), ("30 jours", 30)):
            self.jours.addItem(l, d)
        self.tri.addItems(self.TRIS)
        for l, w in (("Recherche", self.texte_), ("Afficher", self.etat), ("Lot", self.type_), ("Se termine dans", self.jours),
                                    ("Organisateur", self.orga), ("Pays", self.pays), ("Valeur minimum (€)", self.mini),
                                    ("Valeur maximum (€)", self.maxi)):
            champs.append(QWidget())
            b = QVBoxLayout(champs[-1])
            b.setContentsMargins(0, 0, 0, 0)
            b.setSpacing(Theme.px(3))
            b.addWidget(texte(l, "doux", False))
            b.addWidget(w)
            w.setAccessibleName(l)
        g.remplir(champs)
        self.minuteur = QTimer(self, singleShot=True, interval=300)
        self.minuteur.timeout.connect(self._debut)
        for w in (self.texte_, self.mini, self.maxi, self.orga):
            w.textChanged.connect(lambda *_: self.minuteur.start())
        for w in (self.etat, self.type_, self.jours, self.pays, self.tri):
            w.currentIndexChanged.connect(lambda *_: self._debut())
        self.tri.setAccessibleName("Trier")
        self.v.addWidget(f)
        self.compte = texte("", "doux", False)
        self.v.addLayout(rangee(self.compte, None, bouton("Effacer les filtres", self.effacer), texte("Trier", "doux", False), self.tri))
        self.grille = Grille(300)
        self.v.addWidget(self.grille)
        self.vide = Carte()
        self.vide.v.addWidget(texte("Aucun concours ne correspond", "section"))
        self.vide.v.addWidget(texte("Élargis les filtres ou lance une nouvelle recherche.", "doux"))
        self.vide.v.addLayout(rangee(bouton("Chercher des concours", app.lancer_decouverte, "principal", "recherche")))
        self.v.addWidget(self.vide)
        self.b_avant, self.b_apres = bouton("Précédents", lambda: self._page(-1), None, "precedent"), bouton("Suivants", lambda: self._page(1), None, "suivant")
        self.numero = texte("", "doux", False)
        self.v.addLayout(rangee(None, self.b_avant, self.numero, self.b_apres, None))
        self.v.addStretch(1)
        self.page_, self._bloque = 0, False
        self._remplir_pays()

    def _remplir_pays(self):
        choisi, pays = self.pays.currentData(), {"Belgique"}
        for r in self.depot.base.tous("SELECT DISTINCT pays_mentionnes FROM conditions WHERE pays_mentionnes IS NOT NULL"):
            try:
                pays |= set(json.loads(r[0]))
            except (TypeError, ValueError):
                pass
        if self.pays.count() != len(pays) + 1:
            self.pays.blockSignals(True)
            self.pays.clear()
            self.pays.addItem("Tous les pays", "")
            for p in ["Belgique", *sorted(pays - {"Belgique"})]:
                self.pays.addItem(p, p)
            self.pays.setCurrentIndex(max(0, self.pays.findData(choisi)))
            self.pays.blockSignals(False)

    def montrer(self, etat: str = "Disponibles", type_lot: str = ""):
        self.effacer(False)
        self._bloque = True
        self.etat.setCurrentText(etat)
        self.type_.setCurrentIndex(max(0, self.type_.findData(type_lot)))
        self._bloque = False
        self._debut()

    def effacer(self, afficher=True):
        self._bloque = True
        for w in (self.texte_, self.mini, self.maxi, self.orga):
            w.clear()
        for w in (self.etat, self.type_, self.jours, self.pays):
            w.setCurrentIndex(0)
        self.minuteur.stop()
        self._bloque = False
        if afficher:
            self._debut()

    def _debut(self):
        if not self._bloque:
            self.page_ = 0
            self.rafraichir()

    def _page(self, sens):
        self.page_ += sens
        self.rafraichir()
        self.verticalScrollBar().setValue(0)

    def _nombre(self, champ):
        try:
            return float(champ.text().replace(",", ".").replace(" ", "")) if champ.text().strip() else None
        except ValueError:
            return None

    def filtres(self) -> dict:
        return {**self.ETATS[self.etat.currentText()], "texte": self.texte_.text().strip(), "lot_type": self.type_.currentData(),
                "jours_max": self.jours.currentData(), "organisateur": self.orga.text().strip(), "pays": self.pays.currentData(),
                "valeur_min": self._nombre(self.mini), "valeur_max": self._nombre(self.maxi)}

    def rafraichir(self):
        self._remplir_pays()
        actif, attente = ia.AssistantIA(self.depot).active, len(ia.lister(self.depot))
        self.b_ia.setVisible(actif)
        self.b_propositions.setVisible(actif or attente > 0)
        self.b_propositions.setText(f"Propositions à vérifier ({attente})")
        l = self.depot.lister_concours(self.filtres())
        if self.etat.currentText() == "Corbeille":
            l = [c for c in l if c["supprime_le"]]
        tri = self.TRIS[self.tri.currentText()]
        if tri:
            l.sort(key=tri)
        pages = max(1, -(-len(l) // self.PAR_PAGE))
        self.page_ = min(max(0, self.page_), pages - 1)
        joues = {r[0] for r in self.depot.base.tous("SELECT concours_id FROM participations WHERE statut NOT IN ('annulee','echec')")}
        debut = self.page_ * self.PAR_PAGE
        self.grille.remplir([CarteConcours(self, c, c["id"] in joues) for c in l[debut:debut + self.PAR_PAGE]])
        self.compte.setText(f"{len(l)} concours")
        self.vide.setVisible(not l)
        self.numero.setText(f"Page {self.page_ + 1} sur {pages}")
        self.b_avant.setEnabled(self.page_ > 0)
        self.b_apres.setEnabled(self.page_ < pages - 1)
        for w in (self.b_avant, self.b_apres, self.numero):
            w.setVisible(pages > 1)

    def agir(self, action, *args):
        action(*args)
        self.app.rafraichir()

    def _propositions(self):
        DialoguePropositions(self.app, self.app).afficher()


# ========================================================== participations
class PageParticipations(Page):
    def __init__(self, app):
        super().__init__(app, "Mes participations", "Une participation n'est « confirmée » qu'avec une preuve.")
        self.actions(bouton("E-mails des organisateurs", lambda: DialogueCourriels(app, app).afficher(), None, "email"))
        self.etat = QComboBox()
        self.etat.setAccessibleName("État")
        for l, c in (("Toutes", ""), ("À suivre", "a_suivre"), *((libelle("participation", s), s) for s in
                     ("en_attente", "a_verifier", "confirmee", "gagnee", "perdue", "annulee", "echec"))):
            self.etat.addItem(l, c)
        self.etat.currentIndexChanged.connect(lambda *_: self.rafraichir())
        self.v.addLayout(rangee(texte("Afficher", "doux", False), self.etat, None, bouton("Modifier…", self.modifier),
                                bouton("Déclarer le résultat…", self.resultat, "principal"), bouton("Annuler la participation", self.annuler)))
        self.tableau = Tableau([("Date", 135), ("Concours", 330), ("État", 105), ("Résultats prévus", 125), ("Prochaine possible", 140),
                                ("Preuve", 300)], hauteur=360)
        self.tableau.active.connect(lambda _i: self.modifier())
        self.tableau.choisi.connect(self._detail)
        self.v.addWidget(self.tableau, 1)
        self.detail = Carte()
        self.t_detail = texte("", "doux")
        self.t_detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.v.addWidget(self.t_detail)
        self.v.addWidget(self.detail)

    def montrer(self, etat: str):
        self.etat.setCurrentIndex(max(0, self.etat.findData(etat)))

    @staticmethod
    def preuve(p: dict) -> str:
        if p.get("preuve_resultat"):
            return p["preuve_resultat"]
        if p.get("preuve"):
            try:
                j = json.loads(p["preuve"])
                message = j.get("message_trouve") or j.get("confirmation")
                return f"{(j.get('origine') or 'page du site').capitalize()} : « {message} »" if message else "Aucun message reconnu"
            except (AttributeError, TypeError, ValueError):
                return p["preuve"]
        return p.get("reference_confirmation") or ""

    def _prochaine(self, p: dict) -> str:
        if p["statut"] in ("annulee", "echec") or p["cstatut"] != "actif":
            return "—"
        try:
            self.depot.verifier_participation_possible(p["concours_id"], "manuelle")
            return "Maintenant"
        except ErreurMetier:
            return {"jour": "Demain", "semaine": "Semaine prochaine"}.get(p["periode_participation"], "Non")

    def rafraichir(self):
        e = self.etat.currentData()
        l = self.depot.participations(None if e == "a_suivre" else e or None)
        if e == "a_suivre":
            l = [p for p in l if p["statut"] in ("en_attente", "a_verifier")]
        statuts = {r[0]: r[1] for r in self.depot.base.tous("SELECT id, statut FROM concours")}
        self.lignes = {p["id"]: {**p, "cstatut": statuts.get(p["concours_id"])} for p in l}
        tons = {"a_verifier": "echeance", "gagnee": "reussite", "confirmee": "reussite", "annulee": "doux", "echec": "doux", "perdue": "doux"}
        self.tableau.remplir([(i, (format_horodatage_fr(p["horodatage"]), p["titre"], libelle("participation", p["statut"]),
                                   format_date_fr(p.get("date_resultats_prevue")), self._prochaine(p), self.preuve(p)), tons.get(p["statut"]))
                              for i, p in self.lignes.items()])

    def _detail(self):
        p = self.lignes.get(self.tableau.id())
        if not p:
            self.t_detail.setText("Choisis une participation pour voir sa preuve et ses notes." if self.lignes else
                                  "Aucune participation. Choisis un concours, puis « Participer ».")
            return
        self.t_detail.setText("\n".join(x for x in (p["titre"], f"Participation {p['numero']} sur {p['nb_participations_autorisees']} "
                              f"{libelle('periode', p['periode_participation'])}, {p['methode']}.", f"Preuve : {self.preuve(p) or 'aucune'}",
                              f"Notes : {p['notes']}" if p.get("notes") else "") if x))

    def _choix(self, ouverte=True):
        p = self.lignes.get(self.tableau.id())
        if not p:
            Messages.info(self, "Sélection", "Choisis d'abord une participation.")
        elif ouverte and p["statut"] in ("gagnee", "perdue"):
            Messages.info(self, "Résultat déjà déclaré", "Le résultat de cette participation est déjà enregistré.")
            p = None
        return p

    def modifier(self):
        p = self._choix()
        if p and DialogueParticipation(self.app, self.depot, p["concours_id"], p["id"]).afficher():
            self.app.rafraichir()

    def resultat(self):
        p = self._choix()
        if p and p["statut"] in ("annulee", "echec"):
            Messages.info(self, "Impossible", "Cette participation n'est pas valide.")
        elif p:
            r = DialogueResultat(self.app, self.depot, p["id"]).afficher()
            if r:
                self.app.rafraichir()
                if r is not True:
                    self.app.avis("Félicitations !", "Ton gain est enregistré dans « Mes gains ».")

    def annuler(self):
        p = self._choix()
        if p and Messages.question(self, "Annuler", "Marquer cette participation comme annulée ?"):
            self.app.proteger(self.depot.modifier_participation, p["id"], statut="annulee")
            self.app.rafraichir()


# ==================================================================== gains
class PageGains(Page):
    def __init__(self, app):
        super().__init__(app, "Mes gains", "Un vrai gain ne se paie pas : méfie-toi des frais demandés.")
        self.actions(bouton("Ajouter un gain…", self.nouveau, "principal", "plus"))
        self.chiffres = {"valeur_commerciale_totale": Chiffre("Valeur des gains", "gains", "reussite"),
                         "valeur_revente_en_attente": Chiffre("Revente estimée, non encaissée", "attente", "doux"),
                         "encaisse": Chiffre("Argent encaissé", "valeur", "reussite")}
        g = Grille(230)
        g.remplir(list(self.chiffres.values()))
        for c in self.chiffres.values():
            c.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            c.setProperty("cliquable", "false")
            c.setCursor(Qt.CursorShape.ArrowCursor)
        self.v.addWidget(g)
        self.v.addLayout(rangee(bouton("Suivre ou modifier…", self.modifier), bouton("Enregistrer une vente…", self.vente),
                                bouton("Ouvrir l'annonce", self.annonce)))
        self.tableau = Tableau([("Lot", 230), ("Valeur", 100), ("Date du gain", 105), ("Organisateur", 150), ("Réclamer avant", 125),
                                ("État", 100), ("Livraison", 180), ("Démarches", 240)], hauteur=300)
        self.tableau.active.connect(lambda _i: self.modifier())
        self.v.addWidget(self.tableau, 1)

    def rafraichir(self):
        b = self.depot.bilan_lots()
        for c, w in self.chiffres.items():
            w.definir(euros(b[c]) or "0 €")
        lignes = []
        for l in self.depot.lots():
            j = jours_restants(l["repondre_avant"]) if l["statut"] == "a_recevoir" else None
            lignes.append((l["id"], (l["nom"], euros(l["valeur_commerciale"]), format_date_fr(l.get("date_resultat")), l.get("organisateur"),
                                     format_date_fr(l["repondre_avant"]) + (" (dépassé)" if j is not None and j < 0 else ""),
                                     libelle("lot", l["statut"]), l["livraison"], l["demarches"]),
                           "danger" if j is not None and j <= 2 else "echeance" if j is not None and j <= 7 else None))
        self.tableau.remplir(lignes)

    def _ouvrir(self, classe, besoin=True):
        if besoin and not self.tableau.id():
            Messages.info(self, "Sélection", "Choisis d'abord un gain.")
        elif classe(self.app, self.depot, *([self.tableau.id()] if besoin else [])).afficher():
            self.app.rafraichir()

    def nouveau(self):
        self._ouvrir(DialogueLot, False)

    def modifier(self):
        self._ouvrir(DialogueLot)

    def vente(self):
        self._ouvrir(DialogueVente)

    def annonce(self):
        r = self.depot.revente(self.tableau.id()) if self.tableau.id() else None
        if r and r.get("url_annonce"):
            ouvrir_url(r["url_annonce"], self)
        else:
            Messages.info(self, "Annonce", "Aucune annonce n'est enregistrée pour ce gain.")


# =========================================================== automatisation
class PageAutomatisation(Page):
    def __init__(self, app):
        super().__init__(app, "Automatisation", "Chancelio prépare. Il n'envoie seul que si le règlement l'autorise explicitement.")
        self.onglets = QTabWidget()
        self.v.addWidget(self.onglets, 1)
        # --- à faire soi-même
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, Theme.px(12), 0, 0)
        v.setSpacing(Theme.px(10))
        self.taches = Tableau([("Priorité", 80), ("Concours", 330), ("Valeur", 100), ("Échéance", 145), ("Pourquoi toi ?", 360)], hauteur=250)
        self.taches.choisi.connect(self._detail)
        self.taches.active.connect(lambda _i: self._sur(app.participer_assiste))
        v.addWidget(self.taches, 1)
        self.detail = Carte()
        self.t_titre, self.t_etapes = texte("", "nom"), texte("", "doux")
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Mes notes")
        self.notes.setAccessibleName("Mes notes")
        self.notes.setTabChangesFocus(True)
        self.notes.setFixedHeight(Theme.px(56))
        self.priorite = QComboBox()
        self.priorite.setAccessibleName("Priorité")
        self.priorite.addItems(["Haute", "Normale", "Basse"])
        self.detail.v.addWidget(self.t_titre)
        self.detail.v.addWidget(self.t_etapes)
        self.detail.v.addWidget(self.notes)
        self.detail.v.addLayout(rangee(texte("Priorité", "doux", False), self.priorite, bouton("Enregistrer les notes", self._noter)))
        self.detail.v.addLayout(rangee(
            bouton("Participer avec mon profil", lambda: self._sur(app.participer_assiste), "principal"),
            bouton("Ouvrir le concours", lambda: self._sur(app.ouvrir_concours), None, "ouvrir"),
            bouton("J'ai participé…", lambda: self._sur(app.declarer_participation)), bouton("Modifier la fiche", lambda: self._sur(app.fiche)),
            bouton("Ignorer", self._traiter)))
        v.addWidget(self.detail)
        self.onglets.addTab(w, "À faire toi-même")
        # --- envoi autorisé
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, Theme.px(12), 0, 0)
        v.setSpacing(Theme.px(10))
        v.addWidget(texte("Ici figurent seulement les concours gratuits, ouverts à la Belgique, dont tu as vérifié le règlement et qui autorisent "
                          "l'envoi automatique. Au moindre doute, le concours revient dans « À faire toi-même ».", "doux"))
        self.limites = texte("", "doux")
        v.addWidget(self.limites)
        v.addLayout(rangee(bouton("Simuler, sans envoi", lambda: self.lancer(True)), bouton("Envoyer la sélection", lambda: self.lancer(False), "principal"),
                           bouton("Voir la fiche", lambda: self.autos.id() and app.fiche(self.autos.id())), bouton("Le faire moi-même", self._manuel)))
        self.autos = Tableau([("Concours", 330), ("Organisateur", 150), ("Valeur", 100), ("Échéance", 145), ("Participations", 140),
                              ("Dernier essai", 240)], True, 200)
        v.addWidget(self.autos, 1)
        v.addWidget(texte("Dernier résultat", "nom"))
        self.sortie = QPlainTextEdit(readOnly=True)
        self.sortie.setAccessibleName("Dernier résultat")
        self.sortie.setFixedHeight(Theme.px(130))
        v.addWidget(self.sortie)
        self.onglets.addTab(w, "Envoi autorisé")

    def rafraichir(self):
        l = self.depot.taches("a_faire")
        self.lignes = {t["id"]: t for t in l}
        self.taches.remplir([(t["id"], (libelle("priorite", t["priorite"]), t["titre"], euros(t.get("valeur_estimee")), reste(t.get("date_limite"))[0],
                                        t["motif"]), None) for t in l])
        self.onglets.setTabText(0, f"À faire toi-même ({len(l)})")
        a = []
        for c in self.depot.lister_concours({"categorie": "automatisable", "statut": "actif"}):
            ps = self.depot.participations(cid=c["id"])
            faits = [p for p in ps if p["statut"] not in ("annulee", "echec")]
            essai = next((p for p in ps if p["methode"] == "automatique"), None)
            a.append((c["id"], (c["titre"], c.get("organisateur"), euros(c.get("valeur_estimee")), reste(c["date_limite"])[0],
                                f"{len(faits)} sur {c['nb_participations_autorisees']} {libelle('periode', c['periode_participation'])}",
                                f"{format_horodatage_fr(essai['horodatage'])}, {libelle('participation', essai['statut']).lower()}" if essai else ""), None))
        self.autos.remplir(a)
        self.onglets.setTabText(1, f"Envoi autorisé ({len(a)})")
        self.limites.setText(f"Aujourd'hui : {self.depot.participations_auto_aujourdhui()} envoi(s) sur {self.depot.parametre_int('max_participations_jour', 20)} "
                             f"autorisés. Délai entre deux envois : {self.depot.parametre_int('delai_entre_participations_s', 20)} s.")

    def _detail(self):
        t = self.lignes.get(self.taches.id())
        self.detail.setEnabled(bool(t))
        self.t_titre.setText(t["titre"] if t else "Choisis un concours dans la liste.")
        self.t_etapes.setText("\n".join(f"{i}. {e}" for i, e in enumerate(t["etapes"], 1)) if t else "")
        self.notes.setPlainText((t or {}).get("notes") or "")
        self.priorite.setCurrentIndex((t["priorite"] - 1) if t else 1)

    def _sur(self, action):
        t = self.lignes.get(self.taches.id())
        if t:
            action(t["concours_id"])

    def _noter(self):
        t = self.lignes.get(self.taches.id())
        if t:
            self.depot.modifier_tache(t["id"], notes=self.notes.toPlainText().strip(), priorite=self.priorite.currentIndex() + 1)
            self.rafraichir()

    def _traiter(self):
        t = self.lignes.get(self.taches.id())
        if t and Messages.question(self, "Ignorer", "Retirer ce concours de la liste à faire ?"):
            self.depot.marquer_tache_traitee(t["id"], self.notes.toPlainText().strip())
            self.app.rafraichir()

    def _manuel(self):
        for cid in self.autos.ids():
            self.depot.ajouter_motif(cid, "formulaire_non_reconnu")
        self.app.rafraichir()

    def lancer(self, simulation: bool):
        ids = self.autos.ids()
        if not ids:
            Messages.info(self, "Sélection", "Choisis au moins un concours.")
        elif simulation or Messages.question(self, "Confirmer l'envoi", f"Envoyer {len(ids)} participation(s) avec les informations de ton profil ?"):
            self.app.participer_auto(ids, simulation)


# ================================================================== comptes
class PageComptes(Page):
    def __init__(self, app):
        super().__init__(app, "Mes comptes", "Ces connexions sont facultatives.")
        c = Carte()
        self.p_google = QVBoxLayout()
        c.v.addWidget(texte("Google", "section"))
        c.v.addLayout(self.p_google)
        c.v.addWidget(texte("Sert uniquement à retrouver les e-mails des organisateurs auprès desquels tu as participé.", "doux"))
        c.v.addWidget(texte("Droit accordé : lire tes messages Gmail. Chancelio ne peut ni envoyer, ni modifier, ni supprimer. Ton mot de passe "
                            "reste chez Google.", "doux"))
        self.b_fichier = bouton("1. Choisir le fichier d'accès…", self.fichier)
        self.b_connecter = bouton("2. Connecter mon compte", app.connecter_google, "principal")
        self.b_lire = bouton("Lire les e-mails maintenant", app.lire_courriels, "principal", "email")
        self.b_couper = bouton("Déconnecter et effacer l'accès", self.deconnecter, "danger")
        c.v.addLayout(rangee(self.b_fichier, self.b_connecter, self.b_lire, self.b_couper))
        self.b_guide = bouton("Lire le guide de connexion", self.guide)
        c.v.addLayout(rangee(self.b_guide))
        self.v.addWidget(c)
        c = Carte()
        c.v.addWidget(texte("Microsoft (Outlook, Hotmail)", "section"))
        c.v.addLayout(rangee(pastille("Non disponible", "neutre")))
        c.v.addWidget(texte("Microsoft demande d'ouvrir un compte Azure pour créer l'accès. Tu peux confirmer ces participations à la main.", "doux"))
        self.v.addWidget(c)
        c = Carte()
        c.v.addWidget(texte("Facebook et Instagram", "section"))
        c.v.addLayout(rangee(pastille("Toujours à la main", "neutre")))
        c.v.addWidget(texte("Chancelio ouvre la publication et indique les actions à faire. Il n'agit jamais à ta place sur un réseau social.", "doux"))
        self.v.addWidget(c)
        self.v.addStretch(1)

    def rafraichir(self):
        g = CompteGoogle(self.depot)
        self.b_connecter.setVisible(g.configure and not g.connecte)
        self.b_fichier.setVisible(not g.connecte)
        self.b_lire.setVisible(g.connecte)
        self.b_couper.setVisible(g.configure or g.connecte)
        etat, ton = ("Connecté en lecture seule", "reussite") if g.connecte else ("Reste à connecter", "echeance") if g.configure else ("Non connecté", "neutre")
        if g.connecte and CoffreSecrets(self.depot.base).etat() == "ouvert":
            etat += f" : {g.adresse()}"
        vider(self.p_google)
        self.p_google.addLayout(rangee(pastille(etat, ton)))
        derniere = self.depot.parametre("derniere_lecture_courriels")
        if g.connecte and derniere:
            self.p_google.addWidget(texte(f"Dernière lecture : {format_horodatage_fr(derniere)}", "petit"))

    def guide(self):
        DialogueGuide(self.app, "CONNEXION_GOOGLE.md").afficher()

    def fichier(self):
        if not ouvrir_coffre(self.app, self.depot):
            return
        f, _ = QFileDialog.getOpenFileName(self, "Fichier d'accès Google", "", "Fichier JSON (*.json)")
        if f:
            def action():
                CompteGoogle(self.depot).importer_application(f)
                Messages.info(self, "Accès enregistré", f"L'accès est dans le coffre chiffré. Tu peux supprimer le fichier téléchargé :\n{f}")
            self.app.proteger(action)
            self.rafraichir()

    def deconnecter(self):
        if Messages.question(self, "Déconnecter", "Effacer l'accès Google et la liste des e-mails reconnus ?\n\nTes participations et tes gains "
                             "sont conservés."):
            self.app.proteger(self.app.effacer_google)
            self.app.rafraichir()


# ============================================================ notifications
class PageNotifications(Page):
    ICONES = {"echeance": ("calendrier", "echeance"), "gain": ("gains", "reussite"), "action": ("attention", "echeance"), "nouveaux": ("concours", "accent_texte"),
              "confirmation": ("valide", "reussite"), "resultat": ("drapeau", "accent_texte")}

    def __init__(self, app):
        super().__init__(app, "Notifications", "Nouveaux concours, dates limites, confirmations et gains.")
        self.actions(bouton("Tout marquer comme lu", self.tout_lire, None, "valide"))
        self.liste = QVBoxLayout()
        self.liste.setSpacing(Theme.px(8))
        self.v.addLayout(self.liste)
        self.v.addStretch(1)

    def rafraichir(self):
        vider(self.liste)
        l = self.depot.notifications(60)
        for n in l:
            c = Carte(True, 12, f"{'' if n['lue'] else 'Non lue. '}{n['titre']}. {n['message'] or ''}")
            nom, couleur = self.ICONES.get(n["sorte"], ("notifications", "accent_texte"))
            i = QLabel()
            i.setPixmap(image(nom, Theme.c[couleur], Theme.px(22)))
            v = QVBoxLayout()
            v.setSpacing(Theme.px(2))
            v.addLayout(rangee(texte(n["titre"], "nom" if not n["lue"] else None, False), *([] if n["lue"] else [pastille("Nouveau", "accent")])))
            if n["message"]:
                v.addWidget(texte(n["message"], "doux"))
            h = rangee(i, etirer=False, espace=12)
            h.addLayout(v, 1)
            h.addWidget(texte(format_horodatage_fr(n["cree_le"]), "petit", False))
            c.v.addLayout(h)
            c.cliquee.connect(lambda n=n: self.ouvrir(n))
            self.liste.addWidget(c)
        if not l:
            c = Carte()
            c.v.addWidget(texte("Aucune notification", "section"))
            c.v.addWidget(texte("Tu seras prévenu ici des dates limites, des confirmations et des gains possibles.", "doux"))
            self.liste.addWidget(c)

    def tout_lire(self):
        self.depot.marquer_notifications_lues()
        self.app.rafraichir()

    def ouvrir(self, n):
        self.depot.marquer_notifications_lues(n["id"])
        if n["cle"].startswith("courriel:"):
            DialogueCourriels(self.app, self.app).afficher()
        elif n["cle"].startswith("reclamation:"):
            self.app.aller("gains")
        elif n["cle"].startswith("resultat:"):
            self.app.aller("participations")
        elif n["concours_id"]:
            self.app.fiche(n["concours_id"])
        else:
            self.app.pages["concours"].montrer("Nouveaux")
            self.app.aller("concours")
        self.app.rafraichir()


# =============================================================== paramètres
class PageParametres(Page):
    NOMBRES = {"frequence_actualisation_heures": ("Recherche automatique, toutes les … heures (0 = jamais)", 0, 720),
               "frequence_courriels_heures": ("Lecture des e-mails, toutes les … heures (0 = jamais)", 0, 720),
               "max_participations_jour": ("Envois automatiques par jour, maximum", 0, 500),
               "delai_entre_participations_s": ("Délai entre deux envois (secondes)", 5, 3600),
               "max_elements_par_source": ("Pages lues par source", 1, 500),
               "delai_min_par_site_s": ("Délai entre deux demandes à un même site (secondes)", 1, 3600),
               "max_requetes_par_site_heure": ("Demandes par site et par heure, maximum", 1, 3600)}
    THEMES = {"auto": "Comme l'ordinateur", "clair": "Clair", "sombre": "Sombre"}
    TAILLES = {"90": "Petite", "100": "Normale", "115": "Grande", "130": "Très grande"}

    def __init__(self, app):
        super().__init__(app, "Paramètres")
        self.onglets = QTabWidget()
        self.v.addWidget(self.onglets, 1)
        p = self.depot.parametres()
        # --- général
        v = self._onglet("Général")
        c = self._carte(v, "Mon profil", "Il préremplit les formulaires que tu ouvres. Il est chiffré.")
        c.v.addLayout(rangee(bouton("Modifier mon profil…", app.ouvrir_profil, "principal", "comptes")))
        c = self._carte(v, "Apparence")
        self.apparence = Formulaire([
            {"cle": "theme", "libelle": "Thème", "type": "liste", "options": list(self.THEMES.values()), "valeur": self.THEMES.get(p["theme"])},
            {"cle": "taille_texte", "libelle": "Taille du texte", "type": "liste", "options": list(self.TAILLES.values()),
             "valeur": self.TAILLES.get(p["taille_texte"], "Normale")},
            {"cle": "animations", "libelle": "Animations discrètes", "type": "case", "valeur": p["animations"] == "1"}], 2)
        c.v.addWidget(self.apparence)
        c.v.addLayout(rangee(bouton("Appliquer l'apparence", self.appliquer_apparence, "principal")))
        c = self._carte(v, "IA facultative", "Chancelio fonctionne entièrement sans IA.")
        self.p_ia = QVBoxLayout()
        c.v.addLayout(self.p_ia)
        c.v.addLayout(rangee(bouton("Régler l'IA…", self.regler_ia)))
        v.addStretch(1)
        # --- automatismes
        v = self._onglet("Arrière-plan")
        c = self._carte(v, "Tâches automatiques", "Elles fonctionnent tant que Chancelio est ouvert.")
        self.nombres = Formulaire([{"cle": k, "libelle": l, "valeur": p[k]} for k, (l, *_) in self.NOMBRES.items()], 2)
        self.cases = Formulaire([
            {"cle": "arriere_plan", "libelle": "Rester actif quand je ferme la fenêtre", "type": "case", "valeur": p["arriere_plan"] == "1"},
            {"cle": "notifications", "libelle": "Afficher les notifications", "type": "case", "valeur": p["notifications"] == "1"},
            {"cle": "sauvegarde_auto", "libelle": "Sauvegarder chaque jour", "type": "case", "valeur": p["sauvegarde_auto"] == "1"}])
        c.v.addWidget(self.nombres)
        c.v.addWidget(self.cases)
        c.v.addLayout(rangee(bouton("Enregistrer", self.enregistrer, "principal")))
        v.addStretch(1)
        # --- données
        v = self._onglet("Données et sécurité")
        c = self._carte(v, "Coffre chiffré", "Il protège ton profil et tes accès.")
        c.v.addLayout(rangee(bouton("Phrase secrète…", self.phrase)))
        c = self._carte(v, "Sauvegardes et exports")
        self.donnees = texte("", "petit")
        c.v.addLayout(rangee(bouton("Sauvegarder maintenant", self.sauvegarder, "principal"), bouton("Restaurer…", self.restaurer),
                             bouton("Reprendre mon ancienne version…", app.reprendre)))
        c.v.addLayout(rangee(bouton("Exporter pour un tableur (CSV)", lambda: self.exporter(self.depot.exporter_csv)),
                             bouton("Exporter mes données (JSON)", lambda: self.exporter(self.depot.exporter_json)),
                             bouton("Ouvrir le dossier", lambda: self._dossier(chemins.dossier_donnees()))))
        c.v.addWidget(self.donnees)
        c = self._carte(v, "Supprimer mes données personnelles", "Efface définitivement profil, accès, participations, gains, e-mails reconnus, "
                        "journal, exports et sauvegardes de cet ordinateur. Les concours trouvés restent.")
        c.v.addLayout(rangee(bouton("Tout supprimer…", self.supprimer, "danger")))
        v.addStretch(1)
        # --- journal
        v = self._onglet("Journal")
        self.niveau = QComboBox()
        self.niveau.setAccessibleName("Niveau")
        for l, n in (("Tout", None), ("Informations", "info"), ("Avertissements", "avertissement"), ("Erreurs", "erreur")):
            self.niveau.addItem(l, n)
        self.niveau.currentIndexChanged.connect(lambda *_: self.rafraichir())
        v.addLayout(rangee(self.niveau, texte("Tes données personnelles y sont masquées.", "doux", False)))
        self.journal = Tableau([("Date", 140), ("Niveau", 110), ("Sujet", 120), ("Message", 600)], hauteur=380)
        v.addWidget(self.journal, 1)
        # --- à propos
        from .. import AUTEUR, NOM_APPLICATION, VERSION
        from .theme import logo
        v = self._onglet("À propos")
        c = Carte()
        i = QLabel()
        i.setPixmap(logo(Theme.px(72)))
        c.v.addWidget(i)
        c.v.addWidget(texte(f"{NOM_APPLICATION} {VERSION}, version de développement", "section"))
        c.v.addWidget(texte(f"Créé par {AUTEUR}. Tes données restent sur cet ordinateur. Aucune statistique n'est envoyée.", "doux"))
        c.v.addWidget(texte("Logiciel libre sous licence GPL-3.0-only, sans garantie. Interface : Qt et PySide6, sous licence LGPL v3.", "petit"))
        c.v.addLayout(rangee(bouton("Lire le guide", lambda: DialogueGuide(app, "INSTALLATION_ET_UTILISATION.md").afficher(), "principal"),
                             bouton("Licences", lambda: DialogueGuide(app, "MENTIONS.txt").afficher()),
                             bouton("Site de Chancelio", lambda: ouvrir_url("https://jessy-piacentini.com/chancelio", app)),
                             bouton("Code source", lambda: ouvrir_url("https://github.com/piacentini-labs/chancelio", app))))
        v.addWidget(c)
        v.addStretch(1)

    def _onglet(self, titre):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, Theme.px(14), 0, 0)
        v.setSpacing(Theme.px(12))
        self.onglets.addTab(w, titre)
        return v

    def _carte(self, v, titre, aide=""):
        c = Carte()
        c.v.addWidget(texte(titre, "section"))
        if aide:
            c.v.addWidget(texte(aide, "doux"))
        v.addWidget(c)
        return c

    def rafraichir(self):
        vider(self.p_ia)
        a = ia.AssistantIA(self.depot)
        self.p_ia.addLayout(rangee(pastille(ia.MODES[a.mode], "reussite" if a.active else "neutre")))
        n = len(list(chemins.dossier_sauvegardes().glob("*.db")))
        dossier = str(chemins.dossier_donnees()).replace(os.sep, os.sep + "\u200b")  # le chemin peut passer à la ligne
        self.donnees.setText(f"{n} sauvegarde(s). Dossier : {dossier}")
        self.journal.remplir([(h["id"], (format_horodatage_fr(h["horodatage"]), h["niveau"].capitalize(), h["categorie"], h["message"]),
                               {"erreur": "danger", "avertissement": "echeance"}.get(h["niveau"])) for h in
                              self.depot.historique(400, self.niveau.currentData())])

    def appliquer_apparence(self):
        v = self.apparence.valeurs()
        self.depot.definir_parametre("theme", next(k for k, l in self.THEMES.items() if l == v["theme"]))
        self.depot.definir_parametre("taille_texte", next(k for k, l in self.TAILLES.items() if l == v["taille_texte"]))
        self.depot.definir_parametre("animations", int(v["animations"]))
        QTimer.singleShot(0, self.app.reconstruire)

    def enregistrer(self):
        valeurs = {}
        for cle, v in self.nombres.valeurs().items():
            nom, mini, maxi = self.NOMBRES[cle]
            if not v.isdigit() or not mini <= int(v) <= maxi:
                Messages.alerte(self, "Réglage à corriger", f"{nom} : entre {mini} et {maxi}.")
                return
            valeurs[cle] = v
        for cle, v in {**valeurs, **{k: int(x) for k, x in self.cases.valeurs().items()}}.items():
            self.depot.definir_parametre(cle, v)
        self.app.avis("Paramètres", "Réglages enregistrés.")

    def regler_ia(self):
        if DialogueIA(self.app, self.depot).afficher():
            self.app.rafraichir()

    def phrase(self):
        coffre = CoffreSecrets(self.depot.base)
        if coffre.etat() == "verrouille" and not ouvrir_coffre(self.app, self.depot):
            if not Messages.question(self, "Phrase oubliée ?", "Effacer définitivement le profil et les accès chiffrés pour choisir une nouvelle "
                                     "phrase ?\n\nTes concours, participations et gains sont conservés."):
                return
            self.depot.base.sauvegarder()
            coffre.tout_effacer()
        if DialoguePhrase(self.app, self.depot).afficher():
            self.app.avis("Phrase secrète", "Elle est enregistrée. Garde-la en lieu sûr.")

    def sauvegarder(self):
        f = self.depot.base.sauvegarder()
        self.depot.journaliser("info", "sauvegarde", f"Sauvegarde manuelle : {f.name}")
        self.rafraichir()
        Messages.info(self, "Sauvegarde", f"Sauvegarde créée :\n{f}")

    def restaurer(self):
        if self.app.tache_en_cours:
            Messages.alerte(self, "Patiente", "Une tâche est en cours. Attends sa fin avant de restaurer.")
            return
        f, _ = QFileDialog.getOpenFileName(self, "Sauvegarde à restaurer", str(chemins.dossier_sauvegardes()), "Sauvegarde (*.db)")
        if f and Messages.question(self, "Restaurer", "Remplacer les données actuelles par cette sauvegarde ?\n\nUne copie de l'état actuel est "
                                   "faite avant."):
            try:
                securite = self.depot.restaurer(f)
            except Exception as e:
                Messages.alerte(self, "Restauration impossible", str(e))
                return
            self.depot.journaliser("avertissement", "sauvegarde", f"Base restaurée depuis {os.path.basename(f)}")
            Messages.info(self, "Restauration terminée", f"Copie de l'état précédent :\n{securite}")
            QTimer.singleShot(0, self.app.reconstruire)

    def exporter(self, action):
        f = action()
        Messages.info(self, "Export terminé", str(f))

    @staticmethod
    def _dossier(d):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def supprimer(self):
        if self.app.tache_en_cours:
            Messages.alerte(self, "Patiente", "Une tâche est en cours. Attends sa fin.")
            return
        mot, ok = QInputDialog.getText(self, "Tout supprimer", "Cette suppression est définitive, sauvegardes comprises.\n\nPour confirmer, écris "
                                       "SUPPRIMER :")
        if not ok:
            return
        if mot.strip() != "SUPPRIMER":
            Messages.info(self, "Rien n'est supprimé", "Le mot écrit ne correspond pas.")
            return
        if CompteGoogle(self.depot).connecte:
            self.app.proteger(self.app.effacer_google)
        self.depot.supprimer_donnees_personnelles()
        Messages.info(self, "Suppression terminée", "Tes données personnelles sont effacées de cet ordinateur.")
        self.app.rafraichir()


PAGES = (("tableau", "Tableau de bord", PageTableau), ("recherche", "Recherche de concours", PageRecherche),
         ("concours", "Concours disponibles", PageConcours), ("participations", "Mes participations", PageParticipations),
         ("gains", "Mes gains", PageGains), ("automatisation", "Automatisation", PageAutomatisation), ("comptes", "Mes comptes", PageComptes),
         ("notifications", "Notifications", PageNotifications), ("parametres", "Paramètres", PageParametres))
