"""Erreurs constatées dans la version 1.0.0 sur de vrais concours : chacune a son test."""
import sqlite3
import unittest
from datetime import date

from aide import TestAvecBase
from test_reseau_decouverte_auto import AvecServeur

REF = date(2026, 12, 30)


class TestDatesLimites(unittest.TestCase):
    def lire(self, texte, ref=REF):
        from concours.outils import extraire_date_limite
        return extraire_date_limite(texte, ref)

    def test_formulations_reelles(self):
        for texte, attendu in (
            ("Vous avez jusqu’au 2 janvier 2027 à 23h59 pour participer !", date(2027, 1, 2)),
            ("Fin du concours et tirage au sort le 04/01/2027.", date(2027, 1, 4)),
            ("Participation du 10 au 31 décembre 2026 inclus.\nTirage au sort le 4 janvier 2027.", date(2026, 12, 31)),
            ("Le concours se déroule du 10 décembre 2026 au lundi 4 janvier 2027.", date(2027, 1, 4)),
            ("Fin du jeu le 3 janvier 2027, tirage au sort le 10 janvier 2027.", date(2027, 1, 3)),
        ):
            self.assertEqual(self.lire(texte), attendu, texte)

    def test_autres_echeances_ignorees(self):
        for texte in ("Le bon d'achat est valable jusqu'au 30 juin 2027.", "Le gagnant devra répondre au plus tard le 16 janvier 2027.",
                      "Le salon se tient du 8 au 17 janvier 2027.", "Tirage au sort le 4 janvier 2027.",
                      "Concours : gagnez vos places pour l'exposition Chagall, à voir jusqu'au 14 février 2027."):
            self.assertIsNone(self.lire(texte), texte)

    def test_date_d_exposition_repetee(self):
        t = "Exposition Chagall au Cap jusqu'au 14/02/2027.\nGagnez vos places. Marc Chagall, jusqu'au 14/02/2027 à Mons."
        self.assertIsNone(self.lire(t))

    def test_date_du_jeu_avant_date_de_l_evenement(self):
        t = "Concours pour le festival qui se tient jusqu'au 28 février 2027.\nParticipez jusqu'au 5 janvier 2027 !"
        self.assertEqual(self.lire(t), date(2027, 1, 5))


class TestBelgique(unittest.TestCase):
    def valeur(self, texte):
        from concours.fiabilite import evaluer_belgique
        r = evaluer_belgique(texte)
        return r["valeur"], r["confiance"]

    def test_le_mot_belgique_ne_suffit_pas(self):
        self.assertEqual(self.valeur("Gagnez une bière belge."), ("inconnu", "aucune"))
        self.assertEqual(self.valeur("Vos données personnelles sont traitées selon la législation belge."), ("inconnu", "aucune"))
        self.assertEqual(self.valeur("Tous les concours en Belgique."), ("inconnu", "probable"))

    def test_residence(self):
        for t in ("Concours ouvert aux résidents belges.", "Toute personne de 18 ans domiciliée en Belgique.",
                  "Jeu ouvert à toute personne résidant en France, en Belgique ou au Luxembourg.", "Ouvert aux pays de l'Union européenne."):
            self.assertEqual(self.valeur(t)[0], "oui", t)

    def test_exclusions(self):
        for t in ("Jeu réservé aux personnes résidant en France métropolitaine (Corse comprise).",
                  "Ouvert à tous les pays hors Belgique.", "Ouvert à l'Union européenne, à l'exception de la Belgique."):
            self.assertEqual(self.valeur(t), ("non", "sure"), t)

    def test_contradiction(self):
        self.assertEqual(self.valeur("Ouvert aux résidents belges. Réservé aux résidents de France.")[0], "inconnu")


class TestGratuite(unittest.TestCase):
    def valeur(self, texte):
        from concours.fiabilite import evaluer_gratuite
        return evaluer_gratuite(texte)["valeur"]

    def test_cas(self):
        for t, v in (("Jeu gratuit, sans obligation d’achat.", "oui"), ("La participation au concours est gratuite.", "oui"),
                     ("Livraison gratuite dès 50 €.", "inconnu"), ("Envoyez votre preuve d'achat.", "non"),
                     ("Concours pour nos abonné(e)s : gagnez un pass.", "non"), ("Aucun achat n'est nécessaire pour jouer.", "oui"),
                     ("Jeu sans obligation d'achat. Conservez votre ticket de caisse pour doubler vos chances.", "inconnu")):
            self.assertEqual(self.valeur(t), v, t)


