"""Fenêtres de saisie et de contrôle."""
from __future__ import annotations

import json
from datetime import datetime

from PySide6.QtWidgets import QInputDialog, QLineEdit, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from .. import chemins, courriels, ia
from ..analyse import LIBELLES_MOTIFS, TYPES_LOTS
from ..classement import detail_vers_texte, niveau_confiance, probabilite_texte
from ..coffre import LONGUEUR_MINI, CoffreSecrets, protection_systeme_disponible
from ..depot import Depot, ErreurMetier, calcul_montant_net, cle_periode
from ..fiabilite import ALERTES
from ..libelles import cle_depuis_libelle, date_saisie, entier_saisie, libelle, montant_affiche
from ..outils import format_date_fr, format_euros, parse_montant
from ..participation_auto import CHAMPS_PROFIL, Profil
from ..secrets_locaux import ErreurSecret
from .composants import Carte, Dialogue, Formulaire, Messages, Tableau, bouton, ouvrir_url, pastille, rangee, texte
from .theme import Theme

OUI_NON = ["Oui", "Non", "Inconnu"]
ORIGINES = {"titre": "titre", "page": "page du concours", "reglement": "règlement", "fiche": "fiche du site", "source": "source",
            "ia": "proposition de l'IA acceptée"}
INFOS = {"gratuit": "Gratuit", "eligible_belgique": "Ouvert à la Belgique", "date_limite": "Date limite", "valeur": "Valeur",
         "valeur_estimee": "Valeur", "organisateur": "Organisateur", "automatisation": "Participation automatisée"}


def euros(v) -> str:
    return format_euros(v) if v not in (None, "") else ""


