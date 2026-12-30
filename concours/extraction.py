"""Extraction d'informations depuis des pages HTML et des flux RSS/Atom (stdlib)."""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

from .outils import domaine, parse_date_fr, sans_accents

BALISES_IGNOREES = {"script", "style", "noscript", "svg", "template"}
BALISES_BLOC = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section",
                "article", "header", "footer", "ul", "ol", "table", "form", "label", "dd", "dt"}
MOTS_PARTICIPER = ("je participe", "participer", "participez", "jouer", "je joue", "tenter ma chance",
                   "tentez votre chance", "j'en profite", "j en profite", "s'inscrire", "inscrivez",
                   "acceder au concours", "acceder au jeu", "jeu-concours", "concours")
MOTS_REGLEMENT = ("reglement", "conditions generales", "conditions du jeu", "conditions de participation",
                  "modalites", "termes et conditions")
MOTS_PARTICIPER_EXPLICITES = tuple(m for m in MOTS_PARTICIPER if m not in ("jeu-concours", "concours", "s'inscrire", "inscrivez"))
RESEAUX_SOCIAUX = ("instagram.com", "facebook.com", "tiktok.com")
# Titres qui ouvrent un bloc étranger au concours affiché
RE_ANNEXES = re.compile(
    r"^\W*((les |nos |autres |plus de |d'autres )*(concours|jeux|articles|offres|echantillons|actualites|bons plans)"
    r"( \w+)? (similaires?|lies|recents?|populaires?|en cours|associes?|a ne pas manquer)|"
    r"(a lire|a voir|a decouvrir) (aussi|egalement)|(vous|tu) (aimerez|aimeras|pourriez aimer)( \w+)*|"
    r"(cela|ca|ceci) (peut|pourrait) (aussi )?vous \w+|dans la meme (rubrique|categorie)|sur le meme (sujet|theme)|"
    r"les plus (lus|populaires|recents)|commentaires?( \(\d+\))?|laisser un commentaire|articles? precedents?)\W*$")
LIENS_PARTAGE = ("facebook.com/sharer", "twitter.com/intent", "x.com/intent", "pinterest.com/pin",
                 "linkedin.com/share", "wa.me/", "api.whatsapp.com", "t.me/share", "reddit.com/submit",
                 "mailto:", "javascript:", "tel:")


@dataclass
class ChampFormulaire:
    nom: str
    type: str = "text"
    requis: bool = False
    valeur: str = ""
    identifiant: str = ""
    libelle: str = ""
    options: list = field(default_factory=list)
    coche: bool = False
    placeholder: str = ""
    autocomplete: str = ""


@dataclass
class Formulaire:
    action: str
    methode: str = "get"
    champs: list = field(default_factory=list)
    texte: str = ""


@dataclass
class InfosPage:
    url: str
    titre: str = ""
    titre_og: str = ""
    site: str = ""
    description: str = ""
    h1: str = ""
    texte: str = ""
    texte_principal: str = ""
    liens: list = field(default_factory=list)          # (url_absolue, texte, dans_contenu)
    formulaires: list = field(default_factory=list)
    captcha: bool = False
    html_brut_extrait: str = ""
    liens_annexes: set = field(default_factory=set)     # menus et « concours similaires »
    texte_utile: str = ""                               # sans menu, pied de page ni blocs annexes
    publie_le: str | None = None

    @property
    def texte_analyse(self) -> str:
        """Le texte du concours lui-même, sans menus ni « concours similaires »."""
        if len(self.texte_principal) >= 80:
            return self.texte_principal
        return self.texte_utile if len(self.texte_utile) >= 40 else self.texte

    @property
    def meilleur_titre(self) -> str:
        for t in (self.titre_og, self.h1, self.titre):
            t = re.sub(r"\s+", " ", (t or "")).strip()
            if not t:
                continue
            # retirer le nom du site en suffixe (« Titre - Nom du site »)
            m = re.match(r"^(.{8,}?)\s+[-|–—:]\s+([^-|–—]{2,40})$", t)
            if m and (not self.site or sans_accents(m.group(2)).lower().strip() in
                      (sans_accents(self.site).lower().strip(), domaine(self.url))):
                if self.site or "." in m.group(2):
                    t = m.group(1)
            return t[:300]
        return ""


