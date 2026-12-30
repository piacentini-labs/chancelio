"""Client HTTP prudent : robots.txt respecté, limites de débit par site,
délais entre requêtes, erreurs classées, arrêt d'urgence, aucun contournement.
"""
from __future__ import annotations

import gzip
import http.client
import http.cookiejar
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from collections import defaultdict, deque
from dataclasses import dataclass

from . import USER_AGENT, journal
from .outils import domaine, valider_url

log = journal.logger("reseau")

TAILLE_MAX = 3 * 1024 * 1024
DELAI_EXPIRATION = 20


class ErreurReseau(Exception):
    """Erreur réseau générique (message lisible par l'utilisateur)."""
    code = "reseau"


class ErreurConnexion(ErreurReseau):
    code = "connexion"


class PageIntrouvable(ErreurReseau):
    code = "introuvable"


class AccesRefuse(ErreurReseau):
    code = "refuse"


class TropDeRequetes(ErreurReseau):
    code = "limite_site"


class ErreurServeur(ErreurReseau):
    code = "serveur"


class RobotsInterdit(ErreurReseau):
    url_finale: str | None = None  # adresse atteinte par redirection, si c'est elle qui refuse
    code = "robots"


class ReponseInvalide(ErreurReseau):
    code = "invalide"


class QuotaLocalAtteint(ErreurReseau):
    code = "quota_local"


class ArretDemande(ErreurReseau):
    code = "arret"


@dataclass
class Reponse:
    url: str
    url_finale: str
    statut: int
    type_contenu: str
    contenu: bytes

    @property
    def texte(self) -> str:
        charset = None
        m = re.search(r"charset=([\w-]+)", self.type_contenu or "", re.I)
        if m:
            charset = m.group(1)
        else:
            m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", self.contenu[:3000], re.I)
            if m:
                charset = m.group(1).decode("ascii", "ignore")
        for enc in (charset, "utf-8", "cp1252"):
            if not enc:
                continue
            try:
                return self.contenu.decode(enc)
            except (LookupError, UnicodeDecodeError):
                continue
        return self.contenu.decode("utf-8", "replace")



