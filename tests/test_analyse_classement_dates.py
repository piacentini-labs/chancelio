"""Analyse des règlements, passage en manuel, classement, dates limites, flux RSS."""
import unittest
from datetime import date

from aide import TestAvecBase

REF = date(2026, 10, 11)


class TestDates(unittest.TestCase):
    def test_formats(self):
        from concours.outils import parse_date_fr
        self.assertEqual(parse_date_fr("31/10/2026"), date(2026, 10, 31))
        self.assertEqual(parse_date_fr("31.10.2026"), date(2026, 10, 31))
        self.assertEqual(parse_date_fr("2026-10-31"), date(2026, 10, 31))
        self.assertEqual(parse_date_fr("1er décembre 2026"), date(2026, 12, 1))
        self.assertEqual(parse_date_fr("15 févr. 2027"), date(2027, 2, 15))
        self.assertIsNone(parse_date_fr("31/02/2026"))

    def test_annee_implicite(self):
        from concours.outils import extraire_date_limite
        self.assertEqual(extraire_date_limite("Participez jusqu'au 31 octobre !", REF), date(2026, 10, 31))
        # lu en décembre : « jusqu'au 5 janvier » = l'année suivante
        self.assertEqual(extraire_date_limite("jusqu'au 5 janvier", date(2026, 12, 20)), date(2027, 1, 5))

    def test_date_limite_par_mot_cle(self):
        from concours.outils import extraire_date_limite
        texte = "Publié le 4 octobre 2026. Le jeu se déroule du 1er octobre au 20 novembre 2026 inclus."
        self.assertEqual(extraire_date_limite(texte, REF), date(2026, 11, 20))
        self.assertEqual(extraire_date_limite("Date limite : 15/11/2026 à 23h59", REF), date(2026, 11, 15))
        # une date sans mot-clé n'est jamais prise pour une date limite
        self.assertIsNone(extraire_date_limite("Publié le 4 octobre 2026", REF))

    def test_jours_restants_et_expiration(self):
        from concours.outils import est_expire, jours_restants
        self.assertEqual(jours_restants("2026-10-14", REF), 3)
        self.assertEqual(jours_restants("2026-10-11", REF), 0)
        self.assertFalse(est_expire("2026-10-11", REF), "la date limite est inclusive")
        self.assertTrue(est_expire("2026-10-10", REF))
        self.assertIsNone(jours_restants(None, REF))
        self.assertFalse(est_expire(None, REF))

    def test_montants(self):
        from concours.outils import extraire_montants, parse_montant
        self.assertEqual(extraire_montants("d'une valeur de 1 299,99 €"), [1299.99])
        self.assertEqual(extraire_montants("un bon de 50€ et 2.500 euros"), [50.0, 2500.0])
        self.assertEqual(parse_montant("12,50"), 12.5)
        with self.assertRaises(ValueError):
            parse_montant("douze")


class TestExpirationEnBase(TestAvecBase):
    def test_concours_expire_et_tache_expiree(self):
        cid = self.concours(date_limite="2099-10-20")
        self.assertEqual(len(self.depot.taches()), 1)
        n = self.depot.expirer_concours(ref=date(2099, 10, 21))
        self.assertEqual(n, 1)
        self.assertEqual(self.depot.concours(cid)["statut"], "expire")
        self.assertEqual(self.depot.taches(), [])
        self.assertEqual(self.depot.taches("expiree")[0]["concours_id"], cid)

    def test_prolongation_reactive(self):
        cid = self.concours(date_limite="2020-01-01")
        self.assertEqual(self.depot.concours(cid)["statut"], "expire")
        self.depot.modifier_concours(cid, {"date_limite": "2099-01-01"})
        self.assertEqual(self.depot.concours(cid)["statut"], "actif")


