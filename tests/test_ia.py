"""IA facultative : contrôle des réponses, réglages et décision de l'utilisateur, avec un faux service local."""
import json
import os
import unittest
from unittest import mock

from aide import ServeurLocal, TestAvecBase

from concours import ia
from concours.coffre import CoffreSecrets, protection_systeme_disponible
from concours.ia import AssistantIA, ErreurIA, ReponseIllisible, controler, passages_utiles, valider_adresse

TEXTE = """Règlement du jeu Vélo.
Le jeu est organisé par la société Marque Test, à Namur.
La participation au jeu se fait sans obligation d'achat.
Le jeu est accessible à toute personne vivant en Belgique.
Le concours court du 1er janvier au 31 janvier 2027 inclus. Le tirage aura lieu le 5 février 2027.
Le lot est un vélo d'une valeur de 1.250 € TTC. La livraison est gratuite.
Toute participation par un robot est interdite. Le règlement est soumis au droit belge."""
VIDE = {"gratuit": "inconnu", "eligible_belgique": "inconnu", "date_limite": None, "valeur_estimee": None, "organisateur": None}


def rep(**champs):
    return {c: dict(zip(("valeur", "citation"), champs.get(c, ("inconnu", "")))) for c in ia.CHAMPS}


BONNE = rep(gratuit=("oui", "La participation au jeu se fait sans obligation d'achat."),
            eligible_belgique=("oui", "Le jeu est accessible à toute personne vivant en Belgique."),
            date_limite=("2027-01-31", "Le concours court du 1er janvier au 31 janvier 2027 inclus."),
            valeur_estimee=("1250", "Le lot est un vélo d'une valeur de 1.250 € TTC."),
            organisateur=("Marque Test", "Le jeu est organisé par la société Marque Test, à Namur."),
            automatisation=("interdite", "Toute participation par un robot est interdite."))


class TestControle(unittest.TestCase):
    def garde(self, concours=None, conditions=None, texte=TEXTE, **champs):
        return {c: v for c, v, _, _ in controler(rep(**champs), texte, {**VIDE, **(concours or {})}, conditions or {})}

    def test_reponse_prouvee(self):
        r = {c: v for c, v, _, _ in controler(BONNE, TEXTE, VIDE, {})}
        self.assertEqual(r, {"gratuit": "oui", "eligible_belgique": "oui", "date_limite": "2027-01-31", "valeur_estimee": "1250",
                             "organisateur": "Marque Test", "automatisation": "interdite"})

    def test_citations_refusees(self):
        for champ, valeur, citation, motif in (
            ("gratuit", "oui", "Participation 100 % gratuite pour tous.", "phrase inventée"),
            ("gratuit", "oui", "La livraison est gratuite.", "sans rapport avec la participation"),
            ("gratuit", "non", "La participation au jeu se fait sans obligation d'achat.", "dit le contraire"),
            ("eligible_belgique", "oui", "Le règlement est soumis au droit belge.", "clause juridique"),
            ("eligible_belgique", "non", "Le jeu est accessible à toute personne vivant en Belgique.", "dit le contraire"),
            ("date_limite", "2027-02-05", "Le tirage aura lieu le 5 février 2027.", "date du tirage"),
            ("date_limite", "2027-01-01", "Le concours court du 1er janvier au 31 janvier 2027 inclus.", "date de début"),
            ("date_limite", "bientôt", "Le concours court du 1er janvier au 31 janvier 2027 inclus.", "illisible"),
            ("valeur_estimee", "5000", "Le lot est un vélo d'une valeur de 1.250 € TTC.", "autre montant"),
            ("organisateur", "Pirate", "Le jeu est organisé par la société Marque Test, à Namur.", "nom absent"),
            ("automatisation", "autorisee", "Toute participation par un robot est interdite.", "jamais d'autorisation"),
            ("gratuit", "oui", "", "sans citation")):
            self.assertEqual(self.garde(**{champ: (valeur, citation)}), {}, motif)

    def test_exclusion_jamais_levee(self):
        q = {"gratuit": BONNE["gratuit"].values(), "eligible_belgique": BONNE["eligible_belgique"].values()}
        self.assertEqual(self.garde({"gratuit": "non", "eligible_belgique": "non"}, **q), {})

    def test_information_existante_gardee(self):
        r = controler(BONNE, TEXTE, {"gratuit": "oui", "eligible_belgique": "oui", "date_limite": "2027-01-15", "valeur_estimee": 9,
                                     "organisateur": "X"}, {"automatisation": "interdite"})
        self.assertEqual(r, [])

    def test_contradiction_signalee(self):
        t = TEXTE + "\nPour participer, preuve d'achat exigée."
        r = controler(rep(gratuit=("non", "Pour participer, preuve d'achat exigée.")), t, {**VIDE, "gratuit": "oui"}, {})
        self.assertEqual([(x[1], x[3]) for x in r], [("non", True)])

    def test_reponses_bizarres(self):
        for r in ({}, {"gratuit": "oui"}, {"gratuit": None}, {"gratuit": {"valeur": ["oui"], "citation": 3}}):
            self.assertEqual(controler(r, TEXTE, VIDE, {}), [])

    def test_passages_utiles(self):
        long = "Blabla sans rapport aucun.\n" * 900 + TEXTE + "\nBlabla final." * 900
        p = passages_utiles(long)
        self.assertLessEqual(len(p), ia.TAILLE_TEXTE)
        for phrase in ("sans obligation d'achat", "vivant en Belgique", "31 janvier 2027"):
            self.assertIn(phrase, p)
        self.assertEqual(passages_utiles(TEXTE), TEXTE)

    def test_adresses(self):
        self.assertEqual(valider_adresse("https://api.exemple.eu/v1/"), "https://api.exemple.eu/v1")
        for a in ("http://api.exemple.eu", "", "ftp://x", "https://u:p@x.eu", "https://x.eu?a=1", "http://127.0.0.1.pirate.eu"):
            with self.assertRaises(ErreurIA, msg=a):
                valider_adresse(a)


