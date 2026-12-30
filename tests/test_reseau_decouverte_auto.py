"""Erreurs réseau, robots.txt, découverte reprenable, actualisation, arrêt d'urgence et
participation automatisée — exclusivement contre un serveur HTTP local (aucun site réel)."""
import threading
import time
import unittest

from aide import ServeurLocal, TestAvecBase

PAGE_CONCOURS = """<html><head><title>Gagnez une PS5</title></head><body><article>
<h1>Gagnez une PS5</h1><p>Jeu gratuit sans obligation d'achat, ouvert aux résidents belges.
Date limite : 31/12/2099. Une PS5 d'une valeur de 549 € à gagner.</p>
<a href="/reglement">Règlement du jeu</a></article></body></html>"""

FORMULAIRE = """<html><body><h1>Participer</h1>
<form action="/envoyer" method="post">
  <input type="hidden" name="jeton" value="abc">
  <label for="p">Prénom</label><input id="p" name="prenom" required>
  <label for="n">Nom</label><input id="n" name="nom" required>
  <label for="e">E-mail</label><input id="e" type="email" name="email" required>
  <label><input type="checkbox" name="accepte_reglement" value="1" required> J'accepte le règlement</label>
  <label><input type="checkbox" name="newsletter" value="1"> Je veux recevoir les offres des partenaires</label>
  <input type="text" name="site_web">
  <button type="submit">Valider</button>
</form></body></html>"""

PROFIL = {"prenom": "Jeanne", "nom": "Testeur", "email": "jeanne@example.org", "pays": "Belgique"}


class AvecServeur(TestAvecBase):
    def setUp(self):
        super().setUp()
        self.srv = ServeurLocal()
        self.srv.page("/robots.txt", "User-agent: *\nDisallow: /prive/\n", typ="text/plain")
        from concours.reseau import ClientHTTP
        self.client = ClientHTTP(self.depot, delai_min_s=0, max_par_heure=1000)
        self.client.pause_essai = 0

    def tearDown(self):
        self.srv.arreter()
        super().tearDown()

    def url(self, chemin):
        return self.srv.base_url + chemin


class TestErreursReseau(AvecServeur):
    def test_page_ok(self):
        self.srv.page("/ok", "<p>Bonjour</p>")
        r = self.client.get(self.url("/ok"))
        self.assertEqual(r.statut, 200)
        self.assertIn("Bonjour", r.texte)

    def test_404(self):
        from concours.reseau import PageIntrouvable
        with self.assertRaises(PageIntrouvable):
            self.client.get(self.url("/absente"))

    def test_403_sans_contournement(self):
        from concours.reseau import AccesRefuse
        self.srv.page("/interdit", "non", code=403)
        with self.assertRaises(AccesRefuse):
            self.client.get(self.url("/interdit"))
        self.assertEqual(len(self.srv.requetes_vers("/interdit")), 1, "aucune nouvelle tentative après un refus")

    def test_500_avec_nouveaux_essais_limites(self):
        from concours.reseau import ErreurServeur
        self.srv.page("/panne", "panne", code=503)
        with self.assertRaises(ErreurServeur):
            self.client.get(self.url("/panne"))
        self.assertEqual(len(self.srv.requetes_vers("/panne")), 3, "1 essai + 2 nouveaux essais, pas de boucle")

    def test_429_met_le_site_en_pause(self):
        from concours.reseau import TropDeRequetes
        self.srv.page("/limite", "trop", code=429, entetes={"Retry-After": "120"})
        with self.assertRaises(TropDeRequetes):
            self.client.get(self.url("/limite"))
        self.srv.page("/autre", "ok")
        with self.assertRaises(TropDeRequetes):
            self.client.get(self.url("/autre"))
        self.assertEqual(len(self.srv.requetes_vers("/autre")), 0, "aucune requête pendant la pause demandée")

    def test_connexion_impossible(self):
        import socket
        from concours.reseau import ClientHTTP, ErreurConnexion
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()  # port libre : connexion refusée
        client = ClientHTTP(self.depot, delai_min_s=0, respecter_robots=False)
        client.pause_essai = 0
        with self.assertRaises(ErreurConnexion):
            client.get(f"http://127.0.0.1:{port}/x")

    def test_delai_depasse(self):
        from concours.reseau import ClientHTTP, ErreurConnexion

        def lent(h, corps):
            time.sleep(1.5)
            return 200, "text/html", "tard", {}
        self.srv.routes[("GET", "/lent")] = lent
        client = ClientHTTP(self.depot, delai_min_s=0, delai_expiration=0.5, essais=0)
        with self.assertRaises(ErreurConnexion):
            client.get(self.url("/lent"))

    def test_robots_respecte(self):
        from concours.reseau import RobotsInterdit
        self.srv.page("/prive/jeu", "secret")
        with self.assertRaises(RobotsInterdit):
            self.client.get(self.url("/prive/jeu"))
        self.assertEqual(self.srv.requetes_vers("/prive/jeu"), [])

    def test_type_de_contenu_verifie(self):
        from concours.reseau import ReponseInvalide
        self.srv.page("/image", b"\x89PNG", typ="image/png")
        with self.assertRaises(ReponseInvalide):
            self.client.get(self.url("/image"))

    def test_limites_de_debit(self):
        from concours.reseau import ClientHTTP, QuotaLocalAtteint
        self.srv.page("/p", "ok")
        client = ClientHTTP(self.depot, delai_min_s=0.3, max_par_heure=3)
        debut = time.monotonic()
        client.get(self.url("/p"))  # robots.txt + /p = 2 requêtes
        client.get(self.url("/p"))
        self.assertGreaterEqual(time.monotonic() - debut, 0.55, "délai minimum entre requêtes respecté")
        with self.assertRaises(QuotaLocalAtteint):
            client.get(self.url("/p"))

    def test_url_invalide(self):
        from concours.outils import UrlInvalide
        with self.assertRaises(UrlInvalide):
            self.client.get("ftp://exemple.be/x")
        with self.assertRaises(UrlInvalide):
            self.client.get("n'importe quoi")


