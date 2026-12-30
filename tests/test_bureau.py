"""Interface PySide6 : rubriques, actions, notifications, contrastes, données personnelles."""
import os
import sqlite3
import tempfile
import time
import unittest
from datetime import timedelta
from unittest import mock

from aide import TestAvecBase

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":  # sans cela, le mode sans écran mesure les textes avec une police factice
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))

try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from concours.bureau import application, dialogues, pages
    from concours.bureau.composants import Messages
    from concours.bureau.theme import CLAIR, SOMBRE, Theme
except ImportError:
    QApplication = None
from concours import assistant, chemins, courriels, participation_auto
from concours.db import ErreurBase
from concours.depot import Depot, ErreurMetier
from concours.outils import aujourd_hui


def dans(jours):
    return (aujourd_hui() + timedelta(days=jours)).isoformat()


class TestDonneesInterface(TestAvecBase):
    def concours(self, n=1, **k):
        d = {"titre": f"Gagnez un vélo {n}", "url": f"https://exemple.be/{n}", "gratuit": "oui", "eligible_belgique": "oui", **k}
        return self.depot.ajouter_concours(d, self.depot.source_par_type("manuel")["id"])[0]

    def test_notifications_uniques(self):
        cid = self.concours(date_limite=dans(1))
        self.assertEqual([n["sorte"] for n in self.depot.actualiser_notifications()], ["echeance"])
        self.assertEqual(self.depot.actualiser_notifications(), [])
        self.assertEqual(self.depot.notifications_non_lues(), 1)
        self.assertEqual(self.depot.notifications()[0]["concours_id"], cid)
        self.depot.marquer_notifications_lues()
        self.assertEqual(self.depot.notifications_non_lues(), 0)

    def test_reprise_sans_toucher_a_l_original(self):
        self.concours(7)
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, "donnees"))
            c = sqlite3.connect(os.path.join(t, "donnees", "concours.db"))
            self.depot.base.cx().backup(c)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("UPDATE concours SET titre='Ancien concours'")
            c.commit()  # application encore ouverte : cette écriture n'est que dans le journal WAL

            def lire():
                r = {}
                for n in ("concours.db", "concours.db-wal"):
                    with open(os.path.join(t, "donnees", n), "rb") as b:
                        r[n] = b.read()
                return r
            avant = lire()
            self.concours(8)
            securite = self.depot.base.reprendre(t)
            self.assertEqual(lire(), avant)
            c.close()
            with self.assertRaises(ErreurBase):
                self.depot.base.reprendre(os.path.join(t, "vide"))
        self.assertEqual([x["titre"] for x in self.depot.lister_concours({})], ["Ancien concours"])
        self.assertTrue(securite.is_file())
        self.assertEqual(list(chemins.dossier_donnees().glob("reprise-*")), [])
        with self.assertRaises(ErreurBase):
            self.depot.base.reprendre(chemins.dossier_donnees())

    def test_dossiers_selon_la_version(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"LOCALAPPDATA": t, "XDG_DATA_HOME": t}), \
                mock.patch.object(chemins, "COMPILE", True), mock.patch.object(chemins, "DOSSIER_PROGRAMME", chemins.Path(t) / "prog"):
            os.environ.pop("CONCOURS_HOME", None)
            self.assertEqual(chemins.dossier_donnees().name.lower(), "chancelio")
            os.makedirs(os.path.join(t, "prog"))
            open(os.path.join(t, "prog", "portable.txt"), "w").close()
            self.assertEqual(chemins.dossier_donnees(), chemins.Path(t) / "prog" / "donnees")

    def test_navigateur_sans_isolation_refuse(self):
        with mock.patch.object(assistant, "protection_navigateur", return_value=False), \
                mock.patch.object(assistant.subprocess, "run") as run, self.assertRaises(ErreurMetier):
            assistant.ouvrir_fenetre({})
        run.assert_not_called()

    def test_pas_d_echeance_si_deja_participe(self):
        cid = self.concours(date_limite=dans(1))
        self.depot.enregistrer_participation(cid, "manuelle", "en_attente", date_resultats_prevue=dans(0))
        self.assertEqual([n["sorte"] for n in self.depot.actualiser_notifications()], ["resultat"])

    def test_gain_a_reclamer(self):
        lid = self.depot.ajouter_lot("Télé", repondre_avant=dans(2), livraison="bpost", demarches="Envoyer l'adresse")
        l = self.depot.lots()[0]
        self.assertEqual((l["livraison"], l["demarches"], l["repondre_avant"]), ("bpost", "Envoyer l'adresse", dans(2)))
        self.assertIn("réclamer", self.depot.actualiser_notifications()[0]["titre"])
        with self.assertRaises(ErreurMetier):
            self.depot.modifier_lot(lid, repondre_avant="demain")

    def test_filtres_pays_et_sans_participation(self):
        a, b = self.concours(1), self.concours(2, eligible_belgique="non")
        self.depot.enregistrer_conditions(b, {"pays_mentionnes": ["France"]})
        self.assertEqual([c["id"] for c in self.depot.lister_concours({"pays": "France"})], [b])
        self.assertEqual([c["id"] for c in self.depot.lister_concours({"pays": "Belgique"})], [a])
        self.depot.enregistrer_participation(a, "manuelle", "en_attente")
        self.assertNotIn(a, [c["id"] for c in self.depot.lister_concours({"sans_participation": True})])

    def test_participations_par_mois(self):
        self.depot.enregistrer_participation(self.concours(), "manuelle", "en_attente")
        l = self.depot.participations_par_mois()
        self.assertEqual((len(l), l[-1]), (6, (aujourd_hui().isoformat()[:7], 1)))
        self.assertEqual(sorted(l), l)

    def test_suppression_des_donnees_personnelles(self):
        cid = self.concours(notes="note privée")
        self.depot.enregistrer_participation(cid, "manuelle", "en_attente", notes="secretissime")
        self.depot.ajouter_lot("Télé")
        with mock.patch.object(participation_auto, "Profil", participation_auto.Profil):
            try:
                participation_auto.Profil(self.depot).enregistrer({"prenom": "Zoé", "nom": "Essai", "email": "z@exemple.be"})
            except Exception:  # sans trousseau : le reste est contrôlé quand même
                pass
        self.depot.base.sauvegarder()
        self.depot.exporter_json()
        chemin = self.depot.base.chemin
        self.depot.supprimer_donnees_personnelles()
        for t in ("participations", "lots", "secrets", "coffre_cles", "historique", "courriels", "notifications"):
            self.assertEqual(self.depot.base.valeur(f"SELECT COUNT(*) FROM {t}"), 0, t)
        self.assertIsNone(self.depot.concours(cid)["notes"])
        self.assertEqual(list(chemins.dossier_sauvegardes().glob("*.db*")) + list(chemins.dossier_exports().iterdir()), [])
        self.assertFalse(self.depot.arret.actif)
        self.depot.base.fermer()
        for f in os.scandir(os.path.dirname(chemin)):
            if f.is_file():
                with open(f.path, "rb") as b:
                    contenu = b.read()
                self.assertNotIn(b"secretissime", contenu, f.name)
                self.assertNotIn("note privée".encode(), contenu, f.name)