class FicheConcours(Dialogue):
    def __init__(self, parent, depot: Depot, cid: int | None = None):
        super().__init__(parent, "Fiche du concours" if cid else "Nouveau concours", 860, 700)
        self.depot, self.cid = depot, cid
        c = depot.concours(cid) if cid else {}
        k = depot.conditions(cid) if cid else {}
        if cid:
            depot.marquer_vu(cid)
        self.onglets = QTabWidget()
        self.corps.addWidget(self.onglets)
        if cid:
            self._resume(c, k)
        f1 = self._onglet("Modifier" if cid else "Concours")
        self.form = Formulaire([
            {"cle": "titre", "libelle": "Titre *", "valeur": c.get("titre"), "large": True},
            {"cle": "url", "libelle": "Adresse du concours *", "valeur": c.get("url"), "large": True},
            {"cle": "url_participation", "libelle": "Adresse de participation", "valeur": c.get("url_participation"), "large": True},
            {"cle": "organisateur", "libelle": "Organisateur", "valeur": c.get("organisateur")},
            {"cle": "lot_type", "libelle": "Type de lot", "type": "liste", "options": list(TYPES_LOTS) + ["autre"],
             "valeur": c.get("lot_type") or "autre"},
            {"cle": "lot_description", "libelle": "Lot annoncé", "valeur": c.get("lot_description"), "large": True},
            {"cle": "valeur_estimee", "libelle": "Valeur (€)", "valeur": montant_affiche(c.get("valeur_estimee"))},
            {"cle": "date_limite", "libelle": "Date limite (JJ/MM/AAAA)", "valeur": format_date_fr(c.get("date_limite"))},
            {"cle": "valeur_verifiable", "libelle": "Valeur vérifiable", "type": "case", "valeur": c.get("valeur_verifiable"),
             "texte_case": "Valeur annoncée par l'organisateur ou prix public vérifié", "large": True},
            {"cle": "gratuit", "libelle": "Gratuit", "type": "liste", "options": OUI_NON, "valeur": libelle("tri", c.get("gratuit") or "inconnu")},
            {"cle": "eligible_belgique", "libelle": "Ouvert aux résidents belges", "type": "liste", "options": OUI_NON,
             "valeur": libelle("tri", c.get("eligible_belgique") or "inconnu")},
            {"cle": "nb_participations_autorisees", "libelle": "Participations autorisées", "valeur": c.get("nb_participations_autorisees") or 1},
            {"cle": "periode_participation", "libelle": "Période", "type": "liste",
             "options": [libelle("periode", p) for p in ("total", "jour", "semaine")],
             "valeur": libelle("periode", c.get("periode_participation") or "total")},
            {"cle": "mode_participation", "libelle": "Mode de participation", "type": "liste",
             "options": [libelle("mode", m) for m in ("formulaire", "reseau_social", "email", "sms", "courrier", "inconnu")],
             "valeur": libelle("mode", c.get("mode_participation") or "inconnu")},
            {"cle": "date_resultats", "libelle": "Date des résultats", "valeur": format_date_fr(c.get("date_resultats"))},
            {"cle": "nb_lots", "libelle": "Nombre de lots", "valeur": c.get("nb_lots")},
            {"cle": "nb_participants_connu", "libelle": "Nombre de participants, si publié", "valeur": c.get("nb_participants_connu")},
            {"cle": "duree_estimee_min", "libelle": "Temps estimé (minutes)", "valeur": c.get("duree_estimee_min")},
            {"cle": "motif_confirmation", "libelle": "Texte de confirmation attendu", "valeur": c.get("motif_confirmation")},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "valeur": c.get("notes")},
        ], 2)
        f1.addWidget(self.form)
        f1.addStretch(1)
        self._reglement(k)

    def _onglet(self, titre: str) -> QVBoxLayout:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, Theme.px(14), 0, 0)
        v.setSpacing(Theme.px(10))
        self.onglets.addTab(w, titre)
        return v

    def _resume(self, c, k):
        v = self._onglet("Résumé")
        v.addWidget(texte(c["titre"], "section"))
        v.addWidget(texte(" · ".join(x for x in (c.get("lot_description"), euros(c.get("valeur_estimee")), c.get("organisateur")) if x), "doux"))
        for a in k.get("alertes") or []:
            v.addLayout(rangee(pastille(f"Attention : {ALERTES.get(a, a)}", "echeance")))
        v.addWidget(texte("Preuve de chaque information", "nom"))
        justifs = k.get("justifications") or {}
        for cle, j in justifs.items():
            carte = Carte(marge=12)
            valeur = j.get("valeur")
            montre = (format_date_fr(valeur) if cle == "date_limite" else euros(valeur) if cle.startswith("valeur") and valeur else
                      libelle("tri", valeur))
            ton, mot = {"sure": ("reussite", "Écrit clairement"), "probable": ("echeance", "À confirmer")}.get(
                j.get("confiance"), ("neutre", "Non trouvé"))
            carte.v.addLayout(rangee(texte(f"{INFOS.get(cle, cle)} : {montre or 'inconnu'}", "nom", False), pastille(mot, ton)))
            if j.get("extrait"):
                carte.v.addWidget(texte(f"« {j['extrait']} »", "doux"))
            if j.get("confiance") != "aucune":
                carte.v.addWidget(texte(f"Trouvé dans : {ORIGINES.get(j.get('origine'), j.get('origine') or 'page')}", "petit"))
            v.addWidget(carte)
        if not justifs:
            v.addWidget(texte("Aucune preuve enregistrée pour ce concours. Ouvre le règlement pour vérifier.", "doux"))
        if c.get("score_detail"):
            v.addWidget(texte(f"Intérêt : {c.get('score') or 0:.0f} / 100. Ce n'est pas ta chance de gagner.", "nom"))
            v.addWidget(texte(detail_vers_texte(c["score_detail"]), "doux"))
        v.addWidget(texte(f"Probabilité de gain : {probabilite_texte(c)}. Confiance dans les informations : "
                          f"{niveau_confiance(c, k, c.get('fiabilite_source'))}.", "doux"))
        v.addWidget(texte(f"Source : {c.get('source') or '—'}. Trouvé le {format_date_fr((c.get('decouvert_le') or '')[:10])}. Dernière "
                          f"vérification : {format_date_fr((c.get('derniere_verification') or '')[:10]) or 'jamais'}.", "petit"))
        if c.get("derniere_erreur"):
            v.addWidget(texte(f"Dernière erreur : {c['derniere_erreur']}", "danger"))
        liens = [bouton("Ouvrir le concours", lambda: ouvrir_url(c.get("url_participation") or c["url"], self), None, "ouvrir")]
        if k.get("url_reglement"):
            liens.append(bouton("Ouvrir le règlement", lambda: ouvrir_url(k["url_reglement"], self), None, "ouvrir"))
        v.addLayout(rangee(*liens))
        v.addStretch(1)

    def _reglement(self, k):
        v = self._onglet("Règlement")
        v.addWidget(texte("Choisis « Autorisée (explicitement) » seulement si le règlement autorise noir sur blanc la participation "
                          "automatisée. Dans le doute, laisse « Inconnue ».", "doux"))
        cases = [("verifie_par_utilisateur", "J'ai lu le règlement et vérifié gratuité, pays, date limite et nombre de participations", True),
                 ("consentement_requis", "Le formulaire demande un accord", False),
                 ("consentement_donne", "J'accepte le règlement de CE concours", False),
                 ("achat_obligatoire", "Achat obligatoire", False), ("captcha", "Contrôle anti-robot", False),
                 ("question_creative", "Réponse créative", False), ("question_culture", "Question de culture générale", False),
                 ("question_subsidiaire", "Question subsidiaire", False), ("reseau_social", "Sur un réseau social", False),
                 ("compte_requis", "Compte requis", False), ("robots_interdit", "Site interdit aux robots", False)]
        self.form_k = Formulaire([
            {"cle": "url_reglement", "libelle": "Adresse du règlement", "valeur": k.get("url_reglement"), "large": True},
            {"cle": "automatisation", "libelle": "Automatisation", "type": "liste",
             "options": [libelle("automatisation", a) for a in ("inconnue", "interdite", "ambigue", "autorisee")],
             "valeur": libelle("automatisation", k.get("automatisation") or "inconnue")},
            {"cle": "methode_autorisee", "libelle": "Méthode automatisée", "type": "liste", "options": ["Aucune", "Formulaire web (envoi HTTP)"],
             "valeur": "Formulaire web (envoi HTTP)" if k.get("methode_autorisee") == "formulaire_http" else "Aucune"},
            *[{"cle": c, "libelle": t, "type": "case", "valeur": k.get(c), "large": l} for c, t, l in cases],
            {"cle": "age_minimum", "libelle": "Âge minimum", "valeur": k.get("age_minimum")},
        ], 2)
        v.addWidget(self.form_k)
        self.motifs = None
        motifs = k.get("motifs_supplementaires") or []
        if motifs:
            v.addWidget(texte("À contrôler : " + " ; ".join(LIBELLES_MOTIFS.get(m, m) for m in motifs), "doux"))
            self.motifs = Formulaire([{"cle": "effacer", "libelle": "Effacer ces points : je les ai vérifiés", "type": "case"}])
            v.addWidget(self.motifs)
        try:
            extraits = json.loads(k.get("extraits") or "[]")
        except (TypeError, ValueError):
            extraits = []
        if extraits:
            v.addWidget(texte("Passages relevés", "nom"))
            v.addWidget(texte("\n".join(f"• {e}" for e in extraits), "doux"))
        v.addStretch(1)

    def valider(self):
        v, k = self.form.valeurs(), self.form_k.valeurs()
        if not v["titre"] or not v["url"]:
            raise ErreurMetier("Le titre et l'adresse du concours sont obligatoires.")
        champs = {
            "titre": v["titre"], "url": v["url"], "url_participation": v["url_participation"] or None,
            "lot_description": v["lot_description"] or None, "lot_type": v["lot_type"] or "autre",
            "valeur_estimee": v["valeur_estimee"] or None, "valeur_verifiable": int(v["valeur_verifiable"]),
            "date_limite": date_saisie(v["date_limite"]), "date_resultats": date_saisie(v["date_resultats"]),
            "gratuit": cle_depuis_libelle("tri", v["gratuit"]), "eligible_belgique": cle_depuis_libelle("tri", v["eligible_belgique"]),
            "mode_participation": cle_depuis_libelle("mode", v["mode_participation"]),
            "duree_estimee_min": entier_saisie(v["duree_estimee_min"], "Temps estimé", 0),
            "nb_participations_autorisees": entier_saisie(v["nb_participations_autorisees"], "Participations autorisées", 1) or 1,
            "periode_participation": cle_depuis_libelle("periode", v["periode_participation"]),
            "nb_lots": entier_saisie(v["nb_lots"], "Nombre de lots", 0),
            "nb_participants_connu": entier_saisie(v["nb_participants_connu"], "Nombre de participants", 0),
            "motif_confirmation": v["motif_confirmation"] or None, "notes": v["notes"] or None,
        }
        auto = cle_depuis_libelle("automatisation", k["automatisation"])
        if auto == "autorisee" and not k["verifie_par_utilisateur"]:
            raise ErreurMetier("Coche « J'ai lu le règlement » avant d'indiquer que l'automatisation est autorisée.")
        conditions = {c: int(x) for c, x in k.items() if isinstance(x, bool)}
        conditions.update(url_reglement=k["url_reglement"] or None, automatisation=auto,
                          methode_autorisee="formulaire_http" if auto == "autorisee" and k["methode_autorisee"].startswith("Formulaire") else None,
                          age_minimum=entier_saisie(k["age_minimum"], "Âge minimum", 0))
        if self.motifs and self.motifs.valeurs()["effacer"]:
            conditions["motifs_supplementaires"] = []
        if self.cid:
            self.depot.modifier_concours(self.cid, champs, organisateur=v["organisateur"] or None, recalculer=False)
            self.depot.enregistrer_conditions(self.cid, conditions)
            return self.cid
        cid, cree = self.depot.ajouter_concours(dict(champs, organisateur=v["organisateur"] or None),
                                                self.depot.source_par_type("manuel")["id"], conditions)
        if not cree:
            raise ErreurMetier(f"Ce concours existe déjà (n°{cid}).")
        return cid


