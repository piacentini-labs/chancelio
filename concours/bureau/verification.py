"""Autocontrôle d'une version compilée : Chancelio --verifier <rapport.json>

À lancer avec CONCOURS_HOME vers un dossier vide ; refusé si des données existent. Aucun site n'est contacté : la page d'essai est locale.
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PAGE = ('<!doctype html><meta charset="utf-8"><title>Essai</title><form><label for="a">Prénom</label><input id="a" name="a">'
        '<label for="b">E-mail</label><input id="b" type="email" name="b"></form>').encode()


class _Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_):
        pass


def verifier(rapport: str) -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from .. import VERSION, assistant, chemins, pdf  # noqa: F401 (la lecture des PDF doit s'importer)
    from ..coffre import CoffreSecrets, protection_systeme_disponible
    from ..db import Base
    from ..depot import Depot
    from .application import Application
    from .pages import PAGES
    r: dict = {"version": VERSION, "compile": chemins.COMPILE, "portable": chemins.est_portable(), "donnees": str(chemins.dossier_donnees()),
               "protection_systeme": protection_systeme_disponible()}
    code = 1
    if chemins.chemin_base().exists():  # jamais sur de vraies données : l'essai y poserait sa propre phrase secrète
        r["erreur"] = "Ce dossier contient déjà des données : indique un dossier vide avec CONCOURS_HOME."
        Path(rapport).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        return code
    try:
        import pypdf
        r["pypdf"] = pypdf.__version__
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DisableShaderDiskCache)
        app = QApplication(sys.argv)
        depot = Depot()
        r["sources"] = len(depot.sources())
        coffre = CoffreSecrets(depot.base)
        coffre.definir_phrase("phrase d'essai assez longue", True)
        coffre.definir("essai", "secret")
        relu = CoffreSecrets(Base(chemins.chemin_base()))
        relu.deverrouiller("phrase d'essai assez longue")
        r["coffre"] = relu.lire("essai") == "secret"
        relu.base.fermer()
        coffre.supprimer("essai")
        f = Application(depot)
        f.show()
        for cle, _nom, _classe in PAGES:
            f.aller(cle)
            f.pages[cle].rafraichir()
            app.processEvents()
        r["rubriques"], r["plateforme"] = len(f.pages), app.platformName()
        r["ressources"] = all((chemins.RACINE_PROJET / x).is_file() for x in (
            "docs/INSTALLATION_ET_UTILISATION.md", "docs/CONNEXION_GOOGLE.md", "docs/IA_FACULTATIVE.md", "licences/LGPL-3.0.txt", "licences/GPL-3.0.txt",
            "licences/MENTIONS.txt"))
        r["navigateur_utilisable"] = assistant.protection_navigateur()
        srv = HTTPServer(("127.0.0.1", 0), _Page)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        r["champs_remplis"] = assistant.ouvrir_fenetre({
            "url": f"http://127.0.0.1:{srv.server_port}/", "titre": "Essai", "profil": {"prenom": "Zoé", "nom": "Essai", "email": "zoe@exemple.be"},
            "verifier": True}).get("remplis")
        srv.shutdown()
        f.quitter()
        r["reussi"] = bool(r["coffre"] and r["ressources"] and r["sources"] and r["rubriques"] == 9 and r["champs_remplis"] == 2)
        code = 0 if r["reussi"] else 1
    except Exception as e:
        r["erreur"] = f"{type(e).__name__} : {e}"
    Path(rapport).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return code
