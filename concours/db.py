"""Base SQLite : connexion, schéma, migrations, sauvegarde et restauration."""
from __future__ import annotations

import shutil
import sqlite3
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from . import chemins
from .outils import maintenant_iso

SCHEMA_V1 = r"""
CREATE TABLE IF NOT EXISTS parametres (
    cle         TEXT PRIMARY KEY,
    valeur      TEXT NOT NULL,
    modifie_le  TEXT NOT NULL
);

-- Valeurs sensibles (profil, éventuels jetons) chiffrées par Windows DPAPI.
CREATE TABLE IF NOT EXISTS secrets (
    cle              TEXT PRIMARY KEY,
    valeur_chiffree  BLOB NOT NULL,
    modifie_le       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id                     INTEGER PRIMARY KEY,
    nom                    TEXT NOT NULL UNIQUE,
    type                   TEXT NOT NULL CHECK (type IN ('rss','page','manuel','import')),
    url                    TEXT,
    motif_liens            TEXT,
    analyser_pages         INTEGER NOT NULL DEFAULT 1 CHECK (analyser_pages IN (0,1)),
    actif                  INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0,1)),
    fiabilite              INTEGER NOT NULL DEFAULT 50 CHECK (fiabilite BETWEEN 0 AND 100),
    description            TEXT,
    derniere_execution     TEXT,
    dernier_statut         TEXT,
    derniere_erreur        TEXT,
    nb_echecs_consecutifs  INTEGER NOT NULL DEFAULT 0,
    cree_le                TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organisateurs (
    id         INTEGER PRIMARY KEY,
    nom        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    site       TEXT,
    fiabilite  INTEGER NOT NULL DEFAULT 50 CHECK (fiabilite BETWEEN 0 AND 100),
    notes      TEXT,
    cree_le    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS concours (
    id                            INTEGER PRIMARY KEY,
    titre                         TEXT NOT NULL CHECK (length(trim(titre)) > 0),
    organisateur_id               INTEGER REFERENCES organisateurs(id) ON DELETE SET NULL,
    url                           TEXT NOT NULL,
    url_normalisee                TEXT NOT NULL UNIQUE,
    url_participation             TEXT,
    source_id                     INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    decouvert_le                  TEXT NOT NULL,
    mis_a_jour_le                 TEXT NOT NULL,
    derniere_verification         TEXT,
    date_limite                   TEXT CHECK (date_limite IS NULL OR date_limite GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    date_resultats                TEXT CHECK (date_resultats IS NULL OR date_resultats GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    lot_description               TEXT,
    lot_type                      TEXT NOT NULL DEFAULT 'autre',
    valeur_estimee                REAL CHECK (valeur_estimee IS NULL OR valeur_estimee >= 0),
    valeur_verifiable             INTEGER NOT NULL DEFAULT 0 CHECK (valeur_verifiable IN (0,1)),
    nb_lots                       INTEGER CHECK (nb_lots IS NULL OR nb_lots >= 0),
    nb_participants_connu         INTEGER CHECK (nb_participants_connu IS NULL OR nb_participants_connu >= 0),
    gratuit                       TEXT NOT NULL DEFAULT 'inconnu' CHECK (gratuit IN ('oui','non','inconnu')),
    eligible_belgique             TEXT NOT NULL DEFAULT 'inconnu' CHECK (eligible_belgique IN ('oui','non','inconnu')),
    mode_participation            TEXT NOT NULL DEFAULT 'inconnu',
    categorie                     TEXT NOT NULL DEFAULT 'a_verifier' CHECK (categorie IN ('automatisable','manuel','a_verifier')),
    statut                        TEXT NOT NULL DEFAULT 'actif' CHECK (statut IN ('actif','expire','termine','inaccessible','non_eligible')),
    vu                            INTEGER NOT NULL DEFAULT 0 CHECK (vu IN (0,1)),
    duree_estimee_min             INTEGER CHECK (duree_estimee_min IS NULL OR duree_estimee_min >= 0),
    nb_participations_autorisees  INTEGER NOT NULL DEFAULT 1 CHECK (nb_participations_autorisees >= 1),
    periode_participation         TEXT NOT NULL DEFAULT 'total' CHECK (periode_participation IN ('total','jour','semaine')),
    motif_confirmation            TEXT,
    score                         REAL NOT NULL DEFAULT 0,
    score_detail                  TEXT,
    nb_echecs_acces               INTEGER NOT NULL DEFAULT 0,
    derniere_erreur               TEXT,
    notes                         TEXT,
    supprime_le                   TEXT
);

CREATE TABLE IF NOT EXISTS conditions (
    id                       INTEGER PRIMARY KEY,
    concours_id              INTEGER NOT NULL UNIQUE REFERENCES concours(id) ON DELETE CASCADE,
    texte                    TEXT,
    url_reglement            TEXT,
    empreinte                TEXT,
    analyse_le               TEXT,
    automatisation           TEXT NOT NULL DEFAULT 'inconnue' CHECK (automatisation IN ('autorisee','interdite','ambigue','inconnue')),
    methode_autorisee        TEXT,
    verifie_par_utilisateur  INTEGER NOT NULL DEFAULT 0 CHECK (verifie_par_utilisateur IN (0,1)),
    verifie_le               TEXT,
    achat_obligatoire        INTEGER NOT NULL DEFAULT 0,
    consentement_requis      INTEGER NOT NULL DEFAULT 0,
    consentement_donne       INTEGER NOT NULL DEFAULT 0,
    captcha                  INTEGER NOT NULL DEFAULT 0,
    question_creative        INTEGER NOT NULL DEFAULT 0,
    question_subsidiaire     INTEGER NOT NULL DEFAULT 0,
    question_culture         INTEGER NOT NULL DEFAULT 0,
    reseau_social            INTEGER NOT NULL DEFAULT 0,
    robots_interdit          INTEGER NOT NULL DEFAULT 0,
    compte_requis            INTEGER NOT NULL DEFAULT 0,
    age_minimum              INTEGER,
    pays_mentionnes          TEXT,
    extraits                 TEXT,
    motifs_supplementaires   TEXT
);

CREATE TABLE IF NOT EXISTS participations (
    id                      INTEGER PRIMARY KEY,
    concours_id             INTEGER NOT NULL REFERENCES concours(id) ON DELETE RESTRICT,
    horodatage              TEXT NOT NULL,
    methode                 TEXT NOT NULL CHECK (methode IN ('manuelle','automatique')),
    statut                  TEXT NOT NULL CHECK (statut IN ('en_attente','confirmee','gagnee','perdue','annulee','a_verifier','echec')),
    confirmation_recue      INTEGER NOT NULL DEFAULT 0 CHECK (confirmation_recue IN (0,1)),
    reference_confirmation  TEXT,
    preuve                  TEXT,
    periode_cle             TEXT NOT NULL,
    numero                  INTEGER NOT NULL CHECK (numero >= 1),
    date_resultats_prevue   TEXT,
    notes                   TEXT,
    empreinte_soumission    TEXT,
    modifie_le              TEXT NOT NULL,
    UNIQUE (concours_id, periode_cle, numero)
);

CREATE TABLE IF NOT EXISTS taches_manuelles (
    id           INTEGER PRIMARY KEY,
    concours_id  INTEGER NOT NULL REFERENCES concours(id) ON DELETE CASCADE,
    motif        TEXT NOT NULL,
    codes_motif  TEXT NOT NULL,
    etapes       TEXT NOT NULL,
    notes        TEXT,
    priorite     INTEGER NOT NULL DEFAULT 2 CHECK (priorite BETWEEN 1 AND 3),
    statut       TEXT NOT NULL DEFAULT 'a_faire' CHECK (statut IN ('a_faire','traitee','expiree')),
    cree_le      TEXT NOT NULL,
    modifie_le   TEXT NOT NULL,
    traitee_le   TEXT
);

CREATE TABLE IF NOT EXISTS resultats (
    id                INTEGER PRIMARY KEY,
    participation_id  INTEGER NOT NULL UNIQUE REFERENCES participations(id) ON DELETE CASCADE,
    concours_id       INTEGER NOT NULL REFERENCES concours(id) ON DELETE CASCADE,
    resultat          TEXT NOT NULL CHECK (resultat IN ('gagne','perdu')),
    date_resultat     TEXT NOT NULL,
    preuve            TEXT,
    notes             TEXT,
    CHECK (resultat <> 'gagne' OR (preuve IS NOT NULL AND length(trim(preuve)) >= 5))
);

CREATE TABLE IF NOT EXISTS lots (
    id                  INTEGER PRIMARY KEY,
    concours_id         INTEGER REFERENCES concours(id) ON DELETE SET NULL,
    resultat_id         INTEGER REFERENCES resultats(id) ON DELETE SET NULL,
    nom                 TEXT NOT NULL CHECK (length(trim(nom)) > 0),
    valeur_commerciale  REAL CHECK (valeur_commerciale IS NULL OR valeur_commerciale >= 0),
    valeur_revente      REAL CHECK (valeur_revente IS NULL OR valeur_revente >= 0),
    date_reception      TEXT,
    etat                TEXT,
    frais               REAL NOT NULL DEFAULT 0 CHECK (frais >= 0),
    statut              TEXT NOT NULL DEFAULT 'a_recevoir' CHECK (statut IN ('a_recevoir','recu','a_vendre','en_vente','vendu','conserve')),
    notes               TEXT,
    cree_le             TEXT NOT NULL,
    modifie_le          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reventes (
    id                 INTEGER PRIMARY KEY,
    lot_id             INTEGER NOT NULL UNIQUE REFERENCES lots(id) ON DELETE CASCADE,
    plateforme         TEXT,
    url_annonce        TEXT,
    prix_vente         REAL CHECK (prix_vente IS NULL OR prix_vente >= 0),
    frais_plateforme   REAL NOT NULL DEFAULT 0 CHECK (frais_plateforme >= 0),
    autres_frais       REAL NOT NULL DEFAULT 0 CHECK (autres_frais >= 0),
    montant_net        REAL,
    date_mise_en_vente TEXT,
    date_vente         TEXT,
    cree_le            TEXT NOT NULL,
    modifie_le         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS historique (
    id           INTEGER PRIMARY KEY,
    horodatage   TEXT NOT NULL,
    niveau       TEXT NOT NULL CHECK (niveau IN ('info','avertissement','erreur')),
    categorie    TEXT NOT NULL,
    message      TEXT NOT NULL,
    concours_id  INTEGER REFERENCES concours(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS file_decouverte (
    id               INTEGER PRIMARY KEY,
    url              TEXT NOT NULL,
    url_normalisee   TEXT NOT NULL UNIQUE,
    source_id        INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    titre_indicatif  TEXT,
    resume           TEXT,
    statut           TEXT NOT NULL DEFAULT 'en_attente' CHECK (statut IN ('en_attente','traite','erreur','ignore')),
    tentatives       INTEGER NOT NULL DEFAULT 0,
    derniere_erreur  TEXT,
    ajoute_le        TEXT NOT NULL,
    traite_le        TEXT
);

CREATE INDEX IF NOT EXISTS idx_concours_statut      ON concours(statut);
CREATE INDEX IF NOT EXISTS idx_concours_categorie   ON concours(categorie);
CREATE INDEX IF NOT EXISTS idx_concours_date_limite ON concours(date_limite);
CREATE INDEX IF NOT EXISTS idx_concours_score       ON concours(score DESC);
CREATE INDEX IF NOT EXISTS idx_concours_orga        ON concours(organisateur_id);
CREATE INDEX IF NOT EXISTS idx_concours_supprime    ON concours(supprime_le);
CREATE INDEX IF NOT EXISTS idx_part_concours        ON participations(concours_id, periode_cle);
CREATE INDEX IF NOT EXISTS idx_part_statut          ON participations(statut);
CREATE INDEX IF NOT EXISTS idx_part_horodatage      ON participations(horodatage);
CREATE INDEX IF NOT EXISTS idx_taches_statut        ON taches_manuelles(statut, priorite);
CREATE UNIQUE INDEX IF NOT EXISTS uq_tache_ouverte  ON taches_manuelles(concours_id) WHERE statut = 'a_faire';
CREATE INDEX IF NOT EXISTS idx_historique_date      ON historique(horodatage);
CREATE INDEX IF NOT EXISTS idx_lots_statut          ON lots(statut);
CREATE INDEX IF NOT EXISTS idx_file_statut          ON file_decouverte(statut);
"""

MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "Schéma initial", SCHEMA_V1),
    (2, "Justifications, alertes et pays des sources", """
ALTER TABLE conditions ADD COLUMN justifications TEXT;
ALTER TABLE conditions ADD COLUMN alertes TEXT;
ALTER TABLE concours ADD COLUMN publie_le TEXT;
ALTER TABLE sources ADD COLUMN pays TEXT;
ALTER TABLE file_decouverte ADD COLUMN publie_le TEXT;
"""),
    (3, "Coffre chiffré Windows et Linux", """
CREATE TABLE IF NOT EXISTS coffre_cles (
    mode TEXT PRIMARY KEY CHECK (mode IN ('systeme','phrase')),
    enveloppe BLOB NOT NULL,
    sel BLOB,
    reglages TEXT,
    cree_le TEXT NOT NULL
);
"""),
    (4, "E-mails des organisateurs", """
CREATE TABLE IF NOT EXISTS courriels (
    id_message        TEXT PRIMARY KEY,
    recu_le           TEXT NOT NULL,
    sorte             TEXT NOT NULL CHECK (sorte IN ('gain','action','confirmation','perdu','autre')),
    statut            TEXT NOT NULL CHECK (statut IN ('a_traiter','applique','traite','ignore')),
    domaine           TEXT,
    sujet             TEXT,
    extrait           TEXT,
    concours_id       INTEGER REFERENCES concours(id) ON DELETE SET NULL,
    participation_id  INTEGER REFERENCES participations(id) ON DELETE SET NULL,
    alertes           TEXT,
    repondre_avant    TEXT,
    cree_le           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_courriels_statut ON courriels(statut);
"""),
    (5, "Propositions de l'IA facultative", """
ALTER TABLE conditions ADD COLUMN ia_empreinte TEXT;
CREATE TABLE IF NOT EXISTS propositions_ia (
    id           INTEGER PRIMARY KEY,
    concours_id  INTEGER NOT NULL REFERENCES concours(id) ON DELETE CASCADE,
    champ        TEXT NOT NULL,
    valeur       TEXT NOT NULL,
    citation     TEXT NOT NULL,
    contredit    INTEGER NOT NULL DEFAULT 0,
    modele       TEXT,
    empreinte    TEXT NOT NULL,
    statut       TEXT NOT NULL DEFAULT 'a_decider' CHECK (statut IN ('a_decider','acceptee','refusee')),
    cree_le      TEXT NOT NULL,
    UNIQUE (concours_id, champ, valeur, empreinte)
);
"""),
    (6, "Suivi des gains et notifications", """
ALTER TABLE lots ADD COLUMN repondre_avant TEXT;
ALTER TABLE lots ADD COLUMN livraison TEXT;
ALTER TABLE lots ADD COLUMN demarches TEXT;
CREATE TABLE IF NOT EXISTS notifications (
    id           INTEGER PRIMARY KEY,
    cle          TEXT NOT NULL UNIQUE,
    sorte        TEXT NOT NULL,
    titre        TEXT NOT NULL,
    message      TEXT,
    concours_id  INTEGER REFERENCES concours(id) ON DELETE CASCADE,
    lue          INTEGER NOT NULL DEFAULT 0 CHECK (lue IN (0,1)),
    cree_le      TEXT NOT NULL
);
"""),
]
VERSION_SCHEMA = MIGRATIONS[-1][0]