class DialogueParticipation(Dialogue):
    def __init__(self, parent, depot: Depot, cid: int, pid: int | None = None):
        super().__init__(parent, "Modifier la participation" if pid else "Enregistrer ma participation")
        self.depot, self.cid, self.pid = depot, cid, pid
        c, p = depot.concours(cid), depot.participation(pid) if pid else {}
        n = depot.compter_participations(cid, cle_periode(c["periode_participation"]))
        statuts = ["en_attente", "confirmee", "a_verifier"] + (["annulee", "echec"] if pid else [])
        self.form = Formulaire([
            {"cle": "statut", "libelle": "État", "type": "liste", "options": [libelle("participation", s) for s in statuts],
             "valeur": libelle("participation", p.get("statut") or "en_attente")},
            {"cle": "confirmation_recue", "libelle": "Confirmation", "type": "case", "valeur": p.get("confirmation_recue"),
             "texte_case": "J'ai reçu une confirmation (e-mail ou page)"},
            {"cle": "reference", "libelle": "Référence de confirmation", "valeur": p.get("reference_confirmation")},
            {"cle": "date_resultats", "libelle": "Publication des résultats (JJ/MM/AAAA)",
             "valeur": format_date_fr(p.get("date_resultats_prevue") or c.get("date_resultats"))},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "valeur": p.get("notes")}])
        self.ajouter(texte(c["titre"], "section"),
                     texte(f"Autorisé : {c['nb_participations_autorisees']} {libelle('periode', c['periode_participation'])}. Déjà "
                           f"enregistré pour cette période : {n}.", "doux"), self.form)

    def valider(self):
        v = self.form.valeurs()
        statut, prevue = cle_depuis_libelle("participation", v["statut"]), date_saisie(v["date_resultats"])
        if self.pid:
            self.depot.modifier_participation(self.pid, statut=statut, confirmation_recue=int(v["confirmation_recue"]),
                                              reference_confirmation=v["reference"] or None, date_resultats_prevue=prevue, notes=v["notes"] or None)
            return self.pid
        return self.depot.enregistrer_participation(self.cid, "manuelle", statut=statut, confirmation_recue=v["confirmation_recue"],
                                                    reference=v["reference"] or None, date_resultats_prevue=prevue, notes=v["notes"] or None)


