import unittest

import aide  # noqa: F401
from concours.formulaires import Champ, choisir_option, decider, reconnaitre, valeurs

PROFIL = {"civilite": "Madame", "prenom": "Zoé", "nom": "Testeur", "email": "zoe@exemple.be", "telephone": "0470000000",
          "adresse": "Rue de l'Essai 12A bte 3", "code_postal": "6000", "ville": "Charleroi", "pays": "Belgique",
          "date_naissance": "05/03/1984"}


def faire(*champs):
    champs = [Champ(index=i, **c) for i, c in enumerate(champs)]
    return {(d.champ.nom or d.champ.libelle): d for d in decider(champs, PROFIL)}


class TestReconnaissance(unittest.TestCase):
    def test_champs_francais_neerlandais_anglais(self):
        for kw, attendu in (
            ({"libelle": "Prénom *"}, "prenom"), ({"libelle": "Voornaam"}, "prenom"), ({"nom": "firstName"}, "prenom"),
            ({"libelle": "Nom de famille"}, "nom"), ({"libelle": "Achternaam"}, "nom"), ({"libelle": "Nom et prénom"}, "nom_complet"),
            ({"libelle": "Votre adresse e-mail"}, "email"), ({"libelle": "Confirmez votre adresse e-mail"}, "email"),
            ({"nom": "field_3", "libelle": "GSM"}, "telephone"), ({"libelle": "Code postal"}, "code_postal"),
            ({"libelle": "Postcode"}, "code_postal"), ({"libelle": "Gemeente"}, "ville"), ({"libelle": "Straat"}, "rue"),
            ({"libelle": "Huisnummer"}, "numero"), ({"libelle": "Bus"}, "boite"), ({"libelle": "Land"}, "pays"),
            ({"libelle": "Date de naissance"}, "date_naissance"), ({"libelle": "Geboortedatum"}, "date_naissance"),
            ({"nom": "x", "autocomplete": "section-a given-name"}, "prenom"), ({"libelle": "Naam"}, "nom?"),
            ({"libelle": "Quelle est votre adresse e-mail ?"}, "email"),
            ({"nom": "DOB", "type": "tel"}, "date_naissance"), ({"nom": "fphone", "type": "tel"}, "telephone"),
            ({"libelle": "Code postal", "type": "tel"}, "code_postal"), ({"nom": "CIVIL", "type": "select-one"}, "civilite"),
            ({"nom": "item[41]", "type": "radio", "options": [("0", "Mme"), ("1", "M.")]}, "civilite"),
            ({"nom": "item[42]", "type": "radio", "options": [("0", "M"), ("1", "L")]}, None)):
            self.assertEqual(reconnaitre(Champ(**kw)), attendu, kw)

    def test_champs_a_ne_pas_confondre(self):
        for kw in ({"libelle": "Nom de l'entreprise"}, {"libelle": "Nom d'utilisateur Instagram"}, {"libelle": "Prénom de votre ami"},
                   {"libelle": "E-mail d'un ami", "type": "email"}, {"libelle": "Numéro de ticket"}, {"libelle": "Code promo"},
                   {"libelle": "Numéro de TVA"}, {"libelle": "Dans quelle ville se trouve l'Atomium ?", "nom": "ville"},
                   {"libelle": "Quel est le nom de notre mascotte ?", "nom": "nom"}, {"libelle": "Combien de participants ?"},
                   {"libelle": "Question subsidiaire"}, {"libelle": "Complément d'adresse"}):
            self.assertIsNone(reconnaitre(Champ(**kw)), kw)


class TestDecisions(unittest.TestCase):
    def test_adresse_separee_ou_non(self):
        d = faire({"nom": "rue"}, {"nom": "numero"}, {"nom": "boite"})
        self.assertEqual([d[k].valeur for k in ("rue", "numero", "boite")], ["Rue de l'Essai", "12A", "3"])
        self.assertEqual(faire({"nom": "rue"})["rue"].valeur, PROFIL["adresse"])

    def test_adresse_illisible_laissee(self):
        v = valeurs({"adresse": "Résidence du Parc"})
        self.assertNotIn("numero", v)

    def test_dates(self):
        d = faire({"nom": "a", "libelle": "Date de naissance", "type": "date"},
                  {"nom": "b", "libelle": "Date de naissance", "placeholder": "JJ-MM-AAAA"},
                  {"nom": "c", "libelle": "Date of birth", "placeholder": "MM/DD/YYYY"},
                  {"nom": "d", "libelle": "Date de naissance"})
        self.assertEqual([d[k].valeur for k in "abcd"], ["1984-03-05", "05-03-1984", "03/05/1984", "05/03/1984"])
        self.assertNotIn("date_iso", valeurs({"date_naissance": "31/02/1984"}))

    def test_date_en_trois_listes(self):
        jours = [("", "Jour")] + [(str(i), str(i)) for i in range(1, 32)]
        mois = [("", "Mois"), ("0", "Janvier"), ("1", "Février"), ("2", "Mars"), ("3", "Avril")]
        annees = [("", "Année")] + [(str(a), str(a)) for a in range(1980, 1990)]
        d = faire({"nom": "jour", "type": "select-one", "options": jours}, {"nom": "mois", "type": "select-one", "options": mois},
                  {"nom": "annee", "type": "select-one", "options": annees})
        self.assertEqual([d[k].valeur for k in ("jour", "mois", "annee")], ["5", "2", "1984"], "mars vaut « 2 » ici")
        self.assertEqual(faire({"nom": "jour", "type": "select-one", "options": jours})["jour"].action, "laisser")

    def test_listes(self):
        self.assertEqual(choisir_option("pays", "Belgique", [("1", "France"), ("2", "België")]), "2")
        self.assertEqual(choisir_option("civilite", "Madame", [("M", "Monsieur"), ("F", "Mevrouw")]), "F")
        self.assertIsNone(choisir_option("civilite", "", [("M", "Monsieur")]))
        self.assertIsNone(choisir_option("pays", "Belgique", [("1", "France")]))

    def test_cases_jamais_cochees(self):
        d = faire({"nom": "reglement", "type": "checkbox", "requis": True, "libelle": "J'accepte le règlement"},
                  {"nom": "news", "type": "checkbox", "coche": True, "libelle": "Je veux recevoir la newsletter"},
                  {"nom": "news2", "type": "checkbox", "libelle": "Offres de nos partenaires"},
                  {"nom": "mixte", "type": "checkbox", "requis": True, "libelle": "J'accepte le règlement et la newsletter"})
        self.assertEqual([d[k].action for k in ("reglement", "news", "news2", "mixte")], ["laisser", "decocher", "laisser", "laisser"])
        self.assertEqual(d["mixte"].sorte, "accord")

    def test_champs_laisses(self):
        d = faire({"nom": "nom", "visible": False}, {"nom": "email", "type": "email", "valeur": "autre@exemple.be"},
                  {"nom": "mdp", "type": "password"}, {"nom": "q", "type": "radio", "libelle": "Quelle couleur ?"},
                  {"nom": "motivation", "type": "textarea"}, {"nom": "photo", "type": "file"},
                  {"nom": "cp", "longueur_max": 3})
        self.assertNotIn("nom", d, "champ invisible : piège à robots")
        self.assertEqual({x.action for x in d.values()}, {"laisser"})


if __name__ == "__main__":
    unittest.main()