class ClientHTTP:
    def __init__(self, depot=None, delai_min_s: float | None = None, max_par_heure: int | None = None,
                 arret=None, respecter_robots: bool = True, delai_expiration: float = DELAI_EXPIRATION,
                 essais: int = 2):
        self.depot = depot
        self.arret = arret or (depot.arret if depot else None)
        self._delai_min = delai_min_s
        self._max_heure = max_par_heure
        self.respecter_robots = respecter_robots
        self.delai_expiration = delai_expiration
        self.essais = essais
        self.pause_essai = 2.0  # secondes, multipliées par le numéro d'essai
        self._verrou = threading.Lock()
        self._dernier: dict[str, float] = {}
        self._historique: dict[str, deque] = defaultdict(deque)
        self._pause_site: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.cookies = http.cookiejar.CookieJar()  # en mémoire uniquement, jamais enregistré
        self._ouvreur = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        self.nb_requetes = 0

    # ---------------------------------------------------------- paramètres
    @property
    def delai_min(self) -> float:
        if self._delai_min is not None:
            return self._delai_min
        return float(self.depot.parametre_int("delai_min_par_site_s", 5)) if self.depot else 5.0

    @property
    def max_par_heure(self) -> int:
        if self._max_heure is not None:
            return self._max_heure
        return self.depot.parametre_int("max_requetes_par_site_heure", 60) if self.depot else 60

    def _verifier_arret(self):
        if self.arret is not None and self.arret.actif:
            raise ArretDemande("Arrêt d'urgence actif : requête annulée.")

    def _attendre(self, secondes: float):
        if secondes <= 0:
            return
        if self.arret is not None:
            if self.arret.attendre(secondes):
                raise ArretDemande("Arrêt d'urgence déclenché pendant l'attente.")
        else:
            time.sleep(secondes)

    def _cle_site(self, url: str) -> str:
        p = urllib.parse.urlsplit(url)
        return f"{domaine(url)}:{p.port or ''}"

    def _respecter_debit(self, url: str):
        site = self._cle_site(url)
        with self._verrou:
            fin_pause = self._pause_site.get(site, 0)
            if fin_pause > time.monotonic():
                raise TropDeRequetes(f"Le site {domaine(url)} a demandé de ralentir : nouvelle tentative plus tard.")
            hist = self._historique[site]
            limite = time.monotonic() - 3600
            while hist and hist[0] < limite:
                hist.popleft()
            if len(hist) >= self.max_par_heure:
                raise QuotaLocalAtteint(f"Limite de {self.max_par_heure} requêtes/heure atteinte pour {domaine(url)}.")
            attente = self._dernier.get(site, 0) + self.delai_min - time.monotonic()
        self._attendre(attente)
        with self._verrou:
            self._dernier[site] = time.monotonic()
            self._historique[site].append(time.monotonic())
            self.nb_requetes += 1

    # -------------------------------------------------------------- robots
    def autorise_par_robots(self, url: str) -> bool:
        if not self.respecter_robots:
            return True
        p = urllib.parse.urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        with self._verrou:
            connu = base in self._robots
            rp = self._robots.get(base)
        if not connu:
            rp = urllib.robotparser.RobotFileParser()
            try:
                rep = self._brut("GET", base + "/robots.txt", None, compter=True, verifier_robots=False)
                rp.parse(rep.texte.splitlines())
            except (PageIntrouvable, ErreurServeur):
                rp = None  # pas de robots.txt : pas de restriction déclarée
            except AccesRefuse:
                rp = urllib.robotparser.RobotFileParser()
                rp.disallow_all = True
            except ReponseInvalide:
                rp = None
            with self._verrou:
                self._robots[base] = rp
        if rp is None:
            return True
        return rp.can_fetch(USER_AGENT, url)

    # ------------------------------------------------------------- requêtes
    def get(self, url: str, accepter=("html", "xml", "text", "rss", "atom", "json")) -> Reponse:
        return self._requete("GET", url, None, accepter, reessayer=True)

    def post(self, url: str, donnees: dict | list) -> Reponse:
        # Jamais de nouvel essai automatique sur un POST : éviter toute double soumission.
        return self._requete("POST", url, donnees, ("html", "xml", "text", "json"), reessayer=False)

    def get_avec_params(self, url: str, donnees) -> Reponse:
        sep = "&" if "?" in url else "?"
        return self._requete("GET", url + sep + urllib.parse.urlencode(donnees), None,
                             ("html", "xml", "text", "json"), reessayer=False)

    def _requete(self, methode, url, donnees, accepter, reessayer) -> Reponse:
        url = valider_url(url)
        self._verifier_arret()
        if not self.autorise_par_robots(url):
            raise RobotsInterdit(f"Le fichier robots.txt de {domaine(url)} interdit l'accès automatisé à cette page.")
        essais = self.essais + 1 if reessayer else 1
        derniere = None
        for i in range(essais):
            self._verifier_arret()
            try:
                rep = self._brut(methode, url, donnees, compter=True, verifier_robots=True)
                type_c = rep.type_contenu.lower()
                if accepter and type_c and not any(a in type_c for a in accepter):
                    raise ReponseInvalide(f"Type de contenu inattendu ({type_c.split(';')[0]}).")
                # une redirection peut mener à un autre site, qui a ses propres règles
                if domaine(rep.url_finale) != domaine(url) and not self.autorise_par_robots(rep.url_finale):
                    refus = RobotsInterdit(f"Le fichier robots.txt de {domaine(rep.url_finale)} interdit l'accès automatisé à cette page.")
                    refus.url_finale = rep.url_finale
                    raise refus
                return rep
            except (ErreurConnexion, ErreurServeur) as e:
                derniere = e
                if i + 1 < essais:
                    log.warning("Essai %s échoué pour %s : %s", i + 1, domaine(url), e)
                    self._attendre(self.pause_essai * (i + 1))
        raise derniere

    def _brut(self, methode, url, donnees, compter=True, verifier_robots=True) -> Reponse:
        if compter:
            self._respecter_debit(url)
        corps = None
        entetes = {"User-Agent": USER_AGENT, "Accept-Language": "fr-BE,fr;q=0.9",
                   "Accept": "text/html,application/xhtml+xml,application/xml,application/rss+xml;q=0.9,*/*;q=0.5",
                   "Accept-Encoding": "gzip, deflate"}
        if donnees is not None:
            corps = urllib.parse.urlencode(donnees).encode("utf-8")
            entetes["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=corps, headers=entetes, method=methode)
        try:
            with self._ouvreur.open(req, timeout=self.delai_expiration) as r:
                contenu = r.read(TAILLE_MAX + 1)
                if len(contenu) > TAILLE_MAX:
                    raise ReponseInvalide("Page trop volumineuse (plus de 3 Mo).")
                contenu = _decompresser(contenu, r.headers.get("Content-Encoding", ""))
                return Reponse(url=url, url_finale=r.geturl(), statut=r.status,
                               type_contenu=r.headers.get("Content-Type", ""), contenu=contenu)
        except urllib.error.HTTPError as e:
            site = domaine(url)
            if e.code in (404, 410):
                raise PageIntrouvable(f"Page introuvable (HTTP {e.code}) sur {site}.") from None
            if e.code in (401, 403, 451):
                raise AccesRefuse(f"Accès refusé par {site} (HTTP {e.code}). Aucune tentative de contournement.") from None
            if e.code == 429:
                attente = _retry_after(e.headers.get("Retry-After"))
                with self._verrou:
                    self._pause_site[self._cle_site(url)] = time.monotonic() + attente
                raise TropDeRequetes(f"{site} limite les requêtes (HTTP 429) : pause de {int(attente)} s pour ce site.") from None
            if 500 <= e.code < 600:
                raise ErreurServeur(f"Erreur du serveur {site} (HTTP {e.code}).") from None
            raise ReponseInvalide(f"Réponse inattendue de {site} (HTTP {e.code}).") from None
        except urllib.error.URLError as e:
            raison = e.reason
            if isinstance(raison, socket.gaierror):
                raise ErreurConnexion(f"Site introuvable ou connexion Internet absente ({domaine(url)}).") from None
            if isinstance(raison, (socket.timeout, TimeoutError)):
                raise ErreurConnexion(f"Délai dépassé pour {domaine(url)}.") from None
            if isinstance(raison, ssl.SSLError):
                raise ErreurConnexion(f"Connexion sécurisée impossible avec {domaine(url)} (certificat).") from None
            raise ErreurConnexion(f"Connexion impossible à {domaine(url)} : {raison}") from None
        except (socket.timeout, TimeoutError):
            raise ErreurConnexion(f"Délai dépassé pour {domaine(url)}.") from None
        except (ConnectionError, OSError) as e:
            if isinstance(e, ErreurReseau):
                raise
            raise ErreurConnexion(f"Connexion interrompue avec {domaine(url)} : {e}") from None
        except (http.client.HTTPException, ValueError) as e:
            raise ReponseInvalide(f"Réponse illisible de {domaine(url)} : {e}") from None



def _decompresser(contenu: bytes, encodage: str) -> bytes:
    enc = (encodage or "").lower()
    try:
        if "gzip" in enc:
            return gzip.decompress(contenu)
        if "deflate" in enc:
            try:
                return zlib.decompress(contenu)
            except zlib.error:
                return zlib.decompress(contenu, -zlib.MAX_WBITS)
    except (OSError, zlib.error) as e:
        raise ReponseInvalide(f"Contenu compressé illisible : {e}") from None
    return contenu


def _retry_after(valeur) -> float:
    try:
        return max(30.0, min(3600.0, float(valeur)))
    except (TypeError, ValueError):
        return 600.0
