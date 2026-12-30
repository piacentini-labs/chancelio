"""Outils communs : dates (format ISO, textes français), URL, montants.

Conventions de stockage :
- horodatages : heure locale ISO « AAAA-MM-JJTHH:MM:SS » ;
- dates limites : « AAAA-MM-JJ », la date limite est inclusive (le concours
  est encore ouvert ce jour-là, il est expiré à partir du lendemain).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# --------------------------------------------------------------------- dates

MOIS = {
    "janvier": 1, "janv": 1, "jan": 1,
    "fevrier": 2, "fevr": 2, "fev": 2,
    "mars": 3,
    "avril": 4, "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7, "juil": 7,
    "aout": 8,
    "septembre": 9, "sept": 9, "sep": 9,
    "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11,
    "decembre": 12, "dec": 12,
}

MOTS_DATE_LIMITE = (
    "jusqu'au", "jusqu au", "date limite", "avant le", "au plus tard",
    "se termine", "prend fin", "cloture", "fin du concours", "fin du jeu",
    "valable jusqu", "participez avant", "termine le", "fin de participation",
    "deadline", "expire le", "ouvert jusqu", "inscriptions jusqu",
)


def maintenant_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def aujourd_hui() -> date:
    return date.today()


def sans_accents(texte: str) -> str:
    texte = texte.replace("’", "'").replace(" ", " ")
    nfkd = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def date_depuis_iso(valeur) -> date | None:
    if not valeur:
        return None
    if isinstance(valeur, date) and not isinstance(valeur, datetime):
        return valeur
    if isinstance(valeur, datetime):
        return valeur.date()
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError:
        return None


def date_vers_iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _construire_date(jour: int, mois: int, annee: int | None, ref: date) -> date | None:
    if annee is not None and annee < 100:
        annee += 2000
    annee_eff = annee if annee is not None else ref.year
    try:
        d = date(annee_eff, mois, jour)
    except ValueError:
        return None
    if annee is None and d < ref - timedelta(days=60):
        # « jusqu'au 5 janvier » lu en décembre : année suivante
        try:
            d = date(annee_eff + 1, mois, jour)
        except ValueError:
            return None
    return d


_RE_DATE_TEXTE = re.compile(
    r"(?<!\d)(\d{1,2})(?:er)?\s+(" + "|".join(sorted(MOIS, key=len, reverse=True)) +
    r")\.?(?:\s+(\d{4}))?(?!\w)")
_RE_DATE_NUM = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)")
_RE_DATE_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")


def _dates_situees(t: str, ref: date) -> list[tuple[int, int, date]]:
    """(début, fin, date) de chaque date d'un texte déjà en minuscules sans accents."""
    res: list[tuple[int, int, date]] = []
    for m in _RE_DATE_ISO.finditer(t):
        try:
            res.append((m.start(), m.end(), date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        except ValueError:
            pass
    for m in _RE_DATE_NUM.finditer(t):
        d = _construire_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), ref)
        if d:
            res.append((m.start(), m.end(), d))
    for m in _RE_DATE_TEXTE.finditer(t):
        annee = int(m.group(3)) if m.group(3) else None
        d = _construire_date(int(m.group(1)), MOIS[m.group(2)], annee, ref)
        if d:
            res.append((m.start(), m.end(), d))
    res.sort()
    return res


def trouver_dates(texte: str, ref: date | None = None) -> list[tuple[int, date]]:
    """Retourne (position, date) pour toutes les dates reconnues dans le texte."""
    return [(d, j) for d, _, j in _dates_situees(sans_accents(texte).lower(), ref or aujourd_hui())]


def parse_date_fr(texte: str, ref: date | None = None) -> date | None:
    """Analyse une date isolée (« 31/10/2026 », « 31 octobre », « 2026-10-31 »)."""
    if not texte:
        return None
    dates = trouver_dates(texte.strip(), ref)
    return dates[0][1] if dates else None


# Échéances qui ne sont pas la fin des participations (retrait du lot, réponse du gagnant, validité d'un bon)
_RE_AUTRE_ECHEANCE = re.compile(
    r"\b(reclam\w*|retir\w*|livr\w*|utilis\w*|repondre|echang\w*|"
    r"(bons?|cheques?|cartes?|billets?|tickets?|offre|entrees?)\b[^.\n]{0,40}\bvalables?|a depenser)\b")
# Dates d'un événement (« du 8 au 17 janvier » pour un salon) : ce n'est pas la fin du concours
_RE_EVENEMENT = re.compile(r"\b(exposition|expo|salon|festival|spectacle|foire|sejour|visible|a l'affiche|se tient|se tiendra)\b")
_RE_PARTICIPER = re.compile(r"\b(particip\w*|inscri\w*|jouez|jouer|tentez|fin du (concours|jeu)|date limite)\b")
_RE_TIRAGE = re.compile(r"\b(tirage|tires? au sort|gagnants?|resultats?|publie)\b")
_RE_CONTEXTE_JEU = re.compile(r"\b(concours|jeu|jeux|particip\w*|inscri\w*|jouez|jouer)\b")


