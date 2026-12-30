"""Base de données, concours (ajout/modification/suppression logique), doublons, persistance, sauvegardes."""
import sqlite3
import unittest

from aide import TestAvecBase


class TestCreationBase(TestAvecBase):
    def test_tables_creees(self):
        tables = {r[0] for r in self.base.tous("SELECT name FROM sqlite_master WHERE type='table'")}
        attendues = {"concours", "organisateurs", "sources", "conditions", "participations", "taches_manuelles",
                     "resultats", "lots", "reventes", "historique", "parametres", "secrets", "file_decouverte",
                     "schema_version"}
        self.assertTrue(attendues <= tables, attendues - tables)

    def test_version_et_index(self):
        from concours.db import VERSION_SCHEMA
        self.assertEqual(self.base.version(), VERSION_SCHEMA)
        index = {r[0] for r in self.base.tous("SELECT name FROM sqlite_master WHERE type='index'")}
        for i in ("idx_concours_statut", "idx_concours_date_limite", "uq_tache_ouverte", "idx_part_concours"):
            self.assertIn(i, index)

    def test_cles_etrangeres_actives(self):
        self.assertEqual(self.base.valeur("PRAGMA foreign_keys"), 1)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.base.transaction() as c:
                c.execute("INSERT INTO participations(concours_id, horodatage, methode, statut, periode_cle, numero, modifie_le) "
                          "VALUES (999, '2026-01-01T00:00:00', 'manuelle', 'en_attente', 'total', 1, '2026-01-01T00:00:00')")

    def test_contraintes_dates_et_valeurs(self):
        cid = self.concours()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.base.transaction() as c:
                c.execute("UPDATE concours SET date_limite='31/12/2026' WHERE id=?", (cid,))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.base.transaction() as c:
                c.execute("UPDATE concours SET valeur_estimee=-5 WHERE id=?", (cid,))

    def test_parametres_et_sources_par_defaut(self):
        self.assertEqual(self.depot.parametre("pays_residence"), "Belgique")
        self.assertEqual(self.depot.parametre("arret_urgence"), "0")
        noms = [s["nom"] for s in self.depot.sources()]
        self.assertIn("Ajout manuel", noms)
        self.assertTrue(any("Face à la crise" in n for n in noms))

    def test_migration_idempotente(self):
        from concours.db import VERSION_SCHEMA
        self.base.migrer()
        self.base.migrer()
        self.assertEqual(self.base.valeur("SELECT COUNT(*) FROM schema_version"), VERSION_SCHEMA)


class TestConcours(TestAvecBase):
    def test_ajout(self):
        cid = self.concours(organisateur="Delhaize", date_limite="2099-12-31")
        c = self.depot.concours(cid)
        self.assertEqual(c["titre"], "Gagnez une PS5")
        self.assertEqual(c["organisateur"], "Delhaize")
        self.assertEqual(c["date_limite"], "2099-12-31")
        self.assertEqual(c["statut"], "actif")
        self.assertIsNotNone(c["decouvert_le"])
        self.assertGreater(c["score"], 0)

    def test_modification(self):
        cid = self.concours()
        self.depot.modifier_concours(cid, {"titre": "Nouveau titre", "valeur_estimee": "1 200,50 €", "date_limite": "2099-01-15"})
        c = self.depot.concours(cid)
        self.assertEqual(c["titre"], "Nouveau titre")
        self.assertAlmostEqual(c["valeur_estimee"], 1200.50)
        self.assertEqual(c["date_limite"], "2099-01-15")

    def test_modification_invalide_refusee(self):
        from concours.depot import ErreurMetier
        cid = self.concours()
        with self.assertRaises(ErreurMetier):
            self.depot.modifier_concours(cid, {"date_limite": "pas une date"})
        with self.assertRaises(ErreurMetier):
            self.depot.modifier_concours(cid, {"titre": "  "})

    def test_suppression_logique_et_restauration(self):
        cid = self.concours()
        self.depot.supprimer_concours(cid)
        self.assertIsNotNone(self.base.un("SELECT 1 FROM concours WHERE id=?", (cid,)), "la ligne doit rester en base")
        self.assertEqual(self.depot.lister_concours(), [])
        self.assertEqual(len(self.depot.lister_concours({"inclure_supprimes": True})), 1)
        self.assertEqual(self.depot.taches(), [])
        self.depot.restaurer_concours(cid)
        self.assertEqual(len(self.depot.lister_concours()), 1)

    def test_historique_journalise(self):
        cid = self.concours()
        self.assertTrue(any(h["concours_id"] == cid for h in self.depot.historique()))