class TestLotEtValeur(unittest.TestCase):
    def test_types(self):
        from concours.analyse import classer_lot
        for titre, attendu in (
            ("Tentez de remporter un canapé d'angle droit 4 places convertible", "maison/jardin"),
            ("Gagnez une paire de chaussures de running", "mode/luxe"), ("Gagnez un iPhone 18 Pro", "smartphone"),
            ("Gagnez une montre Garmin vívoactive", "high-tech"), ("Gagnez 2 bons d'achats de 100€", "bon d'achat"),
            ("Tentez de gagner une machine expresso", "electromenager"), ("Gagnez 200€ chez ICI Paris XL", "bon d'achat"),
            ("Gagnez 1.000€", "argent"), ("500€ à gagner chez Coolblue", "argent"),
            ("Gagnez un calendrier de l'Avent beauté de 207 €", "autre"), ("Gagnez un MacBook Pro", "ordinateur"), ("Gagnez un abonnement de fleurs", "maison/jardin"),
            ("Gagnez une TV Philips", "televiseur"), ("Gagnez un chèque-cadeau voyage de 500€", "bon d'achat"),
            ("Gagnez un sac de luxe d'une valeur de 2200€", "mode/luxe"), ("Gagnez 2 nuits à l'hôtel", "voyage")):
            self.assertEqual(classer_lot(titre)[0], attendu, titre)

    def test_valeur_du_titre_prioritaire(self):
        from concours.fiabilite import evaluer_valeur
        v = evaluer_valeur("Gagnez un grille-pain d'une valeur de 229 €", "Autre lot d'une valeur de 899 €.")
        self.assertEqual(v["valeur"], 229)
        self.assertIsNone(evaluer_valeur("Gagnez un vélo", "Frais de port : 5 €."))


class TestOrganisateurEtFiche(unittest.TestCase):
    def test_organisateur(self):
        from concours.fiabilite import trouver_organisateur
        self.assertEqual(trouver_organisateur("Jeu organisé par MH FRANCE DISTRIBUTION. Cette opération"), "MH FRANCE DISTRIBUTION")
        self.assertEqual(trouver_organisateur("Bonne chance", "https://www.instagram.com/bagelcorner/p/Dgp/"), "@bagelcorner")
        self.assertIsNone(trouver_organisateur("Bonne chance", "https://www.instagram.com/p/Dgp/"))

    def test_fiche(self):
        from concours.fiabilite import lire_fiche
        f = lire_fiche("Résumé\n🏆\n Valeur du prix 500 €\n📅\n Date limite 4 janvier 2027\n👥\n Ouvert à Toutes les provinces\n"
                       "🏢\n Organisateur Antipode", REF)
        self.assertEqual((f["valeur"], f["date_limite"], f["belgique"], f["organisateur"]),
                         (500, date(2027, 1, 4), "Toutes les provinces", "Antipode"))
        self.assertEqual(lire_fiche("Valeur 20 €"), {})


RELAIS = """<html><head><title>{titre}</title><meta property="og:site_name" content="Relais">
<meta property="article:published_time" content="2099-12-15T10:00:00+00:00"></head><body>
<nav><a href="/x">Concours Belgique</a> Tous les concours en Belgique d'une valeur de 9999 €</nav>
<article><h1>{titre}</h1><p>{texte}</p><a href="{lien}">Participer</a>
<h3>Les concours similaires</h3><p>Gagnez une montre d'une valeur de 899 €. Date limite : 31/12/2098.
Réservé aux résidents de France métropolitaine.</p><a href="https://autre.be/concours">Participer</a></article>
<footer><a href="/conditions-generales-dutilisation/">Conditions générales d'utilisation</a></footer></body></html>"""


