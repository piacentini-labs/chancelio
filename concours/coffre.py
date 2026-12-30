"""Coffre chiffré : profil du participant et, plus tard, jetons de connexion.

Chaque valeur est chiffrée en AES-256-GCM avec une clé tirée au hasard. Cette clé
n'est jamais écrite telle quelle ; elle est enveloppée par une ou deux protections :

- « systeme » : session Windows (DPAPI) ou trousseau Linux (Secret Service) ;
- « phrase »  : phrase secrète de l'utilisateur (scrypt).

La version portable n'utilise que la phrase, pour rester lisible sur un autre
ordinateur. Une phrase oubliée ne peut pas être retrouvée.
"""
from __future__ import annotations

import base64
import json
import os
import sys

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import chemins
from .outils import maintenant_iso
from .secrets_locaux import ErreurSecret, chiffrer as dpapi_chiffrer, dechiffrer as dpapi_dechiffrer

ENTETE = b"CH1"
LONGUEUR_MINI = 10
_SCRYPT = {"n": 2 ** 16, "r": 8, "p": 1}
_SERVICE = "Chancelio"


class CoffreVerrouille(ErreurSecret):
    """La phrase secrète doit être saisie avant de lire les données."""


class PhraseIncorrecte(ErreurSecret):
    pass


def _sceller(cle: bytes, donnees: bytes, contexte: str) -> bytes:
    nonce = os.urandom(12)
    return ENTETE + nonce + AESGCM(cle).encrypt(nonce, donnees, contexte.encode("utf-8"))


def _desceller(cle: bytes, donnees: bytes, contexte: str) -> bytes:
    try:
        return AESGCM(cle).decrypt(donnees[3:15], donnees[15:], contexte.encode("utf-8"))
    except (InvalidTag, ValueError) as e:
        raise ErreurSecret("Donnée chiffrée altérée ou créée avec une autre clé.") from e


def _cle_de_phrase(phrase: str, sel: bytes, reglages: dict) -> bytes:
    return Scrypt(salt=sel, length=32, **reglages).derive(phrase.encode("utf-8"))


# ------------------------------------------------------- protection du système
def _trousseau():
    """Trousseau Linux réel, ou None (jamais de trousseau de secours en clair)."""
    try:
        import keyring
        t = keyring.get_keyring()
        return keyring if type(t).__module__.startswith(("keyring.backends.SecretService", "keyring.backends.kwallet",
                                                         "keyring.backends.libsecret", "keyring.backends.chainer")) else None
    except Exception:
        return None


def protection_systeme_disponible() -> bool:
    if chemins.est_portable():
        return False
    return sys.platform == "win32" or _trousseau() is not None


def _envelopper_systeme(cle: bytes) -> bytes:
    if sys.platform == "win32":
        return dpapi_chiffrer(cle)
    t = _trousseau()
    if t is None:
        raise ErreurSecret("Aucun trousseau système disponible : choisissez une phrase secrète.")
    nom = os.urandom(8).hex()
    try:
        t.set_password(_SERVICE, nom, base64.b64encode(cle).decode("ascii"))
    except Exception as e:
        raise ErreurSecret(f"Le trousseau système a refusé l'enregistrement : {e}") from e
    return nom.encode("ascii")


def _ouvrir_systeme(enveloppe: bytes) -> bytes:
    if sys.platform == "win32":
        return dpapi_dechiffrer(enveloppe)
    t = _trousseau()
    try:
        valeur = t.get_password(_SERVICE, enveloppe.decode("ascii")) if t else None
    except Exception as e:
        raise ErreurSecret(f"Trousseau système inaccessible : {e}") from e
    if not valeur:
        raise ErreurSecret("Clé absente du trousseau système.")
    return base64.b64decode(valeur)