class _AnalyseurHTML(HTMLParser):
    def __init__(self, url_base: str):
        super().__init__(convert_charrefs=True)
        self.base = url_base
        self.infos = InfosPage(url=url_base)
        self._ignore = 0
        self._dans_titre = False
        self._dans_h1 = False
        self._contenu = 0          # profondeur dans <article>/<main>
        self._lien = None          # [href, morceaux_texte, dans_contenu]
        self._form = None
        self._label_for = None
        self._label_txt = []
        self._labels: dict[str, str] = {}
        self._select = None
        self._textarea = None
        self._morceaux: list[str] = []
        self._morceaux_principal: list[str] = []
        self._form_txt: list[str] = []
        self._morceaux_utiles: list[str] = []
        self._hors_sujet = 0       # profondeur dans <nav>/<aside>/<footer>
        self._annexes = False      # après un titre du type « Concours similaires »
        self._intertitre = None

    # -- utilitaires
    def _abs(self, href: str) -> str:
        try:
            return urljoin(self.base, href.strip())
        except ValueError:
            return ""

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        classes = (a.get("class", "") + " " + a.get("id", "") + " " + a.get("src", "") + " " + a.get("data-sitekey", "")).lower()
        if any(m in classes for m in ("g-recaptcha", "recaptcha", "hcaptcha", "h-captcha", "cf-turnstile",
                                      "frc-captcha", "friendlycaptcha", "arkoselabs", "funcaptcha", "captcha")):
            self.infos.captcha = True
        if tag in BALISES_IGNOREES:
            self._ignore += 1
            if tag == "script" and any(m in a.get("src", "").lower() for m in ("recaptcha", "hcaptcha", "turnstile", "captcha")):
                self.infos.captcha = True
            return
        if tag == "meta":
            prop = (a.get("property") or a.get("name") or "").lower()
            if prop == "og:title":
                self.infos.titre_og = html.unescape(a.get("content", ""))
            elif prop == "og:site_name":
                self.infos.site = html.unescape(a.get("content", ""))
            elif prop == "article:published_time":
                self.infos.publie_le = a.get("content", "")[:10] or None
            elif prop in ("og:description", "description") and not self.infos.description:
                self.infos.description = html.unescape(a.get("content", ""))
            return
        if tag == "title":
            self._dans_titre = True
        elif tag == "h1":
            self._dans_h1 = True
        elif tag in ("h2", "h3", "h4", "h5"):
            self._intertitre = []
        elif tag in ("nav", "aside", "footer"):
            self._hors_sujet += 1
        if tag in ("article", "main"):
            self._contenu += 1
        if tag in BALISES_BLOC:
            self._ajouter("\n")
        if tag == "a" and a.get("href"):
            self._lien = [self._abs(a["href"]), [], self._contenu > 0 and self._utile]
        elif tag == "form":
            self._form = Formulaire(action=self._abs(a.get("action") or self.base),
                                    methode=(a.get("method") or "get").lower())
            self._form_txt = []
        elif tag == "label":
            self._label_for = a.get("for") or ""
            self._label_txt = []
        elif tag == "input" and self._form is not None:
            typ = (a.get("type") or "text").lower()
            self._form.champs.append(ChampFormulaire(
                nom=a.get("name", ""), type=typ, requis="required" in a or a.get("aria-required") == "true",
                valeur=a.get("value", ""), identifiant=a.get("id", ""), coche="checked" in a,
                placeholder=a.get("placeholder", ""), autocomplete=a.get("autocomplete", "")))
        elif tag == "select" and self._form is not None:
            self._select = ChampFormulaire(nom=a.get("name", ""), type="select", requis="required" in a,
                                           identifiant=a.get("id", ""), autocomplete=a.get("autocomplete", ""))
        elif tag == "option" and self._select is not None:
            self._select.options.append(a.get("value", ""))
        elif tag == "textarea" and self._form is not None:
            self._textarea = ChampFormulaire(nom=a.get("name", ""), type="textarea", requis="required" in a,
                                             identifiant=a.get("id", ""), placeholder=a.get("placeholder", ""))
        elif tag == "img" and self._lien is not None and a.get("alt"):
            self._lien[1].append(a["alt"])
        elif tag == "iframe" and "captcha" in a.get("src", "").lower():
            self.infos.captcha = True

    def handle_endtag(self, tag):
        if tag in BALISES_IGNOREES:
            self._ignore = max(0, self._ignore - 1)
            return
        if tag == "title":
            self._dans_titre = False
        elif tag == "h1":
            self._dans_h1 = False
        elif tag in ("nav", "aside", "footer"):
            self._hors_sujet = max(0, self._hors_sujet - 1)
        elif tag in ("h2", "h3", "h4", "h5") and self._intertitre is not None:
            intertitre = re.sub(r"\s+", " ", " ".join(self._intertitre)).strip()
            self._intertitre = None
            if RE_ANNEXES.match(sans_accents(intertitre).lower()) and (
                    self.infos.h1.strip() or len("".join(self._morceaux_utiles)) > 150):
                self._annexes = True
        elif tag in ("article", "main"):
            self._contenu = max(0, self._contenu - 1)
        if tag in BALISES_BLOC:
            self._ajouter("\n")
        if tag == "a" and self._lien is not None:
            href, txt, dans = self._lien
            if href:
                self.infos.liens.append((href, re.sub(r"\s+", " ", " ".join(txt)).strip(), dans))
                if not self._utile:
                    self.infos.liens_annexes.add(href)
            self._lien = None
        elif tag == "label":
            if self._label_for:
                self._labels[self._label_for] = " ".join(self._label_txt).strip()
            elif self._form is not None and self._form.champs:
                # <label><input> texte</label> : rattacher au dernier champ
                dernier = self._form.champs[-1]
                if not dernier.libelle:
                    dernier.libelle = " ".join(self._label_txt).strip()
            self._label_for = None
        elif tag == "select" and self._select is not None:
            if self._form is not None:
                self._form.champs.append(self._select)
            self._select = None
        elif tag == "textarea" and self._textarea is not None:
            if self._form is not None:
                self._form.champs.append(self._textarea)
            self._textarea = None
        elif tag == "form" and self._form is not None:
            self._form.texte = re.sub(r"\s+", " ", " ".join(self._form_txt)).strip()
            self.infos.formulaires.append(self._form)
            self._form = None

    def handle_data(self, data):
        if self._ignore:
            return
        if self._dans_titre:
            self.infos.titre += data
        if self._dans_h1:
            self.infos.h1 += data
        if self._intertitre is not None:
            self._intertitre.append(data)
        if self._lien is not None:
            self._lien[1].append(data)
        if self._label_for is not None:
            self._label_txt.append(data)
        if self._form is not None:
            self._form_txt.append(data)
        if not self._dans_titre:
            self._ajouter(data)

    def _ajouter(self, txt):
        self._morceaux.append(txt)
        if self._utile:
            self._morceaux_utiles.append(txt)
            if self._contenu > 0:
                self._morceaux_principal.append(txt)

    @property
    def _utile(self) -> bool:
        return self._hors_sujet == 0 and not self._annexes

    def terminer(self) -> InfosPage:
        self.close()
        nettoyer = lambda m: re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\f\v ]+", " ", "".join(m))).strip()
        self.infos.texte = nettoyer(self._morceaux)
        self.infos.texte_principal = couper_annexes(nettoyer(self._morceaux_principal))
        self.infos.texte_utile = couper_annexes(nettoyer(self._morceaux_utiles))
        if not self.infos.publie_le:
            m = re.search(r"publi[ée]e? le (\d{1,2}(?:er)? \w+ \d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{4})", self.infos.texte, re.I)
            d = parse_date_fr(m.group(1)) if m else None
            self.infos.publie_le = d.isoformat() if d else None
        for f in self.infos.formulaires:
            for c in f.champs:
                if not c.libelle and c.identifiant in self._labels:
                    c.libelle = self._labels[c.identifiant]
        self.infos.titre = html.unescape(self.infos.titre).strip()
        self.infos.h1 = self.infos.h1.strip()
        return self.infos