class ErreurBase(Exception):
    pass


class Base:
    """Une connexion SQLite par fil d'exécution (interface + tâches de fond)."""

    def __init__(self, chemin: Path | str | None = None):
        self.chemin = Path(chemin) if chemin else chemins.chemin_base()
        self._local = threading.local()
        self._verrou_ecriture = threading.RLock()
        self._toutes: list[sqlite3.Connection] = []
        self.cle_coffre: bytes | None = None  # clé déverrouillée, en mémoire seulement
        self.migrer()

    # ---------------------------------------------------------- connexions
    def cx(self) -> sqlite3.Connection:
        c = getattr(self._local, "cx", None)
        if c is None:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            # isolation_level=None : les transactions sont explicites (BEGIN IMMEDIATE)
            c = sqlite3.connect(str(self.chemin), timeout=15, check_same_thread=False,
                                isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys = ON")
            c.execute("PRAGMA busy_timeout = 15000")
            c.execute("PRAGMA journal_mode = WAL")
            c.execute("PRAGMA synchronous = NORMAL")
            self._local.cx = c
            self._toutes.append(c)
        return c

    def fermer(self):
        for c in self._toutes:
            try:
                c.close()
            except Exception:
                pass
        self._toutes.clear()
        self.cle_coffre = None
        self._local = threading.local()

    def transaction(self):
        return _Transaction(self)

    def executer(self, sql: str, params=()) -> sqlite3.Cursor:
        with self.transaction() as c:
            return c.execute(sql, params)

    def un(self, sql: str, params=()):
        return self.cx().execute(sql, params).fetchone()

    def tous(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self.cx().execute(sql, params).fetchall()

    def valeur(self, sql: str, params=(), defaut=None):
        r = self.cx().execute(sql, params).fetchone()
        return defaut if r is None or r[0] is None else r[0]

    # ---------------------------------------------------------- migrations
    def version(self) -> int:
        c = self.cx()
        c.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, description TEXT, applique_le TEXT NOT NULL)")
        r = c.execute("SELECT MAX(version) FROM schema_version").fetchone()
        return r[0] or 0

    def migrer(self):
        actuelle = self.version()
        if 0 < actuelle < VERSION_SCHEMA:
            self.sauvegarder()  # copie de la base avant toute transformation
        for num, description, sql in MIGRATIONS:
            if num <= actuelle:
                continue
            with self._verrou_ecriture:
                c = self.cx()
                try:
                    c.execute("BEGIN IMMEDIATE")
                    for instruction in _decouper_sql(sql):
                        c.execute(instruction)
                    c.execute("INSERT INTO schema_version(version, description, applique_le) VALUES (?,?,?)",
                              (num, description, maintenant_iso()))
                    c.execute("COMMIT")
                except Exception as e:
                    c.execute("ROLLBACK")
                    raise ErreurBase(f"Échec de la migration {num} : {e}") from e

    # ---------------------------------------------- sauvegarde/restauration
    def sauvegarder(self, destination: Path | str | None = None, garder: int = 20) -> Path:
        if destination is None:
            horo = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            destination = chemins.dossier_sauvegardes() / f"concours_{horo}.db"
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        dst = sqlite3.connect(str(destination))
        try:
            with self._verrou_ecriture:
                self.cx().backup(dst)
        finally:
            dst.close()
        if garder and destination.parent == chemins.dossier_sauvegardes():
            anciennes = sorted(destination.parent.glob("concours_*.db"))
            for f in anciennes[:-garder]:
                try:
                    f.unlink()
                except OSError:
                    pass
        return destination

    @staticmethod
    def verifier_fichier_sauvegarde(fichier: Path | str) -> int:
        """Contrôle une sauvegarde ; retourne sa version de schéma."""
        fichier = Path(fichier)
        if not fichier.is_file():
            raise ErreurBase("Fichier de sauvegarde introuvable.")
        src = sqlite3.connect(f"file:{fichier}?mode=ro", uri=True)
        try:
            ok = src.execute("PRAGMA integrity_check").fetchone()[0]
            if ok != "ok":
                raise ErreurBase(f"Sauvegarde corrompue : {ok}")
            tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"schema_version", "concours", "participations"} <= tables:
                raise ErreurBase("Ce fichier n'est pas une sauvegarde de Chancelio.")
            v = src.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] or 0
            if v > VERSION_SCHEMA:
                raise ErreurBase("Sauvegarde créée par une version plus récente de l'application.")
            return v
        except sqlite3.DatabaseError as e:
            raise ErreurBase(f"Fichier illisible : {e}") from e
        finally:
            src.close()

    def reprendre(self, dossier: Path | str) -> Path:
        """Reprend les données d'une ancienne version. L'original n'est jamais ouvert : seule une copie l'est."""
        dossier = Path(dossier)
        source = next((f for f in (dossier / "donnees" / "concours.db", dossier / "concours.db") if f.is_file()), None)
        if source is None:
            raise ErreurBase("Aucune donnée trouvée ici. Choisis le dossier de l'ancienne application, celui qui contient « donnees ».")
        if source.resolve() == Path(self.chemin).resolve():
            raise ErreurBase("Ce sont déjà les données utilisées par Chancelio.")
        with tempfile.TemporaryDirectory(prefix="reprise-", dir=chemins.dossier_donnees()) as tmp:
            copie = Path(tmp) / "concours.db"
            shutil.copy2(source, copie)
            journal_wal = source.with_name(source.name + "-wal")  # dernières écritures, si l'application est encore ouverte
            if journal_wal.is_file():
                shutil.copy2(journal_wal, copie.with_name(copie.name + "-wal"))
            c = sqlite3.connect(copie)
            try:
                c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                c.execute("PRAGMA journal_mode=DELETE")
            except sqlite3.DatabaseError as e:
                raise ErreurBase(f"Fichier illisible : {e}") from e
            finally:
                c.close()
            return self.restaurer(copie)

    def restaurer(self, fichier: Path | str) -> Path:
        """Restaure une sauvegarde. La base actuelle est d'abord sauvegardée."""
        self.verifier_fichier_sauvegarde(fichier)
        securite = self.sauvegarder(chemins.dossier_sauvegardes() / f"avant_restauration_{datetime.now():%Y%m%d_%H%M%S}.db", garder=0)
        src = sqlite3.connect(f"file:{Path(fichier)}?mode=ro", uri=True)
        try:
            with self._verrou_ecriture:
                src.backup(self.cx())
        finally:
            src.close()
        self.cle_coffre = None  # la sauvegarde peut venir d'un autre coffre
        self.migrer()
        return securite


class _Transaction:
    def __init__(self, base: Base):
        self.base = base

    def __enter__(self) -> sqlite3.Connection:
        self.base._verrou_ecriture.acquire()
        self.c = self.base.cx()
        self.c.execute("BEGIN IMMEDIATE")
        return self.c

    def __exit__(self, typ, val, tb):
        try:
            if typ is None:
                self.c.execute("COMMIT")
            else:
                self.c.execute("ROLLBACK")
        finally:
            self.base._verrou_ecriture.release()
        return False


def _decouper_sql(script: str) -> list[str]:
    morceaux, courant = [], []
    for ligne in script.splitlines():
        if ligne.strip().startswith("--"):
            continue
        courant.append(ligne)
        if ligne.rstrip().endswith(";"):
            instr = "\n".join(courant).strip()
            if sqlite3.complete_statement(instr):
                morceaux.append(instr)
                courant = []
    reste = "\n".join(courant).strip()
    if reste:
        morceaux.append(reste)
    return morceaux
