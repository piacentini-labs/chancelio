"""Outils communs aux tests : base isolée et petit serveur HTTP local."""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

# Dossier temporaire pour toute la session de tests (y compris le journal technique,
# configuré à l'import des modules) : les vraies données ne sont jamais touchées.
_SESSION = tempfile.mkdtemp(prefix="concours_tests_session_")
os.environ["CONCOURS_HOME"] = _SESSION


class TestAvecBase(unittest.TestCase):
    """Chaque test travaille dans un dossier de données temporaire (jamais les vraies données)."""

    def setUp(self):
        self.dossier = tempfile.mkdtemp(prefix="concours_test_")
        self._ancien = os.environ.get("CONCOURS_HOME")
        os.environ["CONCOURS_HOME"] = self.dossier
        from concours.db import Base
        from concours.depot import Depot
        self.base = Base()
        self.depot = Depot(self.base)

    def tearDown(self):
        try:
            self.base.fermer()
        finally:
            if self._ancien is None:
                os.environ.pop("CONCOURS_HOME", None)
            else:
                os.environ["CONCOURS_HOME"] = self._ancien
            shutil.rmtree(self.dossier, ignore_errors=True)

    def rouvrir(self):
        """Simule un redémarrage de l'application."""
        from concours.db import Base
        from concours.depot import Depot
        self.base.fermer()
        self.base = Base()
        self.depot = Depot(self.base)
        return self.depot

    def concours(self, **kw):
        donnees = {"url": "https://exemple.be/concours/1", "titre": "Gagnez une PS5", "lot_description": "une PS5",
                   "lot_type": "jeux video", "valeur_estimee": 549, "gratuit": "oui", "eligible_belgique": "oui"}
        donnees.update(kw)
        cid, cree = self.depot.ajouter_concours(donnees)
        return cid

    def rendre_automatisable(self, cid, consentement=True):
        self.depot.enregistrer_conditions(cid, {"verifie_par_utilisateur": 1, "automatisation": "autorisee",
                                                "methode_autorisee": "formulaire_http", "consentement_requis": 1,
                                                "consentement_donne": int(consentement)})


class ServeurLocal:
    """Serveur HTTP local : routes = {(méthode, chemin): fonction(handler) -> (code, type, corps, entêtes)}."""

    def __init__(self):
        self.routes = {}
        self.requetes = []
        serveur = self

        class Gestionnaire(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _traiter(self, methode):
                longueur = int(self.headers.get("Content-Length") or 0)
                corps = self.rfile.read(longueur).decode("utf-8") if longueur else ""
                chemin = self.path.split("?")[0]
                serveur.requetes.append((methode, self.path, corps))
                route = serveur.routes.get((methode, chemin))
                if route is None:
                    code, typ, contenu, entetes = 404, "text/html", "<h1>Introuvable</h1>", {}
                else:
                    code, typ, contenu, entetes = route(self, corps)
                donnees = contenu.encode("utf-8") if isinstance(contenu, str) else contenu
                self.send_response(code)
                self.send_header("Content-Type", typ)
                self.send_header("Content-Length", str(len(donnees)))
                for k, v in entetes.items():
                    self.send_header(k, v)
                try:
                    self.end_headers()
                    self.wfile.write(donnees)
                except ConnectionError:
                    pass  # le client a abandonné (test de délai dépassé)

            def do_GET(self):
                self._traiter("GET")

            def do_POST(self):
                self._traiter("POST")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
        self.port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.fil = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.fil.start()

    def page(self, chemin, contenu, code=200, typ="text/html; charset=utf-8", methode="GET", entetes=None):
        self.routes[(methode, chemin)] = lambda h, corps: (code, typ, contenu, entetes or {})

    def arreter(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def requetes_vers(self, chemin, methode=None):
        return [r for r in self.requetes if r[1].split("?")[0] == chemin and (methode is None or r[0] == methode)]