class TestDecouverte(AvecServeur):
    def flux(self, *chemins):
        items = "".join(f"<item><title>Concours {c}</title><link>{self.url(c)}</link></item>" for c in chemins)
        return f'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>{items}</channel></rss>'

    def test_decouverte_complete(self):
        from concours.decouverte import Decouverte
        self.srv.page("/flux", self.flux("/jeu1", "/jeu2", "/jeu1"), typ="application/rss+xml")
        self.srv.page("/jeu1", PAGE_CONCOURS)
        self.srv.page("/jeu2", "<html><title>Jeu 2</title><body>Gagnez un vélo. Robots et scripts interdits.</body></html>")
        self.srv.page("/reglement", "<p>Jeu gratuit. Une seule participation par personne. Résidents de Belgique.</p>")
        sid = self.depot.ajouter_source("Locale", "rss", self.url("/flux"))
        rapport = Decouverte(self.depot, self.client).executer([sid])
        self.assertEqual(rapport.nouveaux, 2, rapport.erreurs)
        c = self.depot.trouver_par_url(self.url("/jeu1"))
        self.assertEqual(c["date_limite"], "2099-12-31")
        self.assertEqual(c["valeur_estimee"], 549)
        self.assertEqual(c["gratuit"], "oui")
        self.assertEqual(c["eligible_belgique"], "oui")
        self.assertEqual(self.depot.conditions(c["id"])["url_reglement"], self.url("/reglement"))
        c2 = self.depot.trouver_par_url(self.url("/jeu2"))
        self.assertEqual(self.depot.conditions(c2["id"])["automatisation"], "interdite")
        self.assertEqual(self.depot.concours(c2["id"])["categorie"], "manuel")
        # relance : aucun doublon
        rapport2 = Decouverte(self.depot, self.client).executer([sid])
        self.assertEqual(rapport2.nouveaux, 0)
        self.assertEqual(self.base.valeur("SELECT COUNT(*) FROM concours"), 2)

    def test_source_indisponible_n_arrete_pas_les_autres(self):
        from concours.decouverte import Decouverte
        self.srv.page("/flux_ok", self.flux("/jeu1"), typ="application/rss+xml")
        self.srv.page("/jeu1", PAGE_CONCOURS)
        s_ko = self.depot.ajouter_source("Cassée", "rss", self.url("/flux_absent"))
        s_ok = self.depot.ajouter_source("OK", "rss", self.url("/flux_ok"))
        rapport = Decouverte(self.depot, self.client).executer([s_ko, s_ok])
        self.assertEqual(rapport.nouveaux, 1)
        self.assertEqual(rapport.sources_ko, ["Cassée"])
        self.assertEqual(self.depot.source(s_ko)["dernier_statut"], "erreur")
        self.assertEqual(self.depot.source(s_ko)["nb_echecs_consecutifs"], 1)

    def test_reprise_apres_interruption(self):
        from concours.decouverte import Decouverte
        chemins = [f"/jeu{i}" for i in range(5)]
        self.srv.page("/flux", self.flux(*chemins), typ="application/rss+xml")
        for c in chemins:
            self.srv.page(c, PAGE_CONCOURS.replace("PS5", f"PS5 {c}"))
        sid = self.depot.ajouter_source("Locale", "rss", self.url("/flux"))
        dec = Decouverte(self.depot, self.client)
        compte = {"n": 0}

        def progression(msg, f):
            if msg.startswith("Analyse"):
                compte["n"] += 1
                if compte["n"] == 3:
                    self.depot.arret.activer()  # interruption au milieu
        rapport = dec.executer([sid], progression)
        self.assertTrue(rapport.interrompu)
        traites = self.base.valeur("SELECT COUNT(*) FROM concours")
        self.assertLess(traites, 5)
        self.assertGreater(dec.elements_en_attente(), 0)
        # redémarrage puis reprise
        self.depot.arret.desactiver()
        d = self.rouvrir()
        from concours.reseau import ClientHTTP
        client = ClientHTTP(d, delai_min_s=0)
        Decouverte(d, client).traiter_file()
        self.assertEqual(d.base.valeur("SELECT COUNT(*) FROM concours"), 5)
        self.assertEqual(Decouverte(d, client).elements_en_attente(), 0)

    def test_page_protegee_par_robots_va_en_manuel(self):
        from concours.decouverte import Decouverte
        cid, cree, msg = Decouverte(self.depot, self.client).ajouter_url(self.url("/prive/concours"))
        self.assertTrue(cree)
        self.assertEqual(self.srv.requetes_vers("/prive/concours"), [])
        self.assertTrue(self.depot.conditions(cid)["robots_interdit"])
        self.assertEqual(self.depot.concours(cid)["categorie"], "manuel")
        self.assertIn("robots", self.depot.taches()[0]["motif"])

    def test_ajout_url_inaccessible_conserve(self):
        from concours.decouverte import Decouverte
        cid, cree, msg = Decouverte(self.depot, self.client).ajouter_url(self.url("/introuvable"), titre="Mon concours")
        self.assertTrue(cree)
        self.assertIn("pas pu être analysée", msg)
        self.assertEqual(len(self.depot.taches()), 1)

    def test_actualisation_distingue_les_cas(self):
        from concours.decouverte import Decouverte
        self.srv.page("/jeu", PAGE_CONCOURS)
        self.srv.page("/reglement", "<p>Jeu gratuit, Belgique.</p>")
        dec = Decouverte(self.depot, self.client)
        cid, _, _ = dec.ajouter_url(self.url("/jeu"))
        # 1. règlement modifié et nouvelle date limite
        self.srv.page("/jeu", PAGE_CONCOURS.replace("31/12/2099", "15/12/2099"))
        self.srv.page("/reglement", "<p>Jeu gratuit, Belgique. Nouvelle clause : une participation par jour.</p>")
        msg = dec.actualiser(cid)
        self.assertIn("date limite", msg)
        self.assertEqual(self.depot.concours(cid)["date_limite"], "2099-12-15")
        # 2. page disparue : inaccessible (≠ terminé)
        self.srv.routes.pop(("GET", "/jeu"))
        msg = dec.actualiser(cid)
        self.assertIn("inaccessible", msg)
        self.assertEqual(self.depot.concours(cid)["statut"], "inaccessible")
        # 3. page de retour annonçant la fin : terminé
        self.srv.page("/jeu", "<html><body><h1>PS5</h1><p>Ce concours est terminé. Merci !</p></body></html>")
        dec.actualiser(cid)
        self.assertEqual(self.depot.concours(cid)["statut"], "termine")

    def test_reseau_coupe_ne_modifie_rien(self):
        from concours.decouverte import Decouverte
        from concours.reseau import ClientHTTP
        cid = self.concours(url="http://127.0.0.1:9/jeu")  # port fermé
        client = ClientHTTP(self.depot, delai_min_s=0)
        client.pause_essai = 0
        msg = Decouverte(self.depot, client).actualiser(cid)
        self.assertIn("Réseau indisponible", msg)
        self.assertEqual(self.depot.concours(cid)["statut"], "actif")

    def test_reglement_modifie_annule_la_verification(self):
        from concours.decouverte import Decouverte
        self.srv.page("/jeu", PAGE_CONCOURS)
        self.srv.page("/reglement", "<p>Version 1 du règlement. Jeu gratuit en Belgique.</p>")
        dec = Decouverte(self.depot, self.client)
        cid, _, _ = dec.ajouter_url(self.url("/jeu"))
        self.rendre_automatisable(cid)
        self.assertEqual(self.depot.concours(cid)["categorie"], "automatisable")
        self.srv.page("/reglement", "<p>Version 2 du règlement. Jeu gratuit en Belgique. Robots interdits.</p>")
        dec.actualiser(cid)
        self.assertFalse(self.depot.conditions(cid)["verifie_par_utilisateur"])
        self.assertEqual(self.depot.concours(cid)["categorie"], "manuel")
        self.assertIn("a changé", self.depot.taches()[0]["motif"])


