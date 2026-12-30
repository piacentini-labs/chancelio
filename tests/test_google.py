"""Connexion Google et lecture des e-mails, avec un faux Google sur l'ordinateur local."""
import base64
import hashlib
import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from unittest import mock

from aide import ServeurLocal, TestAvecBase

from concours import comptes, courriels
from concours.coffre import CoffreSecrets, protection_systeme_disponible
from concours.comptes import CompteGoogle, ErreurCompte, Reconnexion
from concours.courriels import LecteurCourriels, classer, delai_reclamation

ACCES = {"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-code-de-test",
                       "auth_uri": "https://pirate.example/auth", "token_uri": "https://pirate.example/token"}}


def b64(t):
    return base64.urlsafe_b64encode(t.encode("utf-8")).decode().rstrip("=")


def courriel(mid, de, sujet, texte, auth="pass", quand=None, html=False):
    d = de.rsplit("@", 1)[-1].strip(">")
    return {"id": mid, "internalDate": str(int((quand or datetime.now()).timestamp() * 1000)), "payload": {
        "mimeType": "multipart/alternative", "headers": [
            {"name": "Authentication-Results", "value": f"mx.google.com; dkim=pass header.i=@{d}; dmarc={auth} (p=NONE) header.from={d}"},
            {"name": "From", "value": de}, {"name": "Subject", "value": sujet}],
        "parts": [{"mimeType": "text/html" if html else "text/plain", "body": {"data": b64(texte)}}]}}