class TestDoublons(TestAvecBase):
    def test_normalisation(self):
        from concours.outils import normaliser_url
        a = normaliser_url("https://www.Exemple.be/concours/1/?utm_source=fb&b=2&a=1#haut")
        b = normaliser_url("http://exemple.be/concours/1?a=1&b=2&fbclid=xyz")
        self.assertEqual(a, b)
        self.assertNotEqual(normaliser_url("https://exemple.be/concours/1"), normaliser_url("https://exemple.be/concours/2"))

    def test_doublon_non_recree(self):
        cid1, cree1 = self.depot.ajouter_concours({"url": "https://www.exemple.be/jeu?utm_campaign=x", "titre": "A"})
        cid2, cree2 = self.depot.ajouter_concours({"url": "https://exemple.be/jeu/", "titre": "B"})
        self.assertTrue(cree1)
        self.assertFalse(cree2)
        self.assertEqual(cid1, cid2)
        self.assertEqual(self.base.valeur("SELECT COUNT(*) FROM concours"), 1)

    def test_modifier_url_vers_doublon_refuse(self):
        from concours.depot import ErreurMetier
        self.concours(url="https://a.be/1")
        cid2 = self.concours(url="https://a.be/2")
        with self.assertRaises(ErreurMetier):
            self.depot.modifier_concours(cid2, {"url": "https://www.a.be/1/"})

    def test_import_fichier_avec_doublons(self):
        import os
        from concours.decouverte import Decouverte
        self.concours(url="https://deja.be/x")
        f = os.path.join(self.dossier, "liste.csv")
        with open(f, "w", encoding="utf-8") as h:
            h.write("titre;url\nA;https://nouveau.be/a\nA bis;https://www.nouveau.be/a/?utm_source=x\nB;https://deja.be/x\nC;pas-une-url\n")
        ajoutees, connues, invalides = Decouverte(self.depot).importer_fichier(f)
        self.assertEqual(ajoutees, 1)
        self.assertEqual(connues, 2)
        self.assertEqual(len(invalides), 1)


class TestPersistance(TestAvecBase):
    def test_donnees_conservees_apres_redemarrage(self):
        cid = self.concours()
        pid = self.depot.enregistrer_participation(cid, "manuelle", reference="REF-1")
        self.depot.definir_parametre("max_participations_jour", "7")
        d = self.rouvrir()
        self.assertEqual(d.concours(cid)["titre"], "Gagnez une PS5")
        self.assertEqual(d.participation(pid)["reference_confirmation"], "REF-1")
        self.assertEqual(d.parametre("max_participations_jour"), "7")
        self.assertEqual(d.base.valeur("SELECT COUNT(*) FROM concours"), 1)

    def test_sauvegarde_et_restauration(self):
        cid = self.concours()
        sauvegarde = self.base.sauvegarder()
        self.assertTrue(sauvegarde.exists())
        self.depot.modifier_concours(cid, {"titre": "Modifié après sauvegarde"})
        self.concours(url="https://autre.be/2")
        securite = self.base.restaurer(sauvegarde)
        self.assertTrue(securite.exists())
        self.assertEqual(self.depot.concours(cid)["titre"], "Gagnez une PS5")
        self.assertEqual(self.base.valeur("SELECT COUNT(*) FROM concours"), 1)

    def test_restauration_fichier_invalide(self):
        import os
        from concours.db import ErreurBase
        f = os.path.join(self.dossier, "faux.db")
        with open(f, "wb") as h:
            h.write(b"ceci n'est pas une base")
        with self.assertRaises(ErreurBase):
            self.base.restaurer(f)

    def test_exports(self):
        self.concours()
        dossier = self.depot.exporter_csv()
        self.assertTrue((dossier / "concours.csv").exists())
        f = self.depot.exporter_json()
        self.assertIn("Gagnez une PS5", f.read_text(encoding="utf-8"))


class TestSecrets(TestAvecBase):
    def test_profil_chiffre(self):
        from concours.participation_auto import Profil
        p = Profil(self.depot)
        from concours.coffre import CoffreSecrets, protection_systeme_disponible
        if not protection_systeme_disponible():  # Linux sans trousseau
            CoffreSecrets(self.base).definir_phrase("phrase de test")
        p.enregistrer({"prenom": "Jeanne", "nom": "Testeur", "email": "jeanne.testeur@example.org"})
        brut = bytes(self.base.valeur("SELECT valeur_chiffree FROM secrets WHERE cle='profil_participant'"))
        self.assertNotIn(b"jeanne", brut.lower())
        self.assertNotIn(b"Testeur", brut)
        self.assertEqual(p.lire()["email"], "jeanne.testeur@example.org")
        # aucune trace en clair dans le fichier de base
        self.base.cx().execute("PRAGMA wal_checkpoint(TRUNCATE)")
        contenu = self.base.chemin.read_bytes()
        self.assertNotIn(b"jeanne.testeur", contenu)

    def test_journal_masque_les_secrets(self):
        from concours import journal
        txt = journal.masquer("password=Secret123 token: abcdef contact jeanne@example.org")
        self.assertNotIn("Secret123", txt)
        self.assertNotIn("abcdef", txt)
        self.assertNotIn("jeanne@example.org", txt)


if __name__ == "__main__":
    unittest.main()