class DialogueResultat(Dialogue):
    def __init__(self, parent, depot: Depot, pid: int, resultat: str = "Perdu", preuve: str = "", repondre_avant: str | None = None):
        super().__init__(parent, "Déclarer le résultat")
        self.depot, self.pid = depot, pid
        c = depot.concours(depot.participation(pid)["concours_id"])
        self.form = Formulaire([
            {"cle": "resultat", "libelle": "Résultat", "type": "liste", "options": ["Gagné", "Perdu"], "valeur": resultat},
            {"cle": "preuve", "libelle": "Preuve (obligatoire si gagné)", "type": "multi", "hauteur": 4, "valeur": preuve,
             "aide": "E-mail de l'organisateur, courrier, référence ou publication officielle."},
            {"cle": "date", "libelle": "Date du résultat", "valeur": datetime.now().strftime("%d/%m/%Y")},
            {"cle": "nom_lot", "libelle": "Lot gagné", "valeur": c.get("lot_description") or c.get("titre")},
            {"cle": "valeur", "libelle": "Valeur (€)", "valeur": montant_affiche(c.get("valeur_estimee"))},
            {"cle": "repondre_avant", "libelle": "Répondre avant le (JJ/MM/AAAA)", "valeur": format_date_fr(repondre_avant)},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "hauteur": 2}])
        self.ajouter(texte(c["titre"], "section"), self.form)

    def valider(self):
        v = self.form.valeurs()
        avant = date_saisie(v["repondre_avant"])
        lot = self.depot.declarer_resultat(self.pid, "gagne" if v["resultat"] == "Gagné" else "perdu", preuve=v["preuve"] or None,
                                           date_resultat=date_saisie(v["date"]), notes=v["notes"] or None, nom_lot=v["nom_lot"] or None,
                                           valeur_lot=v["valeur"] or None)
        if lot and avant:
            self.depot.modifier_lot(lot, repondre_avant=avant)
        return lot or True


