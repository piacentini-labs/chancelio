"""Connexion à un compte Google pour LIRE les e-mails des concours.

- La connexion se fait dans le navigateur habituel : Chancelio ne voit jamais le mot de passe.
- Un seul droit est demandé : lecture seule des messages Gmail.
- PKCE, valeur « state » et retour sur 127.0.0.1 (port choisi au hasard).
- L'accès (identifiant de l'application et jetons) est gardé dans le coffre chiffré.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import USER_AGENT, journal
from .coffre import CoffreSecrets
from .depot import Depot, ErreurMetier

log = journal.logger("comptes")

AUTORISATION = "https://accounts.google.com/o/oauth2/v2/auth"
JETON = "https://oauth2.googleapis.com/token"
REVOCATION = "https://oauth2.googleapis.com/revoke"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
PORTEE = "https://www.googleapis.com/auth/gmail.readonly"
TAILLE_MAX = 8_000_000


class ErreurCompte(ErreurMetier):
    pass


class Reconnexion(ErreurCompte):
    """L'accès a expiré ou a été retiré : l'utilisateur doit se reconnecter."""


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # un jeton ne suit jamais une redirection


_ouvreur = urllib.request.build_opener(_SansRedirection())


def appeler(url: str, donnees: dict | None = None, jeton: str | None = None, delai: float = 25) -> dict:
    entetes = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    corps = urllib.parse.urlencode(donnees).encode("ascii") if donnees is not None else None
    try:
        with _ouvreur.open(urllib.request.Request(url, data=corps, headers=entetes), timeout=delai) as r:
            brut = r.read(TAILLE_MAX + 1)
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read(20_000).decode("utf-8", "replace"))
        except ValueError:
            detail = {}
        code = detail.get("error")
        raison = code if isinstance(code, str) else (code or {}).get("message", "")
        if code == "invalid_grant" or e.code == 401:
            raise Reconnexion("L'accès Google a expiré ou a été retiré. Reconnecte ton compte.") from e
        if e.code == 429 or e.code >= 500:
            raise ErreurCompte("Google est momentanément indisponible. Réessaie plus tard.") from e
        raise ErreurCompte(f"Google a refusé la demande ({e.code}) : {str(raison)[:300]}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ErreurCompte("Connexion à Google impossible. Vérifie ta connexion Internet.") from e
    if len(brut) > TAILLE_MAX:
        raise ErreurCompte("Réponse de Google trop volumineuse.")
    try:
        return json.loads(brut.decode("utf-8")) if brut.strip() else {}
    except ValueError as e:
        raise ErreurCompte("Réponse de Google illisible.") from e


def _b64(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode("ascii")


class CompteGoogle:
    CLE_APPLICATION = "google_application"
    CLE_JETONS = "google_jetons"
    _verrou = threading.Lock()

    def __init__(self, depot: Depot):
        self.depot = depot
        self.coffre = CoffreSecrets(depot.base)

    # ------------------------------------------------------------- état
    def _enregistre(self, cle: str) -> bool:
        return self.depot.base.un("SELECT 1 FROM secrets WHERE cle=?", (cle,)) is not None

    @property
    def configure(self) -> bool:
        return self._enregistre(self.CLE_APPLICATION)

    @property
    def connecte(self) -> bool:
        return self._enregistre(self.CLE_JETONS)

    def adresse(self) -> str:
        return (self.coffre.lire(self.CLE_JETONS) or {}).get("adresse", "")

    # ---------------------------------------------------- configuration
    def importer_application(self, fichier: str | Path) -> None:
        """Lit le fichier JSON téléchargé depuis Google Cloud (application de type « Desktop »)."""
        try:
            chemin = Path(fichier)
            if chemin.stat().st_size > 20_000:
                raise ValueError
            contenu = json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ErreurCompte("Ce fichier n'est pas un fichier d'accès Google lisible.") from e
        if isinstance(contenu, dict) and "web" in contenu:
            raise ErreurCompte("Cet accès est de type « Web ». Crée un accès de type « Application de bureau ».")
        a = contenu.get("installed") if isinstance(contenu, dict) else None
        if not isinstance(a, dict) or not str(a.get("client_id", "")).endswith(".apps.googleusercontent.com"):
            raise ErreurCompte("Ce fichier ne contient pas d'accès Google de type « Application de bureau ».")
        # Seuls l'identifiant et son code sont repris : les adresses de connexion sont celles de Chancelio.
        self.coffre.definir(self.CLE_APPLICATION, {"id": a["client_id"], "code": a.get("client_secret", "")})
        journal.enregistrer_valeurs_sensibles([a.get("client_secret")])
        self.coffre.supprimer(self.CLE_JETONS)

    def _application(self) -> dict:
        a = self.coffre.lire(self.CLE_APPLICATION)
        if not a:
            raise ErreurCompte("Choisis d'abord le fichier d'accès téléchargé chez Google.")
        return a

    # --------------------------------------------------------- connexion
    def connecter(self, ouvrir=webbrowser.open, annuler: threading.Event | None = None, delai: float = 300) -> str:
        """Ouvre le navigateur, attend l'accord et retourne l'adresse connectée."""
        self.depot.arret.verifier()
        application = self._application()
        verificateur, etat = _b64(secrets.token_bytes(48)), _b64(secrets.token_bytes(24))
        recu: dict = {}

        class Retour(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *a):
                pass  # l'adresse contient le code d'accès : jamais journalisée

            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
                valable = url.path == "/" and hmac.compare_digest(q.get("state", "").encode(), etat.encode()) and (
                    "code" in q or "error" in q)
                if valable and not recu:
                    recu.update(q)
                texte = ("Connexion refusée." if "error" in q else "Connexion reçue. Tu peux fermer cette page et revenir "
                         "dans Chancelio.") if valable else "Demande non reconnue."
                page = ("<!doctype html><html lang='fr'><meta charset='utf-8'><title>Chancelio</title>"
                        f"<body style='font:18px sans-serif;margin:15vh auto;max-width:32em'><h1>Chancelio</h1>"
                        f"<p>{html.escape(texte)}</p>").encode("utf-8")
                self.send_response(200 if valable else 400)
                for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(page))),
                             ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer")):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(page)

        with HTTPServer(("127.0.0.1", 0), Retour) as serveur:
            serveur.timeout = 0.4
            retour = f"http://127.0.0.1:{serveur.server_address[1]}/"
            ouvrir(AUTORISATION + "?" + urllib.parse.urlencode({
                "client_id": application["id"], "redirect_uri": retour, "response_type": "code", "scope": PORTEE,
                "code_challenge": _b64(hashlib.sha256(verificateur.encode("ascii")).digest()), "code_challenge_method": "S256",
                "state": etat, "access_type": "offline", "prompt": "consent"}))
            fin = time.monotonic() + delai
            while not recu:
                self.depot.arret.verifier()
                if annuler is not None and annuler.is_set():
                    raise ErreurCompte("Connexion annulée.")
                if time.monotonic() > fin:
                    raise ErreurCompte("Aucune réponse reçue de Google. Recommence la connexion.")
                serveur.handle_request()
        if "error" in recu:
            raise ErreurCompte("Tu as refusé l'accès, ou Google l'a bloqué. Rien n'a été enregistré.")
        r = appeler(JETON, {"client_id": application["id"], "client_secret": application["code"], "code": recu["code"],
                            "code_verifier": verificateur, "redirect_uri": retour, "grant_type": "authorization_code"})
        if PORTEE not in str(r.get("scope", "")).split():
            self._revoquer(r.get("refresh_token") or r.get("access_token"))
            raise ErreurCompte("La lecture des e-mails n'a pas été cochée chez Google. Recommence et coche cette autorisation.")
        if not r.get("access_token") or not r.get("refresh_token"):
            raise ErreurCompte("Google n'a pas fourni un accès durable. Recommence la connexion.")
        jetons = self._ranger(r, {})
        jetons["adresse"] = appeler(GMAIL + "/profile", jeton=jetons["acces"]).get("emailAddress", "")
        self.coffre.definir(self.CLE_JETONS, jetons)
        self.depot.journaliser("info", "comptes", "Compte Google connecté en lecture seule.")
        return jetons["adresse"]

    @staticmethod
    def _ranger(r: dict, anciens: dict) -> dict:
        jetons = {**anciens, "acces": r["access_token"], "expire": time.time() + int(r.get("expires_in", 3600)),
                  "renouvellement": r.get("refresh_token") or anciens.get("renouvellement")}
        journal.enregistrer_valeurs_sensibles([jetons["acces"], jetons["renouvellement"]])
        return jetons

    def jeton(self) -> str:
        """Jeton d'accès valable, renouvelé si nécessaire."""
        with self._verrou:
            j = self.coffre.lire(self.CLE_JETONS)
            if not j:
                raise Reconnexion("Aucun compte Google connecté.")
            journal.enregistrer_valeurs_sensibles([j["acces"], j["renouvellement"]])
            if j["expire"] - time.time() > 60:
                return j["acces"]
            a = self._application()
            r = appeler(JETON, {"client_id": a["id"], "client_secret": a["code"], "refresh_token": j["renouvellement"],
                                "grant_type": "refresh_token"})
            if not r.get("access_token"):
                raise ErreurCompte("Google n'a pas renouvelé l'accès.")
            j = self._ranger(r, j)
            self.coffre.definir(self.CLE_JETONS, j)
            return j["acces"]

    def lire_gmail(self, chemin: str, **parametres) -> dict:
        self.depot.arret.verifier()
        url = f"{GMAIL}/{chemin}" + ("?" + urllib.parse.urlencode(parametres, doseq=True) if parametres else "")
        return appeler(url, jeton=self.jeton())

    # ------------------------------------------------------- déconnexion
    @staticmethod
    def _revoquer(jeton: str | None) -> bool:
        if not jeton:
            return False
        try:
            appeler(REVOCATION, {"token": jeton}, delai=10)
            return True
        except ErreurCompte:
            return False

    def deconnecter(self) -> bool:
        """Efface l'accès de cet ordinateur et demande à Google de l'annuler (True si confirmé)."""
        try:
            jeton = (self.coffre.lire(self.CLE_JETONS) or {}).get("renouvellement")
        except Exception:
            jeton = None  # coffre illisible : l'effacement local reste possible
        annule = self._revoquer(jeton)
        self.coffre.supprimer(self.CLE_JETONS)
        self.depot.journaliser("info", "comptes", "Compte Google déconnecté.")
        return annule
