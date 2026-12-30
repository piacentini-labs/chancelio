import json
import os
import sys
import unittest
from unittest import mock

from aide import TestAvecBase

PROFIL = {"prenom": "Zoé", "nom": "Testeur", "email": "zoe@exemple.be"}
PHRASE = "une phrase de test"


class TestCoffrePhrase(TestAvecBase):
    """Sans protection du système : version portable, ou Linux sans trousseau."""

    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"CHANCELIO_PORTABLE": "1"})
        p.start()
        self.addCleanup(p.stop)

    def coffre(self):
        from concours.coffre import CoffreSecrets
        return CoffreSecrets(self.base)

    def test_phrase_obligatoire(self):
        from concours.coffre import CoffreVerrouille
        self.assertEqual(self.coffre().etat(), "vide")
        with self.assertRaises(CoffreVerrouille):
            self.coffre().definir("profil", PROFIL)
        self.assertEqual(self.base.valeur("SELECT COUNT(*) FROM secrets"), 0)

    def test_cycle_complet(self):
        from concours.coffre import CoffreVerrouille, PhraseIncorrecte
        c = self.coffre()
        c.definir_phrase(PHRASE)
        c.definir("profil", PROFIL)
        self.assertEqual(c.protections(), {"phrase"})
        self.rouvrir()
        c = self.coffre()
        self.assertEqual(c.etat(), "verrouille")
        with self.assertRaises(CoffreVerrouille):
            c.lire("profil")
        with self.assertRaises(PhraseIncorrecte):
            c.deverrouiller("mauvaise phrase")
        c.deverrouiller(PHRASE)
        self.assertEqual(c.lire("profil"), PROFIL)
        c.definir_phrase("une autre phrase")
        self.rouvrir()
        c = self.coffre()
        with self.assertRaises(PhraseIncorrecte):
            c.deverrouiller(PHRASE)
        c.deverrouiller("une autre phrase")
        self.assertEqual(c.lire("profil"), PROFIL, "changer de phrase conserve les données")

    def test_rien_en_clair_sur_le_disque(self):
        from concours.participation_auto import Profil
        self.coffre().definir_phrase(PHRASE)
        Profil(self.depot).enregistrer(PROFIL)
        self.base.sauvegarder()
        self.base.fermer()
        for racine, _, fichiers in os.walk(self.dossier):
            for f in fichiers:
                with open(os.path.join(racine, f), "rb") as h:
                    contenu = h.read()
                for secret in ("zoe@exemple.be", "Testeur", PHRASE):
                    self.assertNotIn(secret.encode("utf-8"), contenu, f)

    def test_donnee_alteree_ou_deplacee(self):
        from concours.secrets_locaux import ErreurSecret
        c = self.coffre()
        c.definir_phrase(PHRASE)
        c.definir("a", 1)
        self.base.executer("INSERT INTO secrets SELECT 'b', valeur_chiffree, modifie_le FROM secrets WHERE cle='a'")
        with self.assertRaises(ErreurSecret):
            c.lire("b")
        brut = bytearray(self.base.valeur("SELECT valeur_chiffree FROM secrets WHERE cle='a'"))
        brut[-1] ^= 1
        self.base.executer("UPDATE secrets SET valeur_chiffree=? WHERE cle='a'", (bytes(brut),))
        with self.assertRaises(ErreurSecret):
            c.lire("a")

    def test_phrase_trop_courte_et_effacement(self):
        from concours.secrets_locaux import ErreurSecret
        c = self.coffre()
        with self.assertRaises(ErreurSecret):
            c.definir_phrase("court")
        c.definir_phrase(PHRASE)
        c.definir("a", 1)
        cid = self.concours()
        c.tout_effacer()
        self.assertEqual((c.etat(), c.lire("a")), ("vide", None))
        self.assertIsNotNone(self.depot.concours(cid))

    def test_restauration_reverrouille(self):
        c = self.coffre()
        c.definir_phrase(PHRASE)
        c.definir("a", 1)
        copie = self.base.sauvegarder()
        c.tout_effacer()
        self.base.restaurer(copie)
        c = self.coffre()
        self.assertEqual(c.etat(), "verrouille")
        c.deverrouiller(PHRASE)
        self.assertEqual(c.lire("a"), 1)


@unittest.skipUnless(sys.platform == "win32", "protection Windows")
class TestCoffreWindows(TestAvecBase):
    def test_automatique_puis_autre_ordinateur(self):
        from concours import coffre
        c = coffre.CoffreSecrets(self.base)
        c.definir("profil", PROFIL)
        self.rouvrir()
        c = coffre.CoffreSecrets(self.base)
        self.assertEqual(c.lire("profil"), PROFIL, "aucune phrase demandée sur l'ordinateur d'origine")
        c.definir_phrase(PHRASE)
        self.rouvrir()
        c = coffre.CoffreSecrets(self.base)
        with mock.patch.object(coffre, "dpapi_dechiffrer", side_effect=coffre.ErreurSecret("autre compte")):
            self.assertEqual(c.etat(), "verrouille")
            c.deverrouiller(PHRASE)
            self.assertEqual(c.lire("profil"), PROFIL)
        c.definir_phrase(PHRASE, exiger=True)
        self.rouvrir()
        self.assertEqual(coffre.CoffreSecrets(self.base).etat(), "verrouille")

    def test_profil_de_la_version_1_0_0(self):
        from concours.participation_auto import Profil
        from concours.secrets_locaux import chiffrer
        self.base.executer("INSERT INTO secrets VALUES ('profil_participant', ?, 'x')",
                           (chiffrer(json.dumps(PROFIL).encode("utf-8")),))
        self.assertEqual(Profil(self.depot).lire(), PROFIL)
        self.assertTrue(bytes(self.base.valeur("SELECT valeur_chiffree FROM secrets")).startswith(b"CH1"))
        self.assertEqual(Profil(self.depot).lire(), PROFIL)


class TestTrousseauLinux(TestAvecBase):
    def test_trousseau(self):
        from concours import coffre
        rangement = {}
        faux = mock.Mock(set_password=lambda s, n, v: rangement.update({n: v}), get_password=lambda s, n: rangement.get(n))
        with mock.patch.object(coffre.sys, "platform", "linux"), mock.patch.object(coffre, "_trousseau", lambda: faux):
            coffre.CoffreSecrets(self.base).definir("a", {"x": 1})
            self.rouvrir()
            self.assertEqual(coffre.CoffreSecrets(self.base).lire("a"), {"x": 1})
            self.assertEqual(len(rangement), 1)
            self.rouvrir()
            rangement.clear()
            self.assertEqual(coffre.CoffreSecrets(self.base).etat(), "verrouille")


if __name__ == "__main__":
    unittest.main()