class DialogueLot(Dialogue):
    def __init__(self, parent, depot: Depot, lid: int | None = None):
        super().__init__(parent, "Gain" if lid else "Ajouter un gain", 660)
        self.depot, self.lid = depot, lid
        l = depot.lot(lid) if lid else {}
        statuts = ["a_recevoir", "recu", "a_vendre", "en_vente", "conserve"] + (["vendu"] if l.get("statut") == "vendu" else [])
        self.form = Formulaire([
            {"cle": "nom", "libelle": "Lot *", "valeur": l.get("nom"), "large": True},
            {"cle": "statut", "libelle": "État du suivi", "type": "liste", "options": [libelle("lot", s) for s in statuts],
             "valeur": libelle("lot", l.get("statut") or "a_recevoir")},
            {"cle": "valeur_commerciale", "libelle": "Valeur (€)", "valeur": montant_affiche(l.get("valeur_commerciale"))},
            {"cle": "repondre_avant", "libelle": "Réclamer avant le (JJ/MM/AAAA)", "valeur": format_date_fr(l.get("repondre_avant"))},
            {"cle": "date_reception", "libelle": "Reçu le", "valeur": format_date_fr(l.get("date_reception"))},
            {"cle": "livraison", "libelle": "Livraison (transporteur, numéro de suivi, retrait…)", "valeur": l.get("livraison"), "large": True},
            {"cle": "demarches", "libelle": "Démarches à faire", "type": "multi", "valeur": l.get("demarches")},
            {"cle": "etat", "libelle": "État du produit", "type": "liste", "options": ["", "Neuf sous blister", "Neuf, emballage ouvert",
             "Très bon état", "Bon état", "Défectueux"], "valeur": l.get("etat") or ""},
            {"cle": "valeur_revente", "libelle": "Revente estimée (€)", "valeur": montant_affiche(l.get("valeur_revente"))},
            {"cle": "frais", "libelle": "Frais pour obtenir le lot (€)", "valeur": montant_affiche(l.get("frais") or 0)},
            {"cle": "notes", "libelle": "Notes", "type": "multi", "valeur": l.get("notes"), "hauteur": 2}], 2)
        self.ajouter(self.form)

    def valider(self):
        v = self.form.valeurs()
        champs = {c: v[c] or None for c in ("valeur_commerciale", "valeur_revente", "etat", "livraison", "demarches", "notes")}
        champs.update(frais=v["frais"], statut=cle_depuis_libelle("lot", v["statut"]), date_reception=date_saisie(v["date_reception"]),
                      repondre_avant=date_saisie(v["repondre_avant"]))
        if self.lid:
            self.depot.modifier_lot(self.lid, nom=v["nom"], **champs)
            return self.lid
        return self.depot.ajouter_lot(v["nom"], **champs)


class DialogueVente(Dialogue):
    def __init__(self, parent, depot: Depot, lid: int):
        super().__init__(parent, "Vente du lot")
        self.depot, self.lid = depot, lid
        l, r = depot.lot(lid), depot.revente(lid) or {}
        self.frais_lot = l["frais"] or 0
        self.form = Formulaire([
            {"cle": "plateforme", "libelle": "Plateforme", "type": "liste", "valeur": r.get("plateforme") or "",
             "options": ["", "2ememain.be", "Vinted", "Facebook Marketplace", "eBay", "Leboncoin", "Vente directe", "Autre"]},
            {"cle": "url", "libelle": "Adresse de l'annonce", "valeur": r.get("url_annonce")},
            {"cle": "prix", "libelle": "Prix de vente (€)", "valeur": montant_affiche(r.get("prix_vente"))},
            {"cle": "frais_plateforme", "libelle": "Frais de plateforme (€)", "valeur": montant_affiche(r.get("frais_plateforme") or 0)},
            {"cle": "autres_frais", "libelle": "Autres frais, envoi compris (€)", "valeur": montant_affiche(r.get("autres_frais") or 0)},
            {"cle": "date_vente", "libelle": "Date de vente", "valeur": format_date_fr(r.get("date_vente")) or datetime.now().strftime("%d/%m/%Y")},
            {"cle": "vendu", "libelle": "L'argent est réellement encaissé", "type": "case", "valeur": l["statut"] == "vendu"}], 2)
        self.net = texte("", "nom")
        self.ajouter(texte(l["nom"], "section"), self.form, self.net)
        for c in ("prix", "frais_plateforme", "autres_frais"):
            self.form.champs[c].textChanged.connect(self._calculer)
        self._calculer()

    def _calculer(self, *_):
        v = self.form.valeurs()
        try:
            net = calcul_montant_net(parse_montant(v["prix"]), parse_montant(v["frais_plateforme"] or 0), parse_montant(v["autres_frais"] or 0),
                                     self.frais_lot) if v["prix"] else None
            self.net.setText(f"Montant net : {euros(net) if net is not None else '—'}")
        except ValueError:
            self.net.setText("Montant net : saisie invalide")

    def valider(self):
        v = self.form.valeurs()
        self.depot.enregistrer_revente(self.lid, prix_vente=v["prix"], frais_plateforme=v["frais_plateforme"], autres_frais=v["autres_frais"],
                                       plateforme=v["plateforme"] or None, url_annonce=v["url"] or None,
                                       date_vente=date_saisie(v["date_vente"]), vendu=v["vendu"])
        return True


# -------------------------------------------------------------------- coffre
def ouvrir_coffre(parent, depot: Depot) -> bool:
    """Ouvre le coffre, en demandant la phrase secrète si nécessaire. False si l'utilisateur renonce."""
    coffre = CoffreSecrets(depot.base)
    if coffre.etat() == "ouvert" or (coffre.etat() == "vide" and protection_systeme_disponible()):
        return True
    if coffre.etat() == "vide":
        return bool(DialoguePhrase(parent, depot).afficher())
    while True:
        phrase, ok = QInputDialog.getText(parent, "Coffre verrouillé", "Phrase secrète :", QLineEdit.EchoMode.Password)
        if not ok:
            return False
        try:
            coffre.deverrouiller(phrase)
            return True
        except ErreurSecret as e:
            Messages.alerte(parent, "Coffre verrouillé", str(e))