class TestSiteRelais(AvecServeur):
    def ajouter(self, chemin="/article"):
        from concours.decouverte import Decouverte
        cid, _, _ = Decouverte(self.depot, self.client).ajouter_url(self.url(chemin))
        return self.depot.concours(cid), self.depot.conditions(cid)

    def test_publication_instagram(self):
        self.srv.page("/article", RELAIS.format(titre="Gagnez une poêle", lien="https://www.instagram.com/marque/p/Abc/",
                                                texte="Pour participer : suivre @marque et commenter. Vous avez jusqu'au 2 janvier 2100 pour participer."))
        c, cond = self.ajouter()
        self.assertEqual(c["url_participation"], "https://www.instagram.com/marque/p/Abc/")
        self.assertEqual((c["mode_participation"], c["organisateur"]), ("reseau_social", "@marque"))
        self.assertEqual((c["date_limite"], c["valeur_estimee"], c["lot_type"]), ("2100-01-02", None, "maison/jardin"))
        self.assertEqual(c["eligible_belgique"], "inconnu", "le bloc « similaires » et le menu ne comptent pas")
        self.assertIsNone(cond["url_reglement"], "les conditions d'utilisation du site ne sont pas un règlement")
        self.assertIn("sans_reglement", cond["alertes"])

    def test_redirection_interne_et_reglement_pdf(self):
        try:
            from fpdf import FPDF
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf et fpdf2 sont nécessaires")
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=11)
        for ligne in ("Concours organisé par la société Dupont Belgium.", "Participation gratuite et sans obligation d'achat.",
                      "Ouvert aux personnes majeures domiciliées en Belgique.", "Date limite de participation : 20/12/2099.",
                      "Une participation par jour."):
            pdf.cell(0, 8, ligne, new_x="LMARGIN", new_y="NEXT")
        contenu = bytes(pdf.output())
        self.srv.page("/article", RELAIS.format(titre="Gagnez un vélo", texte="Un beau vélo à gagner.", lien=self.url("/go/12-velo")))
        self.srv.page("/go/12-velo", "", code=302, entetes={"Location": self.url("/jeu")})
        self.srv.page("/jeu", '<main><h1>Jeu vélo</h1><p>Remplissez le formulaire pour tenter de gagner le vélo de vos rêves cette semaine.</p>'
                              '<a href="/doc.pdf">Règlement</a><form><input type="email" name="email"></form></main>')
        self.srv.routes[("GET", "/doc.pdf")] = lambda h, corps: (200, "application/pdf", contenu, {})
        c, cond = self.ajouter()
        self.assertEqual(c["url_participation"], self.url("/jeu"))
        self.assertEqual(cond["url_reglement"], self.url("/doc.pdf"))
        self.assertEqual((c["gratuit"], c["eligible_belgique"], c["date_limite"], c["periode_participation"]),
                         ("oui", "oui", "2099-12-20", "jour"))
        self.assertEqual(cond["justifications"]["eligible_belgique"]["origine"], "reglement")
        self.assertIn("Dupont Belgium", c["organisateur"])

    def test_places_pour_un_concert_passe(self):
        self.srv.page("/article", '<meta property="article:published_time" content="2026-11-20"><article><h1>Gagnez vos places de concert</h1>'
                                  "<p>Phoebe Bridgers en concert le 6 décembre 2026 à l'AFAS Dome. Tentez votre chance avec notre magazine.</p></article>")
        c, cond = self.ajouter()
        self.assertEqual(c["statut"], "termine")
        self.assertIn("evenement_passe", cond["alertes"])

    def test_meme_concours_sur_deux_relais(self):
        self.srv.page("/jeu", "<p>Gagnez un vélo.</p>")
        for chemin in ("/a", "/b"):
            self.srv.page(chemin, RELAIS.format(titre="Gagnez un vélo", texte="Un vélo.", lien=self.url("/go/1")))
        self.srv.page("/go/1", "", code=302, entetes={"Location": self.url("/jeu?utm_source=x")})
        self.assertEqual(self.ajouter("/a")[0]["id"], self.ajouter("/b")[0]["id"])

    def test_vieilles_annonces_du_flux_ignorees(self):
        from concours.decouverte import Decouverte
        flux = ('<?xml version="1.0"?><rss version="2.0"><channel><item><title>Vieux</title><link>%s</link>'
                '<pubDate>Mon, 27 Oct 2025 20:57:01 +0000</pubDate></item></channel></rss>') % self.url("/vieux")
        self.srv.page("/flux", flux, typ="application/rss+xml")
        sid = self.depot.ajouter_source("Flux", "rss", self.url("/flux"))
        r = Decouverte(self.depot, self.client).executer([sid])
        self.assertEqual((r.trop_anciens, r.nouveaux), (1, 0))
        self.assertEqual(self.srv.requetes_vers("/vieux"), [])


class TestMigration(TestAvecBase):
    def test_base_1_0_0_conservee_et_sauvegardee(self):
        from concours import chemins, db
        self.base.fermer()
        chemins.chemin_base().unlink()
        cx = sqlite3.connect(chemins.chemin_base())
        cx.executescript(db.SCHEMA_V1)
        cx.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, description TEXT, applique_le TEXT NOT NULL)")
        cx.execute("INSERT INTO schema_version VALUES (1,'x','2026-10-11')")
        cx.execute("INSERT INTO parametres VALUES ('sources_defaut_chargees','1','2026-10-11')")
        cx.execute("INSERT INTO concours(titre,url,url_normalisee,decouvert_le,mis_a_jour_le) VALUES ('Ancien','https://a.be','https://a.be/','x','x')")
        cx.commit()
        cx.close()
        depot = self.rouvrir()
        self.assertEqual(self.base.version(), db.VERSION_SCHEMA)
        self.assertEqual(depot.lister_concours()[0]["titre"], "Ancien")
        self.assertEqual(len(list(chemins.dossier_sauvegardes().glob("*.db"))), 1)
        noms = [s["nom"] for s in depot.sources()]
        self.assertTrue(any("Moustique" in n for n in noms), "les nouvelles sources arrivent")
        self.assertFalse(any("Face à la crise" in n for n in noms), "une source supprimée ne revient pas")


if __name__ == "__main__":
    unittest.main()