def couper_annexes(texte: str) -> str:
    """Coupe le texte à la première ligne annonçant d'autres articles ou concours."""
    position = 0
    for ligne in texte.splitlines(keepends=True):
        if position > 150 and len(ligne) < 80 and RE_ANNEXES.match(sans_accents(ligne).strip().lower()):
            return texte[:position].strip()
        position += len(ligne)
    return texte


def analyser_html(contenu: str, url: str) -> InfosPage:
    p = _AnalyseurHTML(url)
    try:
        p.feed(contenu)
    except Exception:
        pass  # HTML malformé : on garde ce qui a été lu
    infos = p.terminer()
    infos.html_brut_extrait = contenu[:2000]
    return infos


def texte_depuis_html(fragment: str) -> str:
    if not fragment:
        return ""
    if "<" not in fragment:
        return html.unescape(fragment).strip()
    return analyser_html(fragment, "https://localhost/").texte


def est_reseau_social(url: str | None) -> bool:
    d = domaine(url or "")
    return any(d == r or d.endswith("." + r) for r in RESEAUX_SOCIAUX)


def lien_participation(infos: InfosPage) -> str | None:
    """Sur une page d'agrégateur, repère le lien sortant menant au concours."""
    dom = domaine(infos.url)
    candidats = []
    for href, texte, dans_contenu in infos.liens:
        h = href.lower()
        if not h.startswith("http") or any(p in h for p in LIENS_PARTAGE):
            continue
        t = sans_accents(texte).lower()
        explicite = any(m in t for m in MOTS_PARTICIPER_EXPLICITES)
        d = domaine(href)
        if not d:
            continue
        if d == dom or d.endswith("." + dom):
            # redirection interne du site relais (/go/…, /out/…) : seulement derrière un vrai bouton
            if explicite and re.search(r"/(go|out|visit|redirect|aller|lien)/", h):
                candidats.append((3 if href in infos.liens_annexes else 4, href))
            continue
        if href in infos.liens_annexes:
            continue
        if est_reseau_social(href):
            # publication où se joue le concours, pas la page d'accueil du compte
            if explicite and dans_contenu and re.search(r"\.com/.+/.+", h):
                candidats.append((4, href))
            continue
        score = 0
        if any(m in t for m in MOTS_PARTICIPER):
            score += 3
        if dans_contenu:
            score += 2
        if any(m in h for m in ("concours", "jeu", "contest", "win", "gagn", "form", "participer", "giveaway")):
            score += 1
        if any(m in d for m in ("twitter.", "x.com", "youtube.", "google.",
                                "pinterest.", "linkedin.", "apple.com", "doubleclick", "amazon-adsystem")):
            score -= 3
        if score >= 3:
            candidats.append((score, href))
    if not candidats:
        return None
    candidats.sort(key=lambda x: -x[0])
    return candidats[0][1]