class DialoguePhrase(Dialogue):
    def __init__(self, parent, depot: Depot):
        super().__init__(parent, "Phrase secrète", 560)
        self.coffre, systeme = CoffreSecrets(depot.base), protection_systeme_disponible()
        champs = [{"cle": "a", "libelle": "Phrase secrète", "type": "secret"},
                  {"cle": "b", "libelle": "La même, une seconde fois", "type": "secret"}]
        if systeme:
            champs.append({"cle": "exiger", "libelle": "Me la demander à chaque ouverture", "type": "case"})
        self.form = Formulaire(champs)
        self.ajouter(texte("Elle permet de relire ton profil sur un autre ordinateur, après une restauration ou avec la version portable. "
                           f"Au moins {LONGUEUR_MINI} caractères. Si tu l'oublies, personne ne peut la retrouver.", "doux"), self.form)

    def valider(self):
        v = self.form.valeurs()
        if self.form.champs["a"].text() != self.form.champs["b"].text():
            raise ErreurMetier("Les deux phrases sont différentes.")
        self.coffre.definir_phrase(self.form.champs["a"].text(), v.get("exiger", True))
        return True


class DialogueProfil(Dialogue):
    def __init__(self, parent, depot: Depot):
        super().__init__(parent, "Mon profil", 680)
        self.profil = Profil(depot)
        p = self.profil.lire()
        self.form = Formulaire([{"cle": c, "libelle": l, "valeur": p.get(c, "Belgique" if c == "pays" else "")}
                                for c, l in CHAMPS_PROFIL.items()], 2)
        self.ajouter(texte("Ces données préremplissent les formulaires que tu ouvres. Elles sont chiffrées et n'apparaissent ni dans les "
                           "journaux, ni dans les exports. Laisse vide ce que tu ne veux pas donner.", "doux"), self.form)
        self.barre.insertWidget(0, bouton("Effacer le profil", self._effacer, "danger"))

    def _effacer(self):
        if Messages.question(self, "Effacer le profil", "Effacer définitivement le profil enregistré ?"):
            self.profil.effacer()
            self.resultat = True
            self.accept()

    def valider(self):
        self.profil.enregistrer(self.form.valeurs())
        return True


class DialogueSource(Dialogue):
    def __init__(self, parent, depot: Depot, sid: int | None = None):
        super().__init__(parent, "Source de concours", 660)
        self.depot, self.sid = depot, sid
        s = depot.source(sid) if sid else {}
        self.form = Formulaire([
            {"cle": "nom", "libelle": "Nom *", "valeur": s.get("nom")},
            {"cle": "url", "libelle": "Adresse *", "valeur": s.get("url")},
            {"cle": "type", "libelle": "Type", "type": "liste", "options": ["Flux RSS", "Page de liste"],
             "valeur": "Page de liste" if s.get("type") == "page" else "Flux RSS"},
            {"cle": "motif_liens", "libelle": "Partie commune des liens, pour une page (exemple : /concours/)", "valeur": s.get("motif_liens")},
            {"cle": "fiabilite", "libelle": "Fiabilité, de 0 à 100", "valeur": s.get("fiabilite", 50)},
            {"cle": "analyser_pages", "libelle": "Ouvrir et analyser chaque page de concours", "type": "case", "valeur": s.get("analyser_pages", 1)},
            {"cle": "actif", "libelle": "Source active", "type": "case", "valeur": s.get("actif", 1)},
            {"cle": "description", "libelle": "Description", "type": "multi", "valeur": s.get("description"), "hauteur": 2}])
        if sid:
            self.form.champs["type"].setEnabled(False)
        self.ajouter(texte("Le fichier robots.txt de chaque site est toujours respecté.", "doux"), self.form)

    def valider(self):
        v = self.form.valeurs()
        fiab = entier_saisie(v["fiabilite"], "Fiabilité", 0) or 0
        if fiab > 100:
            raise ErreurMetier("La fiabilité doit être comprise entre 0 et 100.")
        communs = dict(motif_liens=v["motif_liens"] or None, fiabilite=fiab, description=v["description"] or None,
                       analyser_pages=int(v["analyser_pages"]), actif=int(v["actif"]))
        if self.sid:
            self.depot.modifier_source(self.sid, nom=v["nom"], url=v["url"], **communs)
            return self.sid
        return self.depot.ajouter_source(v["nom"], "page" if v["type"] == "Page de liste" else "rss", v["url"], **communs)