def extraire_date_limite(texte: str, ref: date | None = None) -> date | None:
    """Cherche une date limite annoncée par un mot-clé. Ne devine jamais :
    sans mot-clé explicite, retourne None."""
    if not texte:
        return None
    ref = ref or aujourd_hui()
    t = sans_accents(texte).lower()
    candidates: list[date] = []
    evenements: set[date] = set()
    annoncee = False
    fin_precedente = 0
    for debut, fin, d in _dates_situees(t, ref):
        # Le mot-clé doit se trouver entre la date précédente et celle-ci : dans « fin le 3 janvier,
        # tirage le 10 janvier », « fin » ne concerne que la première.
        contexte = t[max(0, fin_precedente, debut - 70):debut]
        large = t[max(0, debut - 160):debut]
        phrase = re.split(r"[.!?]\s|\n", large)[-1]
        mot_cle = any(mot in contexte for mot in MOTS_DATE_LIMITE)
        periode = bool(re.search(r"\b(du|entre le)\b[^.\n]{0,60}\b(au|et le)\s+(\w+di\s+|dimanche\s+)?$", large))
        fin_precedente = fin
        if not (mot_cle or periode) or _RE_AUTRE_ECHEANCE.search(phrase):
            continue
        if not mot_cle and _RE_TIRAGE.search(contexte):
            continue
        if _RE_EVENEMENT.search(phrase) and not _RE_PARTICIPER.search(contexte):
            evenements.add(d)  # date de l'exposition ou du festival, pas du concours
            continue
        if not mot_cle and not _RE_CONTEXTE_JEU.search(large):
            continue
        candidates.append(d)
        annoncee = annoncee or bool(_RE_PARTICIPER.search(contexte))
    if not annoncee:
        # la même date répétée ailleurs sans le mot « exposition » reste celle de l'événement
        candidates = [d for d in candidates if d not in evenements]
    if not candidates:
        return None
    # La date limite la plus tardive annoncée par un mot-clé (période de jeu)
    futures = [d for d in candidates if d >= ref - timedelta(days=365)]
    return max(futures or candidates)


def jours_restants(date_limite, ref: date | None = None) -> int | None:
    d = date_depuis_iso(date_limite)
    if d is None:
        return None
    return (d - (ref or aujourd_hui())).days


def est_expire(date_limite, ref: date | None = None) -> bool:
    j = jours_restants(date_limite, ref)
    return j is not None and j < 0


def format_date_fr(valeur) -> str:
    d = date_depuis_iso(valeur)
    return d.strftime("%d/%m/%Y") if d else ""


def format_horodatage_fr(valeur) -> str:
    if not valeur:
        return ""
    try:
        return datetime.fromisoformat(str(valeur)).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(valeur)


# ----------------------------------------------------------------------- URL

PARAMS_PISTAGE = {
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "_ga", "_gl",
    "igshid", "yclid", "ref_src", "spm",
}


class UrlInvalide(ValueError):
    pass


def valider_url(url: str) -> str:
    """Vérifie qu'une URL est exploitable (http/https, hôte présent)."""
    if not url or not isinstance(url, str):
        raise UrlInvalide("URL vide")
    url = url.strip()
    if " " in url:
        url = url.replace(" ", "%20")
    if not re.match(r"^https?://", url, re.I):
        if re.match(r"^[\w.-]+\.[a-z]{2,}(/|$)", url, re.I):
            url = "https://" + url
        else:
            raise UrlInvalide(f"Adresse non reconnue : {url[:80]}")
    parties = urlsplit(url)
    if parties.scheme.lower() not in ("http", "https") or not parties.hostname:
        raise UrlInvalide(f"Adresse non reconnue : {url[:80]}")
    if "." not in parties.hostname and parties.hostname not in ("localhost",):
        raise UrlInvalide(f"Nom de domaine invalide : {parties.hostname}")
    return url


def normaliser_url(url: str) -> str:
    """Forme canonique servant à détecter les doublons."""
    url = valider_url(url)
    p = urlsplit(url)
    hote = (p.hostname or "").lower()
    if hote.startswith("www."):
        hote = hote[4:]
    port = p.port
    if port and not ((p.scheme == "http" and port == 80) or (p.scheme == "https" and port == 443)):
        hote = f"{hote}:{port}"
    chemin = re.sub(r"/{2,}", "/", p.path or "/")
    if len(chemin) > 1 and chemin.endswith("/"):
        chemin = chemin.rstrip("/")
    params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
              if not k.lower().startswith("utm_") and k.lower() not in PARAMS_PISTAGE]
    params.sort()
    # http et https désignent la même ressource pour la détection de doublons
    return urlunsplit(("https", hote, chemin, urlencode(params), ""))


def domaine(url: str) -> str:
    try:
        h = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


# ------------------------------------------------------------------- montants

_RE_MONTANT = re.compile(
    r"(?:(?:€|eur(?:os?)?)\s*(\d{1,3}(?:[ .  ]\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?))"
    r"|(?:(\d{1,3}(?:[ .  ]\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:€|eur(?:os?)?\b))",
    re.I)


def _vers_float(brut: str) -> float | None:
    s = brut.replace(" ", " ").replace(" ", " ").strip()
    if "," in s:
        s = s.replace(" ", "").replace(".", "").replace(",", ".")
    else:
        s = s.replace(" ", "")
        # « 1.299 » = 1299 ; « 12.50 » = 12,50
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def extraire_montants(texte: str) -> list[float]:
    res = []
    for m in _RE_MONTANT.finditer(texte or ""):
        v = _vers_float(m.group(1) or m.group(2))
        if v is not None and 0 < v < 10_000_000:
            res.append(v)
    return res


def parse_montant(texte) -> float | None:
    """Saisie utilisateur : « 12,50 », « 1 200 € », « 99 »."""
    if texte is None:
        return None
    if isinstance(texte, (int, float)):
        return float(texte)
    s = str(texte).strip().replace("€", "").replace("EUR", "").strip()
    if not s:
        return None
    v = _vers_float(s)
    if v is None:
        raise ValueError(f"Montant invalide : {texte}")
    return v


def format_euros(v) -> str:
    if v is None or v == "":
        return ""
    s = f"{float(v):,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} €"