class TestService(TestAvecBase):
    def setUp(self):
        super().setUp()
        self.srv = ServeurLocal()
        self.addCleanup(self.srv.arreter)
        p = mock.patch.object(ia, "OLLAMA", self.srv.base_url)
        p.start()
        self.addCleanup(p.stop)
        self.contenu, self.code, self.recu = json.dumps(BONNE), 200, []

        def repondre(h, corps):
            self.recu.append((dict(h.headers), json.loads(corps)))
            r = {"message": {"content": self.contenu}, "choices": [{"message": {"content": self.contenu}}]}
            return self.code, "application/json", json.dumps(r if self.code == 200 else {"error": "détail"}), {}
        self.srv.routes.update({("POST", "/api/chat"): repondre, ("POST", "/chat/completions"): repondre})
        self.ia = AssistantIA(self.depot)
        self.cid = self.concours(titre="Vélo", gratuit="inconnu", eligible_belgique="inconnu", date_limite=None, valeur_estimee=None)
        self.depot.enregistrer_conditions(self.cid, {"texte": TEXTE, "empreinte": "e1", "automatisation": "autorisee"})
        if not protection_systeme_disponible():
            CoffreSecrets(self.base).definir_phrase("phrase de test")

    def test_desactivee_par_defaut(self):
        self.assertFalse(self.ia.active)
        with self.assertRaises(ErreurIA):
            self.ia.analyser(self.cid)
        self.assertEqual(self.recu, [])

    def test_locale_propose_puis_utilisateur_decide(self):
        self.ia.configurer("locale", "petit:2b")
        self.assertEqual(self.ia.a_analyser(), [self.cid])
        self.assertGreaterEqual(self.ia.analyser(self.cid), 4)
        self.assertEqual(self.depot.concours(self.cid)["gratuit"], "inconnu", "rien n'est changé sans l'utilisateur")
        self.assertEqual(self.ia.a_analyser(), [], "un texte n'est lu qu'une fois")
        for p in ia.lister(self.depot):
            ia.accepter(self.depot, p["id"])
        c, k = self.depot.concours(self.cid), self.depot.conditions(self.cid)
        self.assertEqual((c["gratuit"], c["eligible_belgique"], c["date_limite"], c["valeur_estimee"]), ("oui", "oui", "2027-01-31", 1250))
        self.assertEqual((k["automatisation"], k["justifications"]["gratuit"]["origine"]), ("interdite", "ia"))
        self.assertFalse(k["verifie_par_utilisateur"])
        self.assertEqual(c["categorie"], "manuel", "l'IA n'ouvre jamais la participation automatique")
        self.assertEqual(self.ia.analyser(self.cid), 0)

    def test_aucune_donnee_personnelle_transmise(self):
        from concours.participation_auto import Profil
        Profil(self.depot).enregistrer({"prenom": "Zoé", "nom": "Testeur", "email": "zoe@exemple.be"})
        self.ia.configurer("locale", "petit:2b")
        self.ia.analyser(self.cid)
        envoi = json.dumps(self.recu, ensure_ascii=False)
        for secret in ("Zoé", "Testeur", "zoe@exemple.be"):
            self.assertNotIn(secret, envoi)
        self.assertEqual(self.recu[0][1]["format"], ia.SCHEMA)

    def test_en_ligne_cle_protegee(self):
        self.ia.configurer("en_ligne", "modele", self.srv.base_url, "cle-tres-secrete-123")
        self.ia.analyser(self.cid)
        self.assertEqual(self.recu[0][0]["Authorization"], "Bearer cle-tres-secrete-123")
        self.depot.journaliser("info", "essai", "cle-tres-secrete-123")
        self.depot.exporter_json()
        self.ia.configurer("en_ligne", "modele", "https://autre.exemple.eu/v1")
        self.assertFalse(self.ia.cle_enregistree, "la clé n'est jamais envoyée à un autre service")
        with self.assertRaisesRegex(ErreurIA, "Aucune clé"):
            self.ia.analyser(self.cid)
        self.base.fermer()
        for racine, _, fichiers in os.walk(self.dossier):
            for f in fichiers:
                with open(os.path.join(racine, f), "rb") as h:
                    self.assertNotIn(b"cle-tres-secrete-123", h.read(), f)

    def test_limite_quotidienne(self):
        self.ia.configurer("en_ligne", "modele", self.srv.base_url)
        self.depot.definir_parametre("ia_max_jour", "1")
        self.ia.analyser(self.cid)
        with self.assertRaisesRegex(ErreurIA, "quotidienne"):
            self.ia.analyser(self.cid)
        self.assertEqual(len(self.recu), 1)

    def test_pannes(self):
        self.ia.configurer("locale", "petit:2b")
        self.contenu = "Bien sûr ! Voici ma réponse."
        with self.assertRaises(ReponseIllisible):
            self.ia.analyser(self.cid)
        self.assertEqual(self.ia.analyser_plusieurs([self.cid]), (0, 0, 1))
        self.contenu = "```json\n" + json.dumps(BONNE) + "\n```"
        self.assertGreater(self.ia.analyser(self.cid), 0)
        for code, mot in ((402, "paiement"), (429, "Limite"), (404, "introuvable")):
            self.code = code
            with self.assertRaisesRegex(ErreurIA, mot):
                self.ia.analyser(self.cid)
        with mock.patch.object(ia, "OLLAMA", "http://127.0.0.1:9"), self.assertRaisesRegex(ErreurIA, "injoignable"):
            self.ia.analyser(self.cid)

    def test_arret_urgence(self):
        from concours.depot import ArretUrgenceActif
        self.ia.configurer("locale", "petit:2b")
        self.depot.activer_arret_urgence(True)
        with self.assertRaises(ArretUrgenceActif):
            self.ia.analyser(self.cid)
        self.assertEqual(self.recu, [])

    def test_modeles_cloud_ecartes(self):
        self.srv.page("/api/tags", json.dumps({"models": [{"name": "a:2b"}, {"name": "b:cloud"}, {"name": "c", "remote_host": "x"}]}),
                      typ="application/json")
        self.assertEqual(self.ia.modeles_locaux(), ["a:2b"])
        with self.assertRaises(ErreurIA):
            self.ia.configurer("locale", "gros-cloud")

    def test_reglement_modifie_et_refus(self):
        self.ia.configurer("locale", "petit:2b")
        self.ia.analyser(self.cid)
        p = ia.lister(self.depot)[0]
        ia.refuser(self.depot, p["id"])
        self.depot.base.executer("UPDATE conditions SET ia_empreinte=NULL")
        self.ia.analyser(self.cid)
        self.assertNotIn(p["champ"], [x["champ"] for x in ia.lister(self.depot)], "un refus est définitif")
        autre = ia.lister(self.depot)[0]
        self.depot.enregistrer_conditions(self.cid, {"empreinte": "e2"})
        self.assertEqual(ia.lister(self.depot), [])
        from concours.depot import ErreurMetier
        with self.assertRaises(ErreurMetier):
            ia.accepter(self.depot, autre["id"])

    def test_choix_gardes_a_l_actualisation(self):
        anciennes = {"justifications": {"automatisation": {"valeur": "interdite", "origine": "ia",
                                                           "extrait": "Toute participation par un robot est interdite."}}}
        n = {"texte": TEXTE, "automatisation": "inconnue", "justifications": {}}
        ia.conserver_acceptees(anciennes, n)
        self.assertEqual(n["automatisation"], "interdite")
        n = {"texte": "Nouveau règlement.", "automatisation": "inconnue", "justifications": {}}
        ia.conserver_acceptees(anciennes, n)
        self.assertEqual(n["automatisation"], "inconnue")


if __name__ == "__main__":
    unittest.main()
