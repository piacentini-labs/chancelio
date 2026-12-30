"""Participation assistée avec un vrai moteur de navigateur, sur un serveur local."""
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from aide import RACINE, ServeurLocal, TestAvecBase
from test_formulaires import PROFIL

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

from concours import assistant  # noqa: E402

PAGE = """<!doctype html><meta charset="utf-8"><h1>Gagnez un vélo</h1><p>Bonne chance !</p>
<form method="post" action="/envoi">
<label for="p">Prénom</label><input id="p" name="f1"><label for="n">Nom</label><input id="n" name="f2">
<label>E-mail <input type="email" name="mail"></label>
<div style="position:absolute;left:-5000px"><input name="email2" id="piege"></div>
<input name="telephone" style="display:none">
<label for="d">Date de naissance</label><input id="d" type="date" name="dn">
<label for="c">Pays</label><select id="c" name="pays"><option value="">Choisir</option><option value="32">Belgique</option></select>
<fieldset><legend>Civilité</legend><label><input type="radio" name="civ" value="1">Monsieur</label>
<label><input type="radio" name="civ" value="2">Madame</label></fieldset>
<fieldset><legend>Combien de roues ?</legend><label><input type="radio" name="q" value="1">Une</label>
<label><input type="radio" name="q" value="2">Deux</label></fieldset>
<label><input type="checkbox" name="regl" required> J'accepte le règlement</label>
<label><input type="checkbox" name="news" checked> Je m'abonne à la newsletter</label>
<div id="js"></div><iframe src="/cadre" width="400" height="120"></iframe><button>Envoyer</button></form>
<script>setTimeout(()=>{const r=document.getElementById('js').attachShadow({mode:'open'});
r.innerHTML='<label for="v">Localité</label><input id="v">';
r.getElementById('v').addEventListener('input',e=>{window.recu=e.target.value})},50)</script>"""


@unittest.skipUnless(assistant.disponible(), "PySide6 absent")
class TestFenetre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(["test"])
        cls.srv = ServeurLocal()
        cls.srv.page("/jeu", PAGE)
        cls.srv.page("/cadre", '<meta charset="utf-8"><label for="z">Code postal</label><input id="z" name="z">')
        cls.srv.page("/envoi", "<h1>Merci pour votre participation !</h1>", methode="POST")

    @classmethod
    def tearDownClass(cls):
        cls.srv.arreter()

    def attendre(self, condition, delai=20):
        fin = time.time() + delai
        while time.time() < fin:
            self.app.processEvents()
            if condition():
                return
            time.sleep(0.01)
        self.fail("délai dépassé")

    def js(self, f, code, monde=0):
        r = []
        f.page.runJavaScript(f"JSON.stringify({code})", monde, r.append)
        self.attendre(lambda: r)
        return json.loads(r[0]) if r[0] else None

    def ouvrir(self, chemin="/jeu"):
        from concours.bureau.fenetre_formulaire import FenetreFormulaire
        charge = []
        f = FenetreFormulaire({"url": self.srv.base_url + chemin, "titre": "Test", "profil": PROFIL})
        f.vue.loadFinished.connect(charge.append)
        f.show()
        self.attendre(lambda: charge)
        self.attendre(lambda: self.js(f, "!!document.getElementById('js').shadowRoot"))
        return f

    def test_preremplissage_puis_envoi_par_l_utilisateur(self):
        from concours.bureau.fenetre_formulaire import _texte, trouver_confirmation
        f = self.ouvrir()
        fini = []
        f.preremplir(lambda: fini.append(1))
        self.attendre(lambda: fini)
        v = self.js(f, "Object.fromEntries(new FormData(document.forms[0]))")
        self.assertEqual({k: v.get(k) for k in ("f1", "f2", "mail", "dn", "pays", "civ")},
                         {"f1": "Zoé", "f2": "Testeur", "mail": "zoe@exemple.be", "dn": "1984-03-05", "pays": "32", "civ": "2"})
        self.assertEqual((v["email2"], v["telephone"]), ("", ""), "champs invisibles jamais remplis")
        self.assertNotIn("q", v, "aucune réponse à la question")
        self.assertNotIn("regl", v, "règlement jamais coché")
        self.assertNotIn("news", v, "publicité décochée")
        self.assertEqual(self.js(f, "window.recu"), "Charleroi", "champ créé par JavaScript, événement reçu par le site")
        self.assertEqual(self.js(f, "document.querySelector('iframe').contentDocument.getElementById('z').value"), "6000")
        self.assertIsNone(self.js(f, "window.__chancelio || null"), "code invisible pour le site")
        self.assertEqual(self.srv.requetes_vers("/envoi"), [], "rien n'est envoyé")

        self.js(f, "(document.querySelector('[name=regl]').checked=true, document.querySelector('form button').click(), 1)")
        self.attendre(lambda: f.page.url().path() == "/envoi" and not f.page.isLoading())
        lus = []
        f.lire_cadres(lambda x: lus.append(x))
        self.attendre(lambda: lus)
        preuve = trouver_confirmation(_texte(lus[0]), f.textes_avant)
        self.assertEqual(preuve, "Merci pour votre participation")
        f.terminer(preuve)
        self.assertEqual((f.resultat["participation"], f.resultat["confirmation"]), (True, preuve))

    def test_choix_de_l_utilisateur_conserves(self):
        f = self.ouvrir()
        self.js(f, "(document.getElementById('p').value='Autre', document.querySelector('[name=civ]').checked=true, 1)")
        fini = []
        f.preremplir(lambda: fini.append(1))
        self.attendre(lambda: fini)
        v = self.js(f, "Object.fromEntries(new FormData(document.forms[0]))")
        self.assertEqual((v["f1"], v["civ"]), ("Autre", "1"))
        f.close()

    def test_adresse_non_chiffree_refusee(self):
        from PySide6.QtCore import QUrl

        from concours.bureau.fenetre_formulaire import adresse_sure, trouver_confirmation
        self.assertFalse(adresse_sure(QUrl("http://exemple.be/jeu")))
        self.assertTrue(adresse_sure(QUrl("https://exemple.be/jeu")))
        self.assertIsNone(trouver_confirmation("Merci de votre participation", "merci de votre participation"),
                          "message déjà présent avant l'envoi")

    def test_processus_separe(self):
        """Lancement réel, comme depuis l'application ; fermeture sans participer."""
        env = {**os.environ, "CHANCELIO_TEST": "1"}
        code = ("import sys;sys.path.insert(0,sys.argv.pop());from PySide6.QtCore import QTimer;"
                "from PySide6.QtWidgets import QApplication;a=QApplication([]);QTimer.singleShot(1500,a.closeAllWindows);"
                "from concours.bureau.fenetre_formulaire import lancer;lancer()")
        p = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(RACINE)], env=env, capture_output=True, timeout=60,
                           input=json.dumps({"url": self.srv.base_url + "/jeu", "profil": PROFIL}).encode())
        self.assertEqual(json.loads(p.stdout.decode().strip().splitlines()[-1]), {"participation": False}, p.stderr[-500:])