class TestAnalyse(unittest.TestCase):
    def test_gratuit_belgique(self):
        from concours.analyse import analyser_texte
        a = analyser_texte("Jeu gratuit sans obligation d'achat, ouvert aux personnes majeures résidant en Belgique. "
                           "Une seule participation par personne. Gagnez une PS5 d'une valeur de 549 €.", "Gagnez une PS5", ref=REF)
        self.assertEqual(a.gratuit, "oui")
        self.assertEqual(a.eligible_belgique, "oui")
        self.assertEqual(a.age_minimum, 18)
        self.assertEqual(a.nb_participations, 1)
        self.assertEqual(a.valeur, 549.0)
        self.assertEqual(a.lot_type, "jeux video")

    def test_payant_et_hors_belgique(self):
        from concours.analyse import analyser_texte
        a = analyser_texte("Pour participer, conservez votre ticket de caisse. Jeu réservé aux résidents de France métropolitaine.")
        self.assertEqual(a.gratuit, "non")
        self.assertEqual(a.eligible_belgique, "non")
        b = analyser_texte("Jeu ouvert à tous sauf la Belgique.")
        self.assertEqual(b.eligible_belgique, "non")

    def test_automatisation(self):
        from concours.analyse import analyser_texte
        self.assertEqual(analyser_texte("Toute participation effectuée par un robot ou un script sera considérée comme nulle.").automatisation, "interdite")
        self.assertEqual(analyser_texte("Les participations automatisées sont autorisées dans la limite d'une par jour.").automatisation, "autorisee")
        self.assertEqual(analyser_texte("Les participations automatisées ne sont pas autorisées.").automatisation, "interdite")
        self.assertEqual(analyser_texte("Gagnez un vélo. Remplissez le formulaire.").automatisation, "inconnue")
        # « descriptions » ne doit pas être pris pour « script »
        self.assertEqual(analyser_texte("Les descriptions des lots ne sont pas contractuelles.").automatisation, "inconnue")
        # le traitement automatisé des données (RGPD) n'est pas une participation automatisée
        self.assertEqual(analyser_texte("Aucune décision fondée sur un traitement automatisé n'est prise.").automatisation, "inconnue")

    def test_obstacles_humains(self):
        from concours.analyse import analyser_texte
        a = analyser_texte("Répondez à la question : quelle est la capitale ? Question subsidiaire : combien de participants ? "
                           "Likez notre page et commentez la publication.", captcha_html=True)
        self.assertTrue(a.captcha)
        self.assertTrue(a.question_culture)
        self.assertTrue(a.question_subsidiaire)
        self.assertTrue(a.reseau_social)
        self.assertTrue(analyser_texte("Racontez en 50 mots votre plus beau souvenir.").question_creative)

    def test_concours_termine(self):
        from concours.analyse import analyser_texte
        self.assertTrue(analyser_texte("Ce concours est terminé, merci à tous.").termine)
        self.assertFalse(analyser_texte("Participez vite !").termine)


class TestCategorisation(unittest.TestCase):
    def base_c(self, **kw):
        c = {"gratuit": "oui", "eligible_belgique": "oui", "statut": "actif", "mode_participation": "formulaire"}
        c.update(kw)
        return c

    def test_reglement_incertain_vers_manuel_ou_a_verifier(self):
        from concours.analyse import determiner_categorie
        cat, _, codes = determiner_categorie(self.base_c(), {"automatisation": "inconnue"})
        self.assertEqual(cat, "a_verifier")
        self.assertIn("reglement_non_verifie", codes)
        cat, _, codes = determiner_categorie(self.base_c(), {"automatisation": "ambigue", "verifie_par_utilisateur": 1})
        self.assertEqual(cat, "manuel")
        self.assertIn("automatisation_ambigue", codes)
        # autorisée mais non vérifiée par l'utilisateur : jamais automatisable
        cat, _, _ = determiner_categorie(self.base_c(), {"automatisation": "autorisee", "methode_autorisee": "formulaire_http"})
        self.assertNotEqual(cat, "automatisable")

    def test_automatisable_seulement_si_tout_est_verifie(self):
        from concours.analyse import determiner_categorie
        cond = {"automatisation": "autorisee", "methode_autorisee": "formulaire_http", "verifie_par_utilisateur": 1}
        self.assertEqual(determiner_categorie(self.base_c(), cond)[0], "automatisable")
        for cle in ("captcha", "question_creative", "question_culture", "question_subsidiaire", "reseau_social",
                    "robots_interdit", "compte_requis"):
            self.assertEqual(determiner_categorie(self.base_c(), dict(cond, **{cle: 1}))[0], "manuel", cle)
        self.assertEqual(determiner_categorie(self.base_c(), dict(cond, consentement_requis=1))[0], "manuel")
        self.assertEqual(determiner_categorie(self.base_c(), dict(cond, consentement_requis=1, consentement_donne=1))[0], "automatisable")
        self.assertEqual(determiner_categorie(self.base_c(gratuit="inconnu"), cond)[0], "a_verifier")
        self.assertEqual(determiner_categorie(self.base_c(), dict(cond, methode_autorisee=None))[0], "manuel")

    def test_payant_non_eligible(self):
        from concours.analyse import determiner_categorie
        cat, statut, _ = determiner_categorie(self.base_c(gratuit="non"), {})
        self.assertEqual(statut, "non_eligible")
        _, statut, _ = determiner_categorie(self.base_c(eligible_belgique="non"), {})
        self.assertEqual(statut, "non_eligible")