class TestArretUrgence(AvecServeur):
    def test_bloque_les_requetes(self):
        from concours.reseau import ArretDemande
        self.srv.page("/ok", "ok")
        self.depot.activer_arret_urgence(True)
        with self.assertRaises(ArretDemande):
            self.client.get(self.url("/ok"))
        self.assertEqual(self.srv.requetes_vers("/ok"), [])

    def test_persiste_au_redemarrage(self):
        self.depot.activer_arret_urgence(True)
        d = self.rouvrir()
        self.assertTrue(d.arret.actif)
        d.activer_arret_urgence(False)
        self.assertFalse(self.rouvrir().arret.actif)

    def test_interrompt_une_attente(self):
        from concours.reseau import ArretDemande, ClientHTTP
        self.srv.page("/ok", "ok")
        client = ClientHTTP(self.depot, delai_min_s=30)
        client.get(self.url("/ok"))
        threading.Timer(0.3, self.depot.arret.activer).start()
        debut = time.monotonic()
        with self.assertRaises(ArretDemande):
            client.get(self.url("/ok"))  # devrait attendre 30 s sans l'arrêt
        self.assertLess(time.monotonic() - debut, 5)

    def test_bloque_la_participation(self):
        from concours.participation_auto import MoteurParticipation
        cid = self.concours()
        self.rendre_automatisable(cid)
        self.depot.activer_arret_urgence(True)
        r = MoteurParticipation(self.depot, self.client, profil=PROFIL).participer(cid)
        self.assertEqual(r.statut, "refuse")
        self.assertEqual(self.depot.participations(), [])