class DialogueGuide(Dialogue):
    """Guide fourni avec Chancelio, lisible sans autre logiciel."""

    def __init__(self, parent, fichier: str):
        super().__init__(parent, "Guide", 820, 700, None)
        self.vue = QTextBrowser()
        self.vue.setOpenLinks(False)
        self.vue.anchorClicked.connect(self._lien)
        self.vue.setAccessibleName("Guide")
        self.ajouter(self.vue)
        self._charger(fichier)

    def _charger(self, fichier: str):
        chemin = chemins.RACINE_PROJET / ("licences" if fichier.endswith(".txt") else "docs") / fichier
        contenu = chemin.read_text(encoding="utf-8")
        self.vue.setPlainText(contenu) if fichier.endswith(".txt") else self.vue.setMarkdown(contenu)

    def _lien(self, url):
        if url.scheme() in ("http", "https"):
            ouvrir_url(url.toString(), self)
        elif (chemins.RACINE_PROJET / "docs" / url.fileName()).is_file():
            self._charger(url.fileName())


# ------------------------------------------------------------------- e-mails
class DialogueCourriels(Dialogue):
    def __init__(self, parent, app):
        super().__init__(parent, "E-mails des organisateurs", 980, 620, None)
        self.app, self.depot = app, app.depot
        self.tous = Formulaire([{"cle": "tous", "libelle": "Afficher aussi les messages déjà traités", "type": "case"}])
        self.tous.champs["tous"].toggled.connect(self.remplir)
        self.tableau = Tableau([("Reçu le", 95), ("Nature", 130), ("Expéditeur", 160), ("Objet", 260), ("Concours", 220), ("Avant le", 90)])
        self.tableau.choisi.connect(self._detail)
        self.detail = texte("", "doux")
        self.ajouter(self.tous, self.tableau, self.detail,
                     rangee(bouton("Voir dans Gmail", self._gmail, None, "ouvrir"), bouton("Confirmer la participation", self._confirmer),
                            bouton("Déclarer le résultat…", self._resultat), bouton("Marquer comme traité", self._traite)))
        self.remplir()

    def remplir(self, *_):
        self.messages = courriels.lister(self.depot, self.tous.valeurs()["tous"])
        self.tableau.remplir([(i, (format_date_fr(m["recu_le"][:10]), courriels.SORTES[m["sorte"]], m["domaine"], m["sujet"],
                                   m["titre"] or "À déterminer", format_date_fr(m["repondre_avant"])), "echeance" if m["alertes"] else None)
                              for i, m in enumerate(self.messages, 1)])

    def _m(self):
        i = self.tableau.id()
        return self.messages[i - 1] if i and i <= len(self.messages) else None

    def _detail(self):
        m = self._m()
        self.detail.setText(f"« {m['extrait'] or ''} »" + "".join(f"\nAttention : {courriels.ALERTES[a]}" for a in m["alertes"]) if m else
                            "Choisis un message." if self.messages else "Aucun message à regarder.")

    def _agir(self, action):
        m = self._m()
        if m:
            try:
                action(m)
            except ErreurMetier as e:
                Messages.alerte(self, "Action impossible", str(e))
            self.remplir()
            self.app.rafraichir()

    def _gmail(self):
        if self._m():
            ouvrir_url(courriels.lien_gmail(self._m()["id_message"]), self)

    def _confirmer(self):
        self._agir(lambda m: courriels.confirmer(self.depot, m))

    def _traite(self):
        self._agir(lambda m: courriels.terminer(self.depot, m["id_message"]))

    def _resultat(self):
        def action(m):
            if not m["participation_id"]:
                raise ErreurMetier("Concours incertain : déclare le résultat depuis « Mes participations ».")
            if m["alertes"] and not Messages.question(self, "Message à contrôler", "\n".join(courriels.ALERTES[a] for a in m["alertes"]) +
                                                      "\n\nAs-tu vérifié ce message ?"):
                return
            preuve = f"E-mail de {m['domaine']} du {format_date_fr(m['recu_le'][:10])} : {m['sujet']}\n{m['extrait']}"
            if DialogueResultat(self, self.depot, m["participation_id"], "Gagné" if m["sorte"] == "gain" else "Perdu", preuve,
                                m["repondre_avant"]).afficher():
                courriels.terminer(self.depot, m["id_message"])
        self._agir(action)