RE_PAS_UN_REGLEMENT = re.compile(
    r"utilisation|conditions? (generales )?de vente|\bcgu\b|\bcgv\b|mentions legales|confidentialite|cookies|"
    r"protection des donnees|vie privee|privacy|reglement (general|interieur|des litiges)|livraison")


def lien_reglement(infos: InfosPage, relais: bool = False) -> str | None:
    """Règlement du concours. Les conditions d'utilisation du site ne sont jamais un règlement ;
    sur un site relais, seul un lien placé dans l'article peut l'être."""
    candidats = []
    for href, texte, dans_contenu in infos.liens:
        h = sans_accents(href).lower()
        if not h.startswith("http") or any(p in h for p in LIENS_PARTAGE):
            continue
        t = sans_accents(texte).lower()
        if RE_PAS_UN_REGLEMENT.search(t) or re.search(r"utilisation|cgu|cgv|privacy|confidentialite|cookie|mentions-legales", h):
            continue
        if relais and not dans_contenu:
            continue
        score = 0
        if "reglement" in t:
            score += 6
        elif any(m in t for m in ("conditions du jeu", "conditions du concours", "conditions de participation",
                                  "modalites", "play & win", "play&win", "play and win")):
            score += 5
        elif any(m in t for m in MOTS_REGLEMENT):
            score += 2
        if re.search(r"reglement|rules|play-?win|voorwaarden|conditions-(du-)?(jeu|concours|participation)", h):
            score += 3
        if not score:
            continue
        candidats.append((score + (1 if dans_contenu else 0), href))
    return max(candidats, key=lambda c: c[0])[1] if candidats else None


# ------------------------------------------------------------------ RSS/Atom

@dataclass
class ElementFlux:
    titre: str
    lien: str
    resume: str = ""
    date_publication: str | None = None
    categories: list = field(default_factory=list)