class TestPassageManuelEnBase(TestAvecBase):
    def test_tache_creee_puis_retiree(self):
        cid = self.concours()
        taches = self.depot.taches()
        self.assertEqual(len(taches), 1)
        self.assertIn("Règlement", taches[0]["motif"])
        self.assertTrue(any("J'ai participé" in e for e in taches[0]["etapes"]))
        self.rendre_automatisable(cid)
        self.assertEqual(self.depot.concours(cid)["categorie"], "automatisable")
        self.assertEqual(self.depot.taches(), [], "la tâche est fermée quand le concours devient automatisable")
        # le règlement devient ambigu : retour immédiat en manuel
        self.depot.enregistrer_conditions(cid, {"automatisation": "ambigue"})
        self.assertEqual(self.depot.concours(cid)["categorie"], "manuel")
        self.assertEqual(len(self.depot.taches()), 1)

    def test_tache_traitee_non_recreee(self):
        cid = self.concours()
        t = self.depot.taches()[0]
        self.depot.marquer_tache_traitee(t["id"], "fait")
        self.depot.recalculer(cid)
        self.assertEqual(self.depot.taches(), [], "une tâche marquée traitée reste traitée")
        # sauf nouveau motif bloquant (captcha détecté ensuite)
        self.depot.enregistrer_conditions(cid, {"captcha": 1})
        self.assertEqual(len(self.depot.taches()), 1)

    def test_une_seule_tache_ouverte(self):
        cid = self.concours()
        for _ in range(3):
            self.depot.recalculer(cid)
        self.assertEqual(self.base.valeur("SELECT COUNT(*) FROM taches_manuelles WHERE statut='a_faire'"), 1)


class TestClassement(unittest.TestCase):
    def test_priorites(self):
        from concours.classement import calculer_score
        bon = {"lot_type": "high-tech", "valeur_estimee": 900, "valeur_verifiable": 1, "gratuit": "oui",
               "eligible_belgique": "oui", "date_limite": "2026-10-13", "duree_estimee_min": 2, "statut": "actif"}
        moyen = dict(bon, gratuit="inconnu", eligible_belgique="inconnu", valeur_verifiable=0, date_limite=None)
        faible = dict(bon, lot_type="alimentation", valeur_estimee=20, duree_estimee_min=20)
        s_bon = calculer_score(bon, {"verifie_par_utilisateur": 1}, 80, REF)[0]
        s_moyen = calculer_score(moyen, {}, 50, REF)[0]
        s_faible = calculer_score(faible, {}, 50, REF)[0]
        self.assertGreater(s_bon, s_moyen)
        self.assertGreater(s_bon, s_faible)
        self.assertLessEqual(s_bon, 100)
        payant = calculer_score(dict(bon, gratuit="non"), {}, 50, REF)[0]
        self.assertLess(payant, s_bon)

    def test_expire_score_nul(self):
        from concours.classement import calculer_score
        s, detail = calculer_score({"statut": "expire", "gratuit": "oui", "eligible_belgique": "oui"}, {}, 50, REF)
        self.assertEqual(s, 0)

    def test_probabilite_jamais_inventee(self):
        from concours.classement import probabilite_texte
        self.assertEqual(probabilite_texte({"valeur_estimee": 5000}), "Probabilité inconnue")
        self.assertEqual(probabilite_texte({"nb_lots": 3}), "Probabilité inconnue")
        self.assertIn("%", probabilite_texte({"nb_lots": 2, "nb_participants_connu": 1000}))