# ------------------------------------------------------------------------ IA
class DialogueIA(Dialogue):
    AIDES = {"desactivee": "Aucun texte n'est transmis.",
             "locale": "Gratuit et sans envoi sur Internet. Ollama doit être installé : voir le guide.",
             "en_ligne": "Le texte public du concours est envoyé à ce service. Certains services sont payants : vérifie ses tarifs avant."}

    def __init__(self, parent, depot: Depot):
        super().__init__(parent, "IA facultative", 640)
        self.depot, self.ia = depot, ia.AssistantIA(depot)
        cle = "Clé (laisser vide pour garder l'actuelle)" if self.ia.cle_enregistree else "Clé du service"
        self.form = Formulaire([
            {"cle": "mode", "libelle": "Mode", "type": "liste", "options": list(ia.MODES.values()), "valeur": ia.MODES[self.ia.mode]},
            {"cle": "modele", "libelle": "Modèle", "valeur": depot.parametre("ia_modele")},
            {"cle": "adresse", "libelle": "Adresse du service", "valeur": depot.parametre("ia_adresse")},
            {"cle": "cle", "libelle": cle, "type": "secret"},
            {"cle": "maxi", "libelle": "Demandes par jour, maximum", "valeur": depot.parametre("ia_max_jour")}])
        self.b_detecter = bouton("Détecter les modèles installés", self._detecter)
        self.b_oublier = bouton("Effacer la clé", self._oublier)
        self.aide = texte("", "doux")
        self.ajouter(texte("Chancelio fonctionne entièrement sans IA. Si tu l'actives, elle lit le texte public d'un concours et propose les "
                           "informations manquantes, avec la phrase qui les prouve. Tu décides toujours. Ton profil, tes participations et "
                           "tes e-mails ne lui sont jamais transmis.", "doux"), self.form, self.aide, rangee(self.b_detecter, self.b_oublier, bouton("Lire le guide", lambda: DialogueGuide(
                         self, "IA_FACULTATIVE.md").afficher())))
        self.form.champs["mode"].currentTextChanged.connect(self._etat)
        self._etat()

    def _mode(self):
        return next(k for k, v in ia.MODES.items() if v == self.form.valeurs()["mode"])

    def _etat(self, *_):
        m = self._mode()
        self.form.champs["modele"].setEnabled(m != "desactivee")
        for c in ("adresse", "cle", "maxi"):
            self.form.champs[c].setEnabled(m == "en_ligne")
        self.b_detecter.setEnabled(m == "locale")
        self.b_oublier.setEnabled(self.ia.cle_enregistree)
        self.aide.setText(self.AIDES[m])

    def _detecter(self):
        try:
            modeles = self.ia.modeles_locaux()
        except ErreurMetier as e:
            Messages.alerte(self, "Ollama", str(e))
            return
        if not modeles:
            Messages.info(self, "Ollama", "Aucun modèle n'est installé.")
            return
        choix, ok = QInputDialog.getItem(self, "Ollama", "Modèle à utiliser :", modeles, 0, False)
        if ok:
            self.form.definir("modele", choix)

    def _oublier(self):
        self.ia.oublier_cle()
        self._etat()

    def valider(self):
        m, v = self._mode(), self.form.valeurs()
        if m == "en_ligne":
            if not v["maxi"].isdigit() or not 1 <= int(v["maxi"]) <= 500:
                raise ErreurMetier("Nombre de demandes par jour : entre 1 et 500.")
            if v["cle"] and not ouvrir_coffre(self, self.depot):
                return None
        self.ia.configurer(m, v["modele"], v["adresse"], v["cle"])
        if m == "en_ligne":
            self.depot.definir_parametre("ia_max_jour", v["maxi"])
        return True


class DialoguePropositions(Dialogue):
    def __init__(self, parent, app):
        super().__init__(parent, "Propositions de l'IA", 920, 560, None)
        self.app, self.depot = app, app.depot
        self.tableau = Tableau([("Concours", 380), ("Information", 180), ("Proposition", 150), ("Remarque", 140)])
        self.tableau.choisi.connect(self._detail)
        self.detail = texte("", "doux")
        self.ajouter(self.tableau, self.detail, rangee(
            bouton("Accepter", lambda: self._agir(ia.accepter), "principal"), bouton("Refuser", lambda: self._agir(ia.refuser)),
            bouton("Ouvrir le règlement", self._ouvrir, None, "ouvrir")))
        self.remplir()

    def remplir(self):
        self.lignes = {p["id"]: p for p in ia.lister(self.depot)}
        self.tableau.remplir([(i, (p["titre"], ia.CHAMPS[p["champ"]], ia.libelle_valeur(p["champ"], p["valeur"]),
                                   "Contredit la fiche" if p["contredit"] else ""), "echeance" if p["contredit"] else None)
                              for i, p in self.lignes.items()])

    def _detail(self):
        p = self.lignes.get(self.tableau.id())
        self.detail.setText(f"Phrase du règlement : « {p['citation']} »" if p else
                            "Choisis une proposition." if self.lignes else "Aucune proposition à vérifier.")

    def _agir(self, action):
        if self.tableau.id() in self.lignes:
            try:
                action(self.depot, self.tableau.id())
            except ErreurMetier as e:
                Messages.alerte(self, "Action impossible", str(e))
            self.remplir()
            self.app.rafraichir()

    def _ouvrir(self):
        p = self.lignes.get(self.tableau.id())
        if p:
            ouvrir_url(p["url_reglement"] or p["url"], self)