class FluxInvalide(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def analyser_flux(contenu: bytes | str) -> list[ElementFlux]:
    """Lit un flux RSS 2.0, RSS 1.0 ou Atom. Les entités externes ne sont pas résolues."""
    if isinstance(contenu, str):
        contenu = contenu.encode("utf-8")
    if b"<!ENTITY" in contenu[:5000].upper():
        raise FluxInvalide("Flux refusé : déclaration d'entités XML.")
    try:
        racine = ET.fromstring(contenu)
    except ET.ParseError as e:
        # Beaucoup de flux réels sont légèrement invalides (préfixe non déclaré...) :
        # lecture tolérante des blocs <item>/<entry>.
        elements = _analyser_flux_tolerant(contenu.decode("utf-8", "replace"))
        if elements:
            return elements
        raise FluxInvalide(f"Flux XML illisible : {e}") from e
    elements = []
    for noeud in racine.iter():
        nom = _local(noeud.tag)
        if nom not in ("item", "entry"):
            continue
        titre, lien, resume, date_pub, cats = "", "", "", None, []
        for enfant in noeud:
            n = _local(enfant.tag)
            texte = (enfant.text or "").strip()
            if n == "title":
                titre = texte_depuis_html(texte)
            elif n == "link":
                if enfant.get("href"):
                    if enfant.get("rel", "alternate") == "alternate" or not lien:
                        lien = enfant.get("href")
                elif texte:
                    lien = texte
            elif n in ("description", "summary") and not resume:
                resume = texte_depuis_html(texte)
            elif n == "encoded" and not resume:
                resume = texte_depuis_html(texte)
            elif n == "content" and not resume:
                resume = texte_depuis_html(texte)
            elif n in ("pubdate", "published", "updated", "date") and not date_pub:
                date_pub = _date_flux(texte)
            elif n == "category":
                cats.append(texte or enfant.get("term", ""))
        if lien:
            elements.append(ElementFlux(titre=titre, lien=lien.strip(), resume=resume[:2000],
                                        date_publication=date_pub, categories=[c for c in cats if c]))
    if not elements and _local(racine.tag) not in ("rss", "feed", "rdf"):
        raise FluxInvalide("Ce document n'est pas un flux RSS/Atom.")
    return elements


def _balise(bloc: str, nom: str) -> str:
    m = re.search(rf"<{nom}(?:\s[^>]*)?>(.*?)</{nom}>", bloc, re.S | re.I)
    if not m:
        return ""
    v = m.group(1).strip()
    c = re.fullmatch(r"<!\[CDATA\[(.*?)\]\]>", v, re.S)
    return c.group(1) if c else html.unescape(v)


def _analyser_flux_tolerant(texte: str) -> list[ElementFlux]:
    res = []
    for bloc in re.findall(r"<(?:item|entry)(?:\s[^>]*)?>(.*?)</(?:item|entry)>", texte, re.S | re.I):
        lien = _balise(bloc, "link")
        if not lien:
            m = re.search(r"<link[^>]+href=[\"']([^\"']+)", bloc, re.I)
            lien = html.unescape(m.group(1)) if m else ""
        if not lien:
            continue
        resume = _balise(bloc, "description") or _balise(bloc, "summary") or _balise(bloc, "content:encoded")
        date_pub = _date_flux(_balise(bloc, "pubDate") or _balise(bloc, "published") or _balise(bloc, "updated"))
        cats = [texte_depuis_html(c) for c in re.findall(r"<category[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</category>", bloc, re.S)]
        res.append(ElementFlux(titre=texte_depuis_html(_balise(bloc, "title")), lien=lien.strip(),
                               resume=texte_depuis_html(resume)[:2000], date_publication=date_pub, categories=cats))
    return res


def _date_flux(texte: str) -> str | None:
    if not texte:
        return None
    try:
        return parsedate_to_datetime(texte).replace(tzinfo=None).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        pass
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:T(\d{2}:\d{2}:\d{2}))?", texte)
    if m:
        return m.group(1) + ("T" + m.group(2) if m.group(2) else "T00:00:00")
    return None


def liens_de_page(infos: InfosPage, motif: str | None) -> list[tuple[str, str]]:
    """Pour une source de type « page » : liens correspondant à une expression régulière."""
    vus, res = set(), []
    rx = re.compile(motif, re.I) if motif else None
    for href, texte, _ in infos.liens:
        if not href.lower().startswith("http"):
            continue
        if rx and not rx.search(href):
            continue
        if not rx and not any(m in sans_accents(href + " " + texte).lower() for m in ("concours", "gagne", "jeu")):
            continue
        cle = href.split("#")[0]
        if cle in vus:
            continue
        vus.add(cle)
        res.append((cle, texte))
    return res