class TestAssistant(TestAvecBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(assistant, "Profil", lambda d: mock.Mock(lire=lambda: dict(PROFIL)))
        p.start()
        self.addCleanup(p.stop)

    def test_refus(self):
        from concours.depot import ErreurMetier
        for i, kw in enumerate(({"gratuit": "non"}, {"eligible_belgique": "non"}, {"date_limite": "2020-01-01"},
                                {"url_participation": "https://www.instagram.com/marque/p/Abc/"})):
            cid = self.concours(url=f"https://exemple.be/c/{i}", titre=f"Concours {i}", organisateur=f"Marque {i}", **kw)
            with self.assertRaises(ErreurMetier, msg=str(kw)):
                assistant.preparer(self.depot, cid)

    def test_enregistrement_et_limite(self):
        from concours.depot import ErreurMetier
        cid = self.concours()
        self.assertEqual(assistant.preparer(self.depot, cid)["url"], "https://exemple.be/concours/1")
        self.assertIsNone(assistant.enregistrer(self.depot, cid, {"participation": False}))
        pid = assistant.enregistrer(self.depot, cid, {"participation": True, "confirmation": "Merci", "domaine": "exemple.be"})
        self.assertEqual(self.depot.participation(pid)["statut"], "confirmee")
        with self.assertRaises(ErreurMetier):
            assistant.preparer(self.depot, cid)

    def test_sans_preuve_a_verifier(self):
        cid = self.concours()
        pid = assistant.enregistrer(self.depot, cid, {"participation": True, "confirmation": None})
        self.assertEqual(self.depot.participation(pid)["statut"], "a_verifier")

    def test_profil_jamais_en_ligne_de_commande(self):
        with mock.patch.object(assistant.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=b'{"participation": false}\n', stderr=b"")
            assistant.ouvrir_fenetre({"url": "https://exemple.be", "profil": PROFIL})
        self.assertNotIn("zoe@exemple.be", " ".join(run.call_args.args[0]))


if __name__ == "__main__":
    unittest.main()
