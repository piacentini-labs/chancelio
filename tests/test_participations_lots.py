"""Participations, limites, doublons de soumission, résultats, lots et revente."""
import sqlite3
import unittest
from datetime import datetime, timedelta

from aide import TestAvecBase

from concours.depot import ErreurMetier as ErreurOuStatut


class TestParticipations(TestAvecBase):
    def test_enregistrement(self):
        cid = self.concours(date_resultats="2099-01-10")
        pid = self.depot.enregistrer_participation(cid, "manuelle", reference="ABC123", confirmation_recue=True,
                                                   statut="confirmee", notes="via le site")
        p = self.depot.participation(pid)
        self.assertEqual(p["methode"], "manuelle")
        self.assertEqual(p["statut"], "confirmee")
        self.assertEqual(p["reference_confirmation"], "ABC123")
        self.assertEqual(p["numero"], 1)
        self.assertEqual(p["periode_cle"], "total")
        self.assertEqual(p["date_resultats_prevue"], "2099-01-10")
        self.assertEqual(self.depot.taches(), [], "la tâche manuelle est fermée après la participation")

    def test_confirmee_exige_une_preuve(self):
        from concours.depot import PreuveManquante
        cid = self.concours()
        with self.assertRaises(PreuveManquante):
            self.depot.enregistrer_participation(cid, "manuelle", statut="confirmee")
        pid = self.depot.enregistrer_participation(cid, "manuelle")
        with self.assertRaises(PreuveManquante):
            self.depot.modifier_participation(pid, statut="confirmee")
        self.depot.modifier_participation(pid, statut="confirmee", reference_confirmation="R-9")
        self.assertEqual(self.depot.participation(pid)["statut"], "confirmee")

    def test_participation_unique(self):
        from concours.depot import DoublonSoumission, LimiteParticipationAtteinte
        cid = self.concours()
        self.depot.enregistrer_participation(cid, "manuelle")
        with self.assertRaises(LimiteParticipationAtteinte):
            self.depot.enregistrer_participation(cid, "manuelle")
        cid2 = self.concours(url="https://exemple.be/2")
        self.depot.enregistrer_participation(cid2, "manuelle", statut="confirmee", confirmation_recue=True)
        with self.assertRaises(DoublonSoumission):
            self.depot.enregistrer_participation(cid2, "manuelle")

    def test_participation_annulee_libere_la_place(self):
        cid = self.concours()
        pid = self.depot.enregistrer_participation(cid, "manuelle")
        self.depot.modifier_participation(pid, statut="annulee")
        pid2 = self.depot.enregistrer_participation(cid, "manuelle")
        self.assertEqual(self.depot.participation(pid2)["numero"], 2)

    def test_limite_quotidienne_par_concours(self):
        from concours.depot import LimiteParticipationAtteinte
        cid = self.concours(nb_participations_autorisees=2, periode_participation="jour")
        hier = datetime.now() - timedelta(days=1)
        self.depot.enregistrer_participation(cid, "manuelle", quand=hier)
        self.depot.enregistrer_participation(cid, "manuelle", quand=hier)
        with self.assertRaises(LimiteParticipationAtteinte):
            self.depot.enregistrer_participation(cid, "manuelle", quand=hier)
        # nouvelle journée : de nouveau autorisé
        self.depot.enregistrer_participation(cid, "manuelle")
        self.depot.enregistrer_participation(cid, "manuelle")
        with self.assertRaises(LimiteParticipationAtteinte):
            self.depot.enregistrer_participation(cid, "manuelle")

    def test_limite_quotidienne_globale_automatique(self):
        from concours.depot import LimiteQuotidienneAtteinte
        self.depot.definir_parametre("max_participations_jour", "2")
        ids = []
        for i in range(3):
            cid = self.concours(url=f"https://exemple.be/auto/{i}")
            self.rendre_automatisable(cid)
            ids.append(cid)
        self.depot.enregistrer_participation(ids[0], "automatique", statut="en_attente")
        self.depot.enregistrer_participation(ids[1], "automatique", statut="en_attente")
        with self.assertRaises(LimiteQuotidienneAtteinte):
            self.depot.enregistrer_participation(ids[2], "automatique")
        # la limite automatique n'empêche pas une participation manuelle
        self.depot.enregistrer_participation(ids[2], "manuelle")

    def test_automatique_refusee_hors_categorie(self):
        from concours.depot import ConcoursIndisponible
        cid = self.concours()
        with self.assertRaises(ConcoursIndisponible):
            self.depot.enregistrer_participation(cid, "automatique")

    def test_a_verifier_bloque_nouvel_envoi_automatique(self):
        from concours.depot import DoublonSoumission
        cid = self.concours(nb_participations_autorisees=5, periode_participation="jour")
        self.rendre_automatisable(cid)
        self.depot.enregistrer_participation(cid, "automatique", statut="a_verifier")
        with self.assertRaises(DoublonSoumission):
            self.depot.enregistrer_participation(cid, "automatique")

    def test_unicite_en_base(self):
        cid = self.concours()
        self.depot.enregistrer_participation(cid, "manuelle")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.base.transaction() as c:
                c.execute("INSERT INTO participations(concours_id, horodatage, methode, statut, periode_cle, numero, modifie_le) "
                          "VALUES (?, '2026-01-01T00:00:00', 'manuelle', 'en_attente', 'total', 1, '2026-01-01T00:00:00')", (cid,))