class TestFiltresEnBase(TestAvecBase):
    def test_filtres(self):
        self.concours(url="https://a.be/1", titre="PS5", lot_type="jeux video", valeur_estimee=549, organisateur="Sony")
        self.concours(url="https://a.be/2", titre="Chocolats", lot_type="alimentation", valeur_estimee=20, organisateur="Côte d'Or")
        self.concours(url="https://a.be/3", titre="Payant", gratuit="non", valeur_estimee=10)
        tous = self.depot.lister_concours()
        self.assertEqual(tous[0]["titre"], "PS5", "tri par score décroissant")
        self.assertEqual(len(self.depot.lister_concours({"lot_type": "alimentation"})), 1)
        self.assertEqual(len(self.depot.lister_concours({"valeur_min": 100})), 1)
        self.assertEqual(len(self.depot.lister_concours({"organisateur": "sony"})), 1)
        self.assertEqual(len(self.depot.lister_concours({"masquer_non_eligibles": True})), 2)
        self.assertEqual(len(self.depot.lister_concours({"texte": "choco"})), 1)


class TestFlux(unittest.TestCase):
    RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>T</title>
      <item><title>Gagnez un iPhone</title><link>https://ex.be/iphone</link>
      <description><![CDATA[<p>Jusqu'au 30/11/2026</p>]]></description><pubDate>Sun, 11 Oct 2026 06:43:00 +0000</pubDate></item>
      <item><title>Gagnez un vélo</title><link>https://ex.be/velo</link></item></channel></rss>""".encode("utf-8")

    def test_rss(self):
        from concours.extraction import analyser_flux
        e = analyser_flux(self.RSS)
        self.assertEqual([x.lien for x in e], ["https://ex.be/iphone", "https://ex.be/velo"])
        self.assertIn("30/11/2026", e[0].resume)
        self.assertEqual(e[0].date_publication, "2026-10-11T06:43:00")

    def test_atom(self):
        from concours.extraction import analyser_flux
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Jeu</title>
                   <link rel="alternate" href="https://ex.be/jeu"/><updated>2026-10-01T10:00:00Z</updated></entry></feed>"""
        self.assertEqual(analyser_flux(atom)[0].lien, "https://ex.be/jeu")

    def test_flux_tolerant_et_invalide(self):
        from concours.extraction import FluxInvalide, analyser_flux
        casse = self.RSS.replace(b"<item>", b"<item><media:thumbnail url='x'/>", 1)
        self.assertEqual(len(analyser_flux(casse)), 2)
        with self.assertRaises(FluxInvalide):
            analyser_flux(b"<html><body>pas un flux</body></html")
        with self.assertRaises(FluxInvalide):
            analyser_flux(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss></rss>')

    def test_page_html(self):
        from concours.extraction import analyser_html, lien_participation, lien_reglement
        html = """<html><head><title>Gagnez un vélo - MonSite</title><meta property="og:site_name" content="MonSite"></head>
        <body><article><h1>Gagnez un vélo</h1><p>Fin du concours le 30/11/2026.</p>
        <a href="https://organisateur.be/jeu-velo">Je participe</a>
        <a href="https://www.facebook.com/sharer/sharer.php?u=x">Partager</a>
        <a href="/reglement">Règlement du jeu</a></article>
        <form action="/envoi" method="post"><label for="m">E-mail</label><input id="m" name="email" type="email" required>
        <div class="g-recaptcha" data-sitekey="x"></div></form></body></html>"""
        infos = analyser_html(html, "https://monsite.be/article")
        self.assertEqual(infos.meilleur_titre, "Gagnez un vélo")
        self.assertEqual(lien_participation(infos), "https://organisateur.be/jeu-velo")
        self.assertEqual(lien_reglement(infos), "https://monsite.be/reglement")
        self.assertTrue(infos.captcha)
        self.assertEqual(infos.formulaires[0].champs[0].libelle, "E-mail")


if __name__ == "__main__":
    unittest.main()