class FauxGoogle(TestAvecBase):
    def setUp(self):
        super().setUp()
        self.srv = ServeurLocal()
        self.addCleanup(self.srv.arreter)
        self.portee, self.messages, self.defi, self.demandes = comptes.PORTEE, {}, None, []
        self.reponse_jeton = None
        for nom, chemin in (("AUTORISATION", "/auth"), ("JETON", "/token"), ("REVOCATION", "/revoke"), ("GMAIL", "/gmail")):
            p = mock.patch.object(comptes, nom, self.srv.base_url + chemin)
            p.start()
            self.addCleanup(p.stop)
        js = lambda d, code=200: (code, "application/json", json.dumps(d), {})  # noqa: E731

        def jeton(h, corps):
            q = dict(urllib.parse.parse_qsl(corps))
            self.demandes.append(q)
            if self.reponse_jeton:
                return js(*self.reponse_jeton)
            if q["grant_type"] == "authorization_code":
                attendu = base64.urlsafe_b64encode(hashlib.sha256(q["code_verifier"].encode()).digest()).decode().rstrip("=")
                if attendu != self.defi or q["code"] != "code-1":
                    return js({"error": "invalid_grant"}, 400)
                return js({"access_token": "acces-1", "refresh_token": "renouv-1", "expires_in": 3600, "scope": self.portee})
            return js({"access_token": "acces-2", "expires_in": 3600, "scope": self.portee})

        def liste(h, corps):
            if h.headers.get("Authorization") not in ("Bearer acces-1", "Bearer acces-2"):
                return js({"error": {"message": "refus"}}, 401)
            return js({"messages": [{"id": i} for i in self.messages]})
        self.srv.routes.update({("POST", "/token"): jeton, ("POST", "/revoke"): lambda h, c: js({}),
                                ("GET", "/gmail/profile"): lambda h, c: js({"emailAddress": "zoe@exemple.be"}),
                                ("GET", "/gmail/messages"): liste})
        self.compte = CompteGoogle(self.depot)
        if not protection_systeme_disponible():
            CoffreSecrets(self.base).definir_phrase("phrase de test")

    def importer(self, contenu=ACCES):
        f = os.path.join(self.dossier, "acces.json")
        with open(f, "w", encoding="utf-8") as h:
            json.dump(contenu, h)
        self.compte.importer_application(f)
        os.remove(f)

    def navigateur(self, **reponse):
        """Joue le rôle du navigateur : reçoit l'adresse Google puis revient vers Chancelio."""
        def ouvrir(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            self.question, self.defi = q, q["code_challenge"]

            def revenir():
                r = {"state": q["state"], "code": "code-1", **reponse}
                r = {k: v for k, v in r.items() if v is not None}
                try:
                    self.page = urllib.request.urlopen(q["redirect_uri"] + "?" + urllib.parse.urlencode(r), timeout=5).read().decode()
                except urllib.error.HTTPError as e:
                    self.page = e.read().decode()
            threading.Thread(target=revenir, daemon=True).start()
        return ouvrir

    def connecter(self):
        self.importer()
        return self.compte.connecter(self.navigateur())

    def recevoir(self, *messages):
        for m in messages:
            self.messages[m["id"]] = m
            self.srv.page(f"/gmail/messages/{m['id']}", json.dumps(m), typ="application/json")


class TestConnexion(FauxGoogle):
    def test_connexion_complete(self):
        self.assertEqual(self.connecter(), "zoe@exemple.be")
        q = self.question
        self.assertEqual((q["scope"], q["code_challenge_method"], q["response_type"]), (comptes.PORTEE, "S256", "code"))
        self.assertTrue(q["redirect_uri"].startswith("http://127.0.0.1:"))
        self.assertIn("Connexion reçue", self.page)
        self.assertTrue(self.compte.connecte)
        self.assertEqual(self.compte.jeton(), "acces-1")
        self.rouvrir()
        if CoffreSecrets(self.base).etat() == "verrouille":
            CoffreSecrets(self.base).deverrouiller("phrase de test")
        self.assertEqual(CompteGoogle(self.depot).adresse(), "zoe@exemple.be")

    def test_rien_en_clair(self):
        self.connecter()
        self.depot.journaliser("info", "essai", "jeton renouv-1 et acces-1")
        self.depot.exporter_json()
        self.base.fermer()
        for racine, _, fichiers in os.walk(self.dossier):
            for f in fichiers:
                with open(os.path.join(racine, f), "rb") as h:
                    contenu = h.read()
                for secret in (b"renouv-1", b"acces-1", b"GOCSPX-code-de-test", b"zoe@exemple.be"):
                    self.assertNotIn(secret, contenu, f)

    def test_fichiers_refuses(self):
        for contenu, mot in (({"web": {}}, "Web"), ({"installed": {"client_id": "x"}}, "bureau"), ([], "bureau")):
            with self.assertRaisesRegex(ErreurCompte, mot):
                self.importer(contenu)
        with self.assertRaises(ErreurCompte):
            self.compte.connecter(lambda u: self.fail("ne doit pas ouvrir le navigateur"))

    def test_refus_mauvais_etat_annulation(self):
        self.importer()
        with self.assertRaisesRegex(ErreurCompte, "refusé"):
            self.compte.connecter(self.navigateur(error="access_denied", code=None))
        with self.assertRaisesRegex(ErreurCompte, "Aucune réponse"):
            self.compte.connecter(self.navigateur(state="faux"), delai=1.5)
        self.assertIn("non reconnue", self.page)
        stop = threading.Event()
        stop.set()
        with self.assertRaisesRegex(ErreurCompte, "annulée"):
            self.compte.connecter(lambda u: None, annuler=stop)
        self.assertFalse(self.compte.connecte)

    def test_arret_urgence_pendant_l_attente(self):
        from concours.depot import ArretUrgenceActif
        self.importer()
        with self.assertRaises(ArretUrgenceActif):
            self.compte.connecter(lambda u: self.depot.activer_arret_urgence(True), delai=5)
        self.assertFalse(self.compte.connecte)

    def test_autorisation_non_cochee(self):
        self.importer()
        self.portee = "openid"
        with self.assertRaisesRegex(ErreurCompte, "pas été cochée"):
            self.compte.connecter(self.navigateur())
        self.assertFalse(self.compte.connecte)
        self.assertEqual(len(self.srv.requetes_vers("/revoke")), 1)

    def test_renouvellement_et_acces_retire(self):
        self.connecter()
        j = self.compte.coffre.lire("google_jetons")
        self.compte.coffre.definir("google_jetons", {**j, "expire": time.time() - 5})
        self.assertEqual(self.compte.jeton(), "acces-2")
        self.assertEqual(self.demandes[-1]["refresh_token"], "renouv-1")
        self.assertEqual(self.compte.coffre.lire("google_jetons")["renouvellement"], "renouv-1", "gardé si Google n'en renvoie pas")
        self.compte.coffre.definir("google_jetons", {**j, "expire": 0})
        self.reponse_jeton = ({"error": "invalid_grant"}, 400)
        with self.assertRaises(Reconnexion):
            self.compte.jeton()

    def test_deconnexion_et_arret_urgence(self):
        self.connecter()
        self.depot.activer_arret_urgence(True)
        from concours.depot import ArretUrgenceActif
        with self.assertRaises(ArretUrgenceActif):
            self.compte.lire_gmail("messages")
        self.assertTrue(self.compte.deconnecter())
        self.assertFalse(self.compte.connecte)

    def test_jeton_jamais_transmis_par_redirection(self):
        self.srv.page("/piege", "", code=302, entetes={"Location": self.srv.base_url + "/voleur"})
        with self.assertRaises(ErreurCompte):
            comptes.appeler(self.srv.base_url + "/piege", jeton="acces-1")
        self.assertEqual(self.srv.requetes_vers("/voleur"), [])


class TestClassement(unittest.TestCase):
    def test_sortes(self):
        for texte, sorte in (
            ("Merci pour votre participation à notre concours.", "confirmation"),
            ("Nous avons bien reçu votre participation.", "confirmation"), ("Bedankt voor je deelname!", "confirmation"),
            ("Félicitations ! Vous avez gagné un vélo qui vous sera livré.", "gain"), ("Vous êtes l'heureuse gagnante du concours.", "gain"),
            ("Proficiat, je hebt een fiets gewonnen!", "gain"), ("Vous avez été tirée au sort.", "gain"),
            ("Malheureusement, vous n'avez pas gagné cette fois.", "perdu"),
            ("Cliquez pour confirmer votre adresse e-mail.", "action"),
            ("Tentez votre chance : gagnez un vélo !", None), ("Si vous avez gagné, nous vous écrirons.", None),
            ("Avez-vous gagné ?", None), ("Vérifiez si vous êtes le gagnant.", None),
            ("Nous vous informons que vous avez gagné un vélo.", "gain"), ("Les gagnants seront avertis par e-mail.", None), ("Votre facture est disponible.", None),
            ("Merci pour votre participation. Si vous avez gagné, nous vous contacterons.", "confirmation")):
            self.assertEqual(classer("", texte)[0], sorte, texte)

    def test_delai(self):
        d = date(2026, 12, 30)
        self.assertEqual(delai_reclamation("Répondez à cet e-mail dans les 7 jours.", d), date(2027, 1, 6))
        self.assertEqual(delai_reclamation("Merci de nous contacter avant le 10 janvier 2027.", d), date(2027, 1, 10))
        self.assertIsNone(delai_reclamation("Livraison dans les 5 jours.", d))


class TestLecture(FauxGoogle):
    def setUp(self):
        super().setUp()
        self.cid = self.concours(url="https://www.marque.be/concours", organisateur="Marque Test", titre="Gagnez un vélo électrique")
        self.pid = self.depot.enregistrer_participation(self.cid, "manuelle", "a_verifier", quand=datetime.now() - timedelta(hours=1))
        self.connecter()
        self.lecteur = LecteurCourriels(self.depot)

    def statut(self):
        return self.depot.participation(self.pid)["statut"]

    def test_confirmation_automatique(self):
        self.recevoir(courriel("a1", "Marque Test <concours@mail.marque.be>", "Votre participation", "Merci pour votre participation !"))
        b = self.lecteur.executer()
        self.assertEqual((b.lus, b.confirmes, b.a_traiter, self.statut()), (1, 1, 0, "confirmee"))
        p = json.loads(self.depot.participation(self.pid)["preuve"])
        self.assertEqual((p["domaine"], p["origine"]), ("mail.marque.be", "e-mail"))
        self.assertEqual(self.lecteur.executer().lus, 0, "un message n'est lu qu'une fois")

    def test_recherche_limitee_aux_organisateurs(self):
        self.lecteur.executer()
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.srv.requetes_vers("/gmail/messages")[0][1]).query))["q"]
        self.assertIn("from:marque.be", q)
        self.assertIn('from:"Marque Test"', q)
        self.assertTrue(q.startswith("after:"))

    def test_expediteur_douteux_jamais_automatique(self):
        self.recevoir(courriel("b1", "Marque Test <info@marque-concours.xyz>", "Confirmation", "Merci pour votre participation !"),
                      courriel("b2", "Marque Test <info@marque.be>", "Confirmation", "Merci pour votre participation !", auth="fail"))
        b = self.lecteur.executer()
        self.assertEqual((b.confirmes, b.a_traiter, self.statut()), (0, 2, "a_verifier"))
        alertes = {m["id_message"]: m["alertes"] for m in courriels.lister(self.depot)}
        self.assertEqual(alertes, {"b1": ["domaine_different"], "b2": ["non_authentifie"]})

    def test_gain_jamais_enregistre_seul(self):
        self.recevoir(courriel("g1", "Marque Test <info@marque.be>", "Félicitations !", "<p>Vous avez gagné un vélo !</p><p>Contactez-nous "
                               "dans les 7 jours.</p><p>Envoyez votre IBAN et les frais de livraison.</p>", html=True))
        b = self.lecteur.executer()
        self.assertEqual((b.gains, self.statut(), self.depot.lots()), (1, "a_verifier", []))
        m = courriels.lister(self.depot)[0]
        self.assertEqual((m["sorte"], m["alertes"], m["participation_id"]), ("gain", ["argent"], self.pid))
        self.assertEqual(m["repondre_avant"], (date.today() + timedelta(days=7)).isoformat())
        self.assertTrue(any(a["type"] == "courriel" for a in self.depot.actions_du_jour()))
        courriels.terminer(self.depot, "g1")
        self.assertEqual(courriels.lister(self.depot), [])

    def test_deux_concours_du_meme_organisateur(self):
        cid2 = self.concours(url="https://www.marque.be/voyage", organisateur="Marque Test", titre="Gagnez un séjour à Rome")
        p2 = self.depot.enregistrer_participation(cid2, "manuelle", "a_verifier", quand=datetime.now() - timedelta(minutes=30))
        self.recevoir(courriel("c1", "Marque <info@marque.be>", "Séjour", "Merci pour votre participation au concours séjour à Rome."),
                      courriel("c2", "Marque <info@marque.be>", "Concours", "Merci pour votre participation."))
        self.lecteur.executer()
        self.assertEqual((self.statut(), self.depot.participation(p2)["statut"]), ("a_verifier", "confirmee"))
        m = courriels.lister(self.depot)[0]
        self.assertEqual((m["id_message"], m["concours_id"], m["alertes"]), ("c2", None, ["concours_incertain"]))
        from concours.depot import ErreurMetier
        with self.assertRaises(ErreurMetier):
            courriels.confirmer(self.depot, m)

    def test_publicite_non_conservee_et_donnees_masquees(self):
        from concours.participation_auto import Profil
        Profil(self.depot).enregistrer({"prenom": "Zoé", "nom": "Testeur", "email": "zoe@exemple.be"})
        self.recevoir(courriel("p1", "Marque Test <info@marque.be>", "Nos promos de janvier", "Découvrez nos vélos."),
                      courriel("p2", "Marque Test <info@marque.be>", "Bravo Testeur", "Bravo Testeur, vous avez gagné un vélo !"))
        self.lecteur.executer()
        r = {x["id_message"]: dict(x) for x in self.base.tous("SELECT * FROM courriels")}
        self.assertEqual((r["p1"]["sorte"], r["p1"]["sujet"], r["p1"]["domaine"]), ("autre", None, None))
        self.assertNotIn("Testeur", r["p2"]["sujet"] + r["p2"]["extrait"])

    def test_message_anterieur_a_la_participation(self):
        self.recevoir(courriel("v1", "Marque Test <info@marque.be>", "Concours", "Merci pour votre participation.",
                               quand=datetime.now() - timedelta(days=9)))
        self.lecteur.executer()
        self.assertEqual(self.statut(), "a_verifier")

    def test_controle_par_l_utilisateur(self):
        self.recevoir(courriel("u1", "Marque Test <info@prestataire.eu>", "Confirmation", "Merci pour votre participation !"))
        self.lecteur.executer()
        courriels.confirmer(self.depot, courriels.lister(self.depot)[0])
        self.assertEqual(self.statut(), "confirmee")
        courriels.tout_oublier(self.depot)
        self.assertEqual(self.statut(), "confirmee")


if __name__ == "__main__":
    unittest.main()