class TestParticipationAutomatique(AvecServeur):
    def preparer(self, page=FORMULAIRE, reponse="<h1>Merci pour votre participation !</h1>", consentement=True):
        self.srv.page("/jeu", page)
        self.srv.page("/envoyer", reponse, methode="POST")
        cid = self.concours(url=self.url("/jeu"))
        self.rendre_automatisable(cid, consentement)
        from concours.participation_auto import MoteurParticipation
        return cid, MoteurParticipation(self.depot, self.client, profil=PROFIL)

    def test_participation_confirmee_avec_preuve(self):
        cid, moteur = self.preparer()
        r = moteur.participer(cid)
        self.assertEqual(r.statut, "confirmee", r.message)
        envoi = self.srv.requetes_vers("/envoyer", "POST")
        self.assertEqual(len(envoi), 1)
        corps = envoi[0][2]
        self.assertIn("prenom=Jeanne", corps)
        self.assertIn("email=jeanne%40example.org", corps)
        self.assertIn("accepte_reglement=1", corps)
        self.assertIn("jeton=abc", corps)
        self.assertNotIn("newsletter", corps, "jamais de case commerciale cochée")
        self.assertNotIn("site_web", corps.split("&")[0])
        p = self.depot.participation(r.participation_id)
        self.assertEqual(p["statut"], "confirmee")
        self.assertIn("Merci pour votre participation", p["preuve"])

    def test_pas_de_double_soumission(self):
        cid, moteur = self.preparer()
        self.assertEqual(moteur.participer(cid).statut, "confirmee")
        r2 = moteur.participer(cid)
        self.assertEqual(r2.statut, "refuse")
        self.assertEqual(len(self.srv.requetes_vers("/envoyer", "POST")), 1)

    def test_sans_message_de_confirmation_a_verifier(self):
        cid, moteur = self.preparer(reponse="<h1>Page suivante</h1>")
        r = moteur.participer(cid)
        self.assertEqual(r.statut, "a_verifier")
        self.assertEqual(self.depot.participation(r.participation_id)["statut"], "a_verifier")
        self.assertEqual(self.depot.concours(cid)["categorie"], "manuel", "à vérifier par l'utilisateur")

    def test_erreur_serveur_apres_envoi_jamais_renvoyee(self):
        cid, moteur = self.preparer()
        self.srv.page("/envoyer", "panne", code=500, methode="POST")
        r = moteur.participer(cid)
        self.assertEqual(r.statut, "a_verifier")
        self.assertEqual(len(self.srv.requetes_vers("/envoyer", "POST")), 1, "aucun nouvel essai d'un POST")

    def test_simulation_n_envoie_rien(self):
        cid, moteur = self.preparer()
        r = moteur.participer(cid, simulation=True)
        self.assertEqual(r.statut, "simulation")
        self.assertEqual(self.srv.requetes_vers("/envoyer"), [])
        self.assertEqual(self.depot.participations(), [])
        self.assertNotIn("jeanne@example.org", r.message, "valeurs personnelles masquées dans l'aperçu")

    def test_captcha_renvoie_en_manuel(self):
        page = FORMULAIRE.replace("</form>", '<div class="g-recaptcha" data-sitekey="x"></div></form>')
        cid, moteur = self.preparer(page=page)
        r = moteur.participer(cid)
        self.assertEqual(r.statut, "deplace_manuel")
        self.assertEqual(self.srv.requetes_vers("/envoyer"), [])
        self.assertEqual(self.depot.concours(cid)["categorie"], "manuel")
        self.assertIn("Captcha", self.depot.taches()[0]["motif"])

    def test_consentement_non_donne(self):
        cid, moteur = self.preparer(consentement=False)
        r = moteur.participer(cid)
        self.assertIn(r.statut, ("deplace_manuel", "refuse"))
        self.assertEqual(self.srv.requetes_vers("/envoyer"), [])

    def test_champ_obligatoire_inconnu(self):
        page = FORMULAIRE.replace('<input type="text" name="site_web">',
                                  '<label for="q">Combien de billes dans le bocal ?</label><input id="q" name="reponse_q" required>')
        cid, moteur = self.preparer(page=page)
        r = moteur.participer(cid)
        self.assertEqual(r.statut, "deplace_manuel")
        self.assertEqual(self.srv.requetes_vers("/envoyer"), [])

    def test_concours_non_verifie_jamais_automatise(self):
        self.srv.page("/jeu", FORMULAIRE)
        cid = self.concours(url=self.url("/jeu"))
        self.depot.enregistrer_conditions(cid, {"automatisation": "autorisee", "methode_autorisee": "formulaire_http"})
        from concours.participation_auto import MoteurParticipation
        r = MoteurParticipation(self.depot, self.client, profil=PROFIL).participer(cid)
        self.assertNotIn(r.statut, ("confirmee", "a_verifier"))
        self.assertEqual(self.srv.requetes_vers("/jeu"), [])

    def test_robots_interdit_vers_manuel(self):
        self.srv.page("/prive/jeu", FORMULAIRE)
        cid = self.concours(url=self.url("/prive/jeu"))
        self.rendre_automatisable(cid)
        from concours.participation_auto import MoteurParticipation
        r = MoteurParticipation(self.depot, self.client, profil=PROFIL).participer(cid)
        self.assertEqual(r.statut, "deplace_manuel")
        self.assertEqual(self.depot.concours(cid)["categorie"], "manuel")

    def test_lot_respecte_la_limite_quotidienne(self):
        self.depot.definir_parametre("max_participations_jour", "1")
        self.depot.definir_parametre("delai_entre_participations_s", "0")
        self.srv.page("/jeu", FORMULAIRE)
        self.srv.page("/jeu2", FORMULAIRE)
        self.srv.page("/envoyer", "<p>Merci pour votre participation</p>", methode="POST")
        ids = []
        for c in ("/jeu", "/jeu2"):
            cid = self.concours(url=self.url(c))
            self.rendre_automatisable(cid)
            ids.append(cid)
        from concours.participation_auto import MoteurParticipation
        res = MoteurParticipation(self.depot, self.client, profil=PROFIL).participer_lot(ids)
        self.assertEqual([r.statut for _, r in res], ["confirmee", "refuse"])
        self.assertEqual(len(self.srv.requetes_vers("/envoyer", "POST")), 1)


if __name__ == "__main__":
    unittest.main()
