"""Chiffrement local des données sensibles par Windows DPAPI (CryptProtectData).

Les valeurs sont liées au compte Windows de l'utilisateur : la base copiée sur
un autre ordinateur ou un autre compte ne permet pas de les relire.
Aucune bibliothèque externe n'est nécessaire (ctypes + crypt32.dll du système).
"""
from __future__ import annotations

import ctypes
import json
import sys
from ctypes import wintypes

from .outils import maintenant_iso

_ENTROPIE = b"ConcoursAutomatises-v1"


class ErreurSecret(Exception):
    pass


if sys.platform == "win32":
    class _BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_BLOB),
                                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_BLOB)]
    _crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_BLOB), ctypes.c_void_p, ctypes.POINTER(_BLOB),
                                            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_BLOB)]
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    def _blob(donnees: bytes):
        tampon = ctypes.create_string_buffer(donnees, len(donnees))
        return _BLOB(len(donnees), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char))), tampon

    def chiffrer(donnees: bytes) -> bytes:
        entree, _t1 = _blob(donnees)
        entropie, _t2 = _blob(_ENTROPIE)
        sortie = _BLOB()
        if not _crypt32.CryptProtectData(ctypes.byref(entree), "ConcoursAutomatises", ctypes.byref(entropie),
                                         None, None, 0x01, ctypes.byref(sortie)):
            raise ErreurSecret(f"Chiffrement DPAPI impossible (code {ctypes.get_last_error()})")
        try:
            return ctypes.string_at(sortie.pbData, sortie.cbData)
        finally:
            _kernel32.LocalFree(sortie.pbData)

    def dechiffrer(donnees: bytes) -> bytes:
        entree, _t1 = _blob(donnees)
        entropie, _t2 = _blob(_ENTROPIE)
        sortie = _BLOB()
        if not _crypt32.CryptUnprotectData(ctypes.byref(entree), None, ctypes.byref(entropie),
                                           None, None, 0x01, ctypes.byref(sortie)):
            raise ErreurSecret("Déchiffrement impossible : donnée créée sur un autre compte Windows ou altérée.")
        try:
            return ctypes.string_at(sortie.pbData, sortie.cbData)
        finally:
            _kernel32.LocalFree(sortie.pbData)
else:  # pragma: no cover - l'application cible Windows
    def chiffrer(donnees: bytes) -> bytes:
        raise ErreurSecret("Le stockage chiffré nécessite Windows (DPAPI).")

    def dechiffrer(donnees: bytes) -> bytes:
        raise ErreurSecret("Le stockage chiffré nécessite Windows (DPAPI).")


class CoffreSecrets:
    """Lecture/écriture de valeurs chiffrées dans la table `secrets`."""

    def __init__(self, base):
        self.base = base

    def definir(self, cle: str, valeur) -> None:
        brut = json.dumps(valeur, ensure_ascii=False).encode("utf-8")
        with self.base.transaction() as c:
            c.execute("INSERT INTO secrets(cle, valeur_chiffree, modifie_le) VALUES (?,?,?) "
                      "ON CONFLICT(cle) DO UPDATE SET valeur_chiffree=excluded.valeur_chiffree, modifie_le=excluded.modifie_le",
                      (cle, chiffrer(brut), maintenant_iso()))

    def lire(self, cle: str, defaut=None):
        r = self.base.un("SELECT valeur_chiffree FROM secrets WHERE cle=?", (cle,))
        if r is None:
            return defaut
        return json.loads(dechiffrer(bytes(r[0])).decode("utf-8"))

    def supprimer(self, cle: str) -> None:
        with self.base.transaction() as c:
            c.execute("DELETE FROM secrets WHERE cle=?", (cle,))