class CoffreSecrets:
    """Lecture/écriture de valeurs chiffrées dans la table `secrets`.

    La clé déverrouillée est gardée en mémoire sur l'objet Base, le temps de la session.
    """

    def __init__(self, base):
        self.base = base

    # ------------------------------------------------------------- état
    def protections(self) -> set[str]:
        return {r[0] for r in self.base.tous("SELECT mode FROM coffre_cles")}

    def etat(self) -> str:
        """« vide », « ouvert » ou « verrouille »."""
        if self.base.cle_coffre is not None:
            return "ouvert"
        if not self.protections():
            return "vide"
        try:
            self._cle()
            return "ouvert"
        except ErreurSecret:
            return "verrouille"

    def verrouiller(self) -> None:
        self.base.cle_coffre = None

    # -------------------------------------------------------------- clé
    def _cle(self) -> bytes:
        if self.base.cle_coffre is not None:
            return self.base.cle_coffre
        lignes = {r["mode"]: r for r in self.base.tous("SELECT * FROM coffre_cles")}
        if not lignes:
            if not protection_systeme_disponible():
                raise CoffreVerrouille("Choisissez d'abord une phrase secrète pour protéger vos données.")
            cle = os.urandom(32)
            self._ecrire("systeme", _envelopper_systeme(cle))
        elif "systeme" in lignes and not chemins.est_portable():
            try:
                cle = _ouvrir_systeme(bytes(lignes["systeme"]["enveloppe"]))
            except ErreurSecret as e:
                if "phrase" in lignes:
                    raise CoffreVerrouille("Autre ordinateur ou autre compte : saisissez votre phrase secrète.") from e
                raise
        elif "phrase" in lignes:
            raise CoffreVerrouille("Saisissez votre phrase secrète pour ouvrir vos données.")
        else:
            raise ErreurSecret("Ces données sont liées à un autre ordinateur. Ajoutez une phrase secrète sur l'ordinateur "
                               "d'origine, puis refaites la copie.")
        self.base.cle_coffre = cle
        return cle

    def _ecrire(self, mode: str, enveloppe: bytes, sel: bytes | None = None, reglages: dict | None = None):
        self.base.executer(
            "INSERT INTO coffre_cles(mode, enveloppe, sel, reglages, cree_le) VALUES (?,?,?,?,?) "
            "ON CONFLICT(mode) DO UPDATE SET enveloppe=excluded.enveloppe, sel=excluded.sel, "
            "reglages=excluded.reglages, cree_le=excluded.cree_le",
            (mode, enveloppe, sel, json.dumps(reglages) if reglages else None, maintenant_iso()))

    # ----------------------------------------------------------- phrase
    def definir_phrase(self, phrase: str, exiger: bool = False) -> None:
        """Ajoute ou change la phrase. `exiger` : la demander à chaque ouverture."""
        if len(phrase) < LONGUEUR_MINI or not phrase.strip():
            raise ErreurSecret(f"La phrase secrète doit contenir au moins {LONGUEUR_MINI} caractères.")
        protections = self.protections()
        cle = self._cle() if protections or protection_systeme_disponible() else os.urandom(32)
        sel = os.urandom(16)
        self._ecrire("phrase", _sceller(_cle_de_phrase(phrase, sel, _SCRYPT), cle, "phrase"), sel, _SCRYPT)
        self.base.cle_coffre = cle
        if exiger:
            self.base.executer("DELETE FROM coffre_cles WHERE mode='systeme'")
        elif "systeme" not in self.protections() and protection_systeme_disponible():
            self._ecrire("systeme", _envelopper_systeme(cle))

    def deverrouiller(self, phrase: str) -> None:
        r = self.base.un("SELECT * FROM coffre_cles WHERE mode='phrase'")
        if r is None:
            raise ErreurSecret("Aucune phrase secrète n'est définie.")
        try:
            self.base.cle_coffre = _desceller(_cle_de_phrase(phrase, bytes(r["sel"]), json.loads(r["reglages"])),
                                              bytes(r["enveloppe"]), "phrase")
        except ErreurSecret as e:
            raise PhraseIncorrecte("Phrase secrète incorrecte.") from e

    def tout_effacer(self) -> None:
        """Efface les données chiffrées et leurs clés (phrase oubliée, suppression des données)."""
        with self.base.transaction() as c:
            c.execute("DELETE FROM secrets")
            c.execute("DELETE FROM coffre_cles")
        self.base.cle_coffre = None

    # ---------------------------------------------------------- valeurs
    def definir(self, cle: str, valeur) -> None:
        scelle = _sceller(self._cle(), json.dumps(valeur, ensure_ascii=False).encode("utf-8"), cle)
        self.base.executer("INSERT INTO secrets(cle, valeur_chiffree, modifie_le) VALUES (?,?,?) "
                           "ON CONFLICT(cle) DO UPDATE SET valeur_chiffree=excluded.valeur_chiffree, "
                           "modifie_le=excluded.modifie_le", (cle, scelle, maintenant_iso()))

    def lire(self, cle: str, defaut=None):
        r = self.base.un("SELECT valeur_chiffree FROM secrets WHERE cle=?", (cle,))
        if r is None:
            return defaut
        brut = bytes(r[0])
        if brut.startswith(ENTETE):
            return json.loads(_desceller(self._cle(), brut, cle).decode("utf-8"))
        # Valeur de la version 1.0.0 (DPAPI seul) : relue puis rechiffrée si le coffre est ouvert.
        valeur = json.loads(dpapi_dechiffrer(brut).decode("utf-8"))
        try:
            self.definir(cle, valeur)
        except CoffreVerrouille:
            pass
        return valeur

    def supprimer(self, cle: str) -> None:
        self.base.executer("DELETE FROM secrets WHERE cle=?", (cle,))