class TestResultats(TestAvecBase):
    def test_gain_exige_une_preuve(self):
        from concours.depot import PreuveManquante
        cid = self.concours()
        pid = self.depot.enregistrer_participation(cid, "manuelle")
        with self.assertRaises(PreuveManquante):
            self.depot.declarer_resultat(pid, "gagne")
        with self.assertRaises(PreuveManquante):
            self.depot.declarer_resultat(pid, "gagne", preuve="  ")
        with self.assertRaises(ErreurOuStatut):
            self.depot.modifier_participation(pid, statut="gagnee")
        self.assertEqual(self.depot.participation(pid)["statut"], "en_attente")
        # garde-fou en base également
        with self.assertRaises(sqlite3.IntegrityError):
            with self.base.transaction() as c:
                c.execute("INSERT INTO resultats(participation_id, concours_id, resultat, date_resultat) VALUES (?,?, 'gagne', '2026-10-11')",
                          (pid, cid))

    def test_gain_cree_un_lot(self):
        cid = self.concours()
        pid = self.depot.enregistrer_participation(cid, "manuelle")
        lid = self.depot.declarer_resultat(pid, "gagne", preuve="E-mail de l'organisateur du 10/10, réf. G-42")
        self.assertEqual(self.depot.participation(pid)["statut"], "gagnee")
        lot = self.depot.lot(lid)
        self.assertEqual(lot["statut"], "a_recevoir")
        self.assertEqual(lot["valeur_commerciale"], 549)
        self.assertEqual(self.depot.tableau_de_bord()["lots_gagnes"], 1)

    def test_perte(self):
        cid = self.concours()
        pid = self.depot.enregistrer_participation(cid, "manuelle")
        self.assertIsNone(self.depot.declarer_resultat(pid, "perdu"))
        self.assertEqual(self.depot.participation(pid)["statut"], "perdue")
        self.assertEqual(self.depot.lots(), [])


class TestRevente(TestAvecBase):
    def test_calcul_net(self):
        from concours.depot import calcul_montant_net
        self.assertEqual(calcul_montant_net(400, 20, 7.5, 0), 372.5)
        self.assertEqual(calcul_montant_net(100, 0, 0, 12.3), 87.7)
        self.assertIsNone(calcul_montant_net(None))

    def test_valeur_theorique_jamais_comptee_comme_encaissee(self):
        lid = self.depot.ajouter_lot("PS5", valeur_commerciale=549, valeur_revente=420, frais=5)
        bilan = self.depot.bilan_lots()
        self.assertEqual(bilan["encaisse"], 0, "un lot non vendu ne vaut pas de l'argent")
        self.assertEqual(bilan["valeur_revente_en_attente"], 420)
        self.assertEqual(self.depot.tableau_de_bord()["encaisse"], 0)
        # annonce en ligne : toujours rien d'encaissé
        self.depot.enregistrer_revente(lid, prix_vente=430, frais_plateforme=10, plateforme="2ememain.be",
                                       url_annonce="https://www.2ememain.be/annonce/1")
        self.assertEqual(self.depot.lot(lid)["statut"], "en_vente")
        self.assertEqual(self.depot.bilan_lots()["encaisse"], 0)
        # vente conclue
        net = self.depot.enregistrer_revente(lid, prix_vente=430, frais_plateforme=10, autres_frais=8, vendu=True)
        self.assertEqual(net, 407.0)
        bilan = self.depot.bilan_lots()
        self.assertEqual(bilan["encaisse"], 407.0)
        self.assertEqual(bilan["valeur_revente_en_attente"], 0)
        self.assertEqual(bilan["valeur_commerciale_totale"], 549)

    def test_statut_vendu_exige_une_vente(self):
        from concours.depot import ErreurMetier
        lid = self.depot.ajouter_lot("Casque")
        with self.assertRaises(ErreurMetier):
            self.depot.modifier_lot(lid, statut="vendu")
        with self.assertRaises(ErreurMetier):
            self.depot.enregistrer_revente(lid, vendu=True)
        with self.assertRaises(ErreurMetier):
            self.depot.enregistrer_revente(lid, prix_vente=-3)

    def test_frais_du_lot_recalculent_le_net(self):
        lid = self.depot.ajouter_lot("Montre", frais=0)
        self.depot.enregistrer_revente(lid, prix_vente=200, frais_plateforme=10, vendu=True)
        self.depot.modifier_lot(lid, frais=15)
        self.assertEqual(self.depot.revente(lid)["montant_net"], 175.0)


if __name__ == "__main__":
    unittest.main()