@unittest.skipIf(QApplication is None, "PySide6 absent")
class TestBureau(TestAvecBase):
    concours = TestDonneesInterface.concours

    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication(["test"])
        self.messages = []
        for nom, f in (("info", lambda p, t, m: self.messages.append((t, m))), ("alerte", lambda p, t, m: self.messages.append((t, m))),
                       ("question", lambda *a: True)):
            p = mock.patch.object(Messages, nom, staticmethod(f))
            p.start()
            self.addCleanup(p.stop)
        self.a, self.b = self.concours(1, valeur_estimee=900, date_limite=dans(2)), self.concours(2, titre="Voyage à gagner", lot_type="voyage")
        self.f = application.Application(self.depot)
        self.f.horloge = None
        self.f.resize(1280, 820)
        self.f.show()
        self.f.demarrer()
        self.f.minuteur.stop()

    def tearDown(self):
        self.f.hide()
        self.f.deleteLater()
        self.app.processEvents()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        super().tearDown()

    def attendre(self, condition, delai=8):
        fin = time.time() + delai
        while time.time() < fin and not condition():
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition(), "délai dépassé")

    def bouton(self, parent, texte):
        return next(b for b in parent.findChildren(QPushButton) if b.text() == texte and not b.isHidden())

    def test_neuf_rubriques_dans_les_deux_themes(self):
        self.assertEqual([n for _, n, _ in pages.PAGES], ["Tableau de bord", "Recherche de concours", "Concours disponibles", "Mes participations",
                         "Mes gains", "Automatisation", "Mes comptes", "Notifications", "Paramètres"])
        with self.assertNoLogs("concours.bureau", "ERROR"):
            for theme, taille in (("clair", 100), ("sombre", 130)):
                self.depot.definir_parametre("theme", theme)
                self.depot.definir_parametre("taille_texte", taille)
                self.f.reconstruire()
                self.assertEqual(Theme.sombre, theme == "sombre")
                self.f.resize(900, 640)
                for cle, b in self.f.navigation.items():
                    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
                    self.app.processEvents()
                    page = self.f.pages[cle]
                    self.assertIs(self.f.pile.currentWidget(), page)
                    self.assertLessEqual(page.widget().width(), page.viewport().width(), f"{cle} coupée en {taille} %")

    def test_contrastes(self):
        def lum(h):
            v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
            return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]

        def contraste(a, b):
            a, b = sorted((lum(a), lum(b)), reverse=True)
            return (a + .05) / (b + .05)
        for c in (CLAIR, SOMBRE):
            paires = [(t, f, 4.5) for t in ("texte", "doux") for f in ("fond", "carte", "creux", "barre")]
            paires += [(t, f, 4.5) for t in ("accent_texte", "reussite", "echeance", "danger") for f in (f"{t.split('_')[0]}_fond", "carte", "fond")]
            paires += [("sur_accent", "accent", 4.5), ("bord_champ", "carte", 3), ("bord_champ", "fond", 3), ("accent", "carte", 3), ("accent", "fond", 3)]
            for t, f, mini in paires:
                self.assertGreaterEqual(contraste(c[t], c[f]), mini, f"{t} sur {f}")

    def test_filtres_et_cartes(self):
        p = self.f.pages["concours"]
        self.f.aller("concours")
        self.assertEqual(len(p.grille.cartes), 2)
        p.type_.setCurrentIndex(p.type_.findData("voyage"))
        self.assertEqual([c.cid for c in p.grille.cartes], [self.b])
        p.effacer()
        p.mini.setText("500")
        self.attendre(lambda: len(p.grille.cartes) == 1)
        self.assertEqual(p.grille.cartes[0].cid, self.a)
        p.agir(p.grille.cartes[0].depot_supprimer, self.f, self.a)
        self.assertFalse(p.vide.isHidden())
        p.montrer("Corbeille")
        self.assertEqual([c.cid for c in p.grille.cartes], [self.a])

    def test_titre_externe_jamais_interprete(self):
        self.depot.modifier_concours(self.a, {"titre": "<b>Vélo</b><img src=x>"})
        self.f.aller("concours")
        l = [x for x in self.f.pages["concours"].findChildren(QLabel) if "Vélo" in x.text()]
        self.assertTrue(l and all(x.textFormat() == Qt.TextFormat.PlainText for x in l))

    def test_fiche_modifie_et_refuse(self):
        d = dialogues.FicheConcours(self.f, self.depot, self.a)
        d.form.definir("valeur_estimee", "1 250,50")
        d.form.definir("date_limite", "31/12/2027")
        self.assertEqual(d.valider(), self.a)
        c = self.depot.concours(self.a)
        self.assertEqual((c["valeur_estimee"], c["date_limite"]), (1250.5, "2027-12-31"))
        d.form.definir("date_limite", "45/99/2027")
        d._valider()
        self.assertEqual(self.messages[-1][0], "Saisie à corriger")
        d.form.definir("date_limite", "")
        d.form_k.definir("automatisation", "Autorisée (explicitement)")
        with self.assertRaises(ErreurMetier):  # règlement non lu
            d.valider()

    def test_nouveau_concours_et_doublon(self):
        d = dialogues.FicheConcours(self.f, self.depot)
        d.form.definir("titre", "Gagnez une console")
        d.form.definir("url", "https://exemple.be/console")
        self.assertEqual(self.depot.concours(d.valider())["titre"], "Gagnez une console")
        with self.assertRaises(ErreurMetier):
            d.valider()

    def test_participation_resultat_et_gain(self):
        d = dialogues.DialogueParticipation(self.f, self.depot, self.a)
        pid = d.valider()
        self.f.aller("participations")
        p = self.f.pages["participations"]
        p.tableau.choisir(pid)
        self.assertIn("Gagnez un vélo 1", p.t_detail.text())
        r = dialogues.DialogueResultat(self.f, self.depot, pid, "Gagné")
        with self.assertRaises(ErreurMetier):  # preuve obligatoire
            r.valider()
        r.form.definir("preuve", "Courrier du 3 mars")
        r.form.definir("repondre_avant", "01/02/2099")
        lid = r.valider()
        self.assertEqual(self.depot.lot(lid)["repondre_avant"], "2099-02-01")
        self.f.aller("gains")
        g = self.f.pages["gains"].tableau
        self.assertEqual((g.rowCount(), g.item(0, 4).text()), (1, "01/02/2099"))
        l = dialogues.DialogueLot(self.f, self.depot, lid)
        l.form.definir("livraison", "Retrait en magasin")
        l.valider()
        self.assertEqual(self.depot.lot(lid)["livraison"], "Retrait en magasin")
        v = dialogues.DialogueVente(self.f, self.depot, lid)
        v.form.definir("prix", "100")
        v.form.definir("frais_plateforme", "10")
        self.assertIn("90,00", v.net.text())
        v.form.definir("vendu", True)
        v.valider()
        self.assertEqual(self.depot.bilan_lots()["encaisse"], 90)

    def test_automatisation_notes(self):
        self.f.voir_tache(self.b)
        p = self.f.pages["automatisation"]
        self.assertEqual(p.lignes[p.taches.id()]["concours_id"], self.b)
        p.notes.setPlainText("Réponse : 12")
        p._noter()
        self.assertEqual(p.lignes[p.taches.id()]["notes"], "Réponse : 12")

    def test_tache_de_fond_et_erreur(self):
        vus = []
        self.assertTrue(self.f.executer_fond("Essai", lambda p: (p("moitié", .5), 7)[1], vus.append))
        self.assertFalse(self.f.executer_fond("Autre", lambda p: 1))
        self.attendre(lambda: vus)
        self.assertEqual((vus, self.f.tache_en_cours), ([7], None))

        def casse(_p):
            raise ErreurMetier("panne")
        with self.assertLogs("concours.bureau", "ERROR"):
            self.f.executer_fond("Essai", casse)
            self.attendre(lambda: self.f.tache_en_cours is None)
        self.assertEqual(self.messages[-1], ("Essai", "panne"))

    def test_arret_urgence(self):
        self.f.basculer_arret()
        self.assertTrue(self.depot.arret.actif and not self.f.bandeau.isHidden())
        self.f.lancer_decouverte()
        self.assertIsNone(self.f.tache_en_cours)
        self.assertEqual(self.messages[-1][0], "Arrêt d'urgence actif")
        self.f.basculer_arret()
        self.assertTrue(not self.depot.arret.actif and self.f.bandeau.isHidden())

    def test_notifications_affichees_et_ouvertes(self):
        self.assertEqual(self.f.navigation["notifications"].text(), "Notifications (1)")
        self.f.aller("notifications")
        with mock.patch.object(self.f, "fiche") as fiche:
            self.f.pages["notifications"].ouvrir(self.depot.notifications()[0])
        fiche.assert_called_once_with(self.a)
        self.assertEqual(self.f.navigation["notifications"].text(), "Notifications")

    def test_parametres(self):
        p = self.f.pages["parametres"]
        p.nombres.definir("max_participations_jour", "9999")
        p.enregistrer()
        self.assertEqual((self.messages[-1][0], self.depot.parametre("max_participations_jour")), ("Réglage à corriger", "20"))
        p.nombres.definir("max_participations_jour", "5")
        p.enregistrer()
        self.assertEqual(self.depot.parametre("max_participations_jour"), "5")
        p.apparence.definir("theme", "Sombre")
        p.appliquer_apparence()
        self.attendre(lambda: Theme.sombre)

    def test_suppression_demande_le_mot(self):
        self.depot.enregistrer_participation(self.a, "manuelle", "en_attente")
        for mot, reste in (("oui", 1), ("SUPPRIMER", 0)):
            with mock.patch.object(pages.QInputDialog, "getText", return_value=(mot, True)):
                self.f.pages["parametres"].supprimer()
            self.assertEqual(self.depot.base.valeur("SELECT COUNT(*) FROM participations"), reste)

    def test_restauration(self):
        f = self.depot.base.sauvegarder()
        self.depot.supprimer_concours(self.a)
        with mock.patch.object(pages.QFileDialog, "getOpenFileName", return_value=(str(f), "")):
            self.f.pages["parametres"].restaurer()
        self.assertEqual(self.messages[-1][0], "Restauration terminée")
        self.assertIsNone(self.depot.concours(self.a)["supprime_le"])

    def test_reprise_d_une_base_sans_les_nouveaux_reglages(self):
        """Une ancienne base ignore le thème et la taille du texte : la fenêtre restait vide après la reprise."""
        with tempfile.TemporaryDirectory() as t:
            c = sqlite3.connect(os.path.join(t, "concours.db"))
            self.depot.base.cx().backup(c)
            c.execute("DELETE FROM parametres")
            c.execute("DELETE FROM sources")
            c.commit()
            c.close()
            for action in ("reprendre", "restaurer"):
                with mock.patch.object(application.QFileDialog, "getExistingDirectory", return_value=t), \
                        mock.patch.object(pages.QFileDialog, "getOpenFileName", return_value=(os.path.join(t, "concours.db"), "")):
                    self.f.reprendre() if action == "reprendre" else self.f.pages["parametres"].restaurer()
                ancien = self.f.pages["tableau"]
                self.attendre(lambda: self.f.pages["tableau"] is not ancien and self.f.centralWidget().isVisible())
                self.assertEqual(self.f.pile.currentWidget(), self.f.pages[self.f.page_courante])
                self.assertEqual(self.depot.base.valeur("SELECT COUNT(*) FROM parametres WHERE cle='theme'"), 1)
                self.assertGreater(len(self.depot.sources()), 2)
                self.f.aller("concours")
                self.assertTrue(self.f.pages["concours"].isVisible())

    def test_guides_integres(self):
        for f in ("INSTALLATION_ET_UTILISATION.md", "CONNEXION_GOOGLE.md", "IA_FACULTATIVE.md", "MENTIONS.txt"):
            self.assertGreater(len(dialogues.DialogueGuide(self.f, f).vue.toPlainText()), 300)

    def test_autocontrole_refuse_les_vraies_donnees(self):
        from concours.bureau import verification
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CONCOURS_HOME": d}):
            base, rapport = os.path.join(d, "concours.db"), os.path.join(d, "rapport.json")
            with open(base, "wb") as f:
                f.write(b"donnees")
            self.assertEqual(verification.verifier(rapport), 1)
            with open(rapport, encoding="utf-8") as f:
                self.assertIn("contient déjà des données", f.read())
            with open(base, "rb") as f:
                self.assertEqual(f.read(), b"donnees")

    def test_boites_a_messages(self):
        for classe in (dialogues.DialogueCourriels, dialogues.DialoguePropositions):
            d = classe(self.f, self.f)
            self.assertIn("Aucun", d.detail.text())
        d = dialogues.DialogueIA(self.f, self.depot)
        self.assertFalse(d.form.champs["adresse"].isEnabled())
        d.form.definir("mode", "En ligne") if "En ligne" in [d.form.champs["mode"].itemText(i) for i in range(3)] else None
        self.assertTrue(d.valider())


if __name__ == "__main__":
    unittest.main()
