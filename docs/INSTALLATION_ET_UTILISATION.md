# Installation et utilisation

## 1. Installer et lancer

Il faut Python 3.10 ou plus récent (https://www.python.org/downloads/), puis, une seule fois, dans ce dossier :

```
py -m pip install -r requirements.txt
```

Double-clique ensuite sur `Lancer_Chancelio.bat`. Les futures versions compilées contiendront déjà tout.

`Lancer_ConcoursAutomatises.bat` ouvre l'interface de la version 1.0, avec les mêmes données. N'ouvre pas les deux en même temps.

Au premier lancement, le dossier `donnees\` est créé :

| Élément | Emplacement |
|---|---|
| Base | `donnees\concours.db` |
| Sauvegardes | `donnees\sauvegardes\` |
| Journal technique, sans secrets | `donnees\journaux\application.log` |
| Exports CSV et JSON | `donnees\exports\` |

## 2. Trouver des concours

**Recherche de concours → Lancer la recherche** lit les sources actives. L'avancement s'affiche en bas ; l'application reste utilisable.
Une recherche interrompue se poursuit avec **Reprendre la recherche interrompue**.

Pour ajouter tes trouvailles : colle une adresse, importe un fichier (TXT : une adresse par ligne ; CSV : colonne `url`, et si tu veux
`titre`) ou choisis **Saisir à la main**.

**Concours disponibles** affiche les concours en cartes. Clique sur une carte pour voir la preuve de chaque information et corriger la
fiche. Le filtre **Pays** retient les concours dont le règlement cite ce pays. **Afficher** donne accès aux concours terminés, écartés
et à la corbeille.

## 3. Participer

1. Complète ton profil : prénom, nom et e-mail au minimum.
2. Clique sur **Participer** : la page du concours s'ouvre dans Chancelio.
3. Choisis toi-même les cookies, puis clique sur **Préremplir avec mon profil**.
4. Vérifie, réponds aux questions, lis et coche les accords, puis envoie toi-même.
5. Clique sur **J'ai envoyé ma participation**. Elle est « confirmée » si le site affiche un message reconnu, sinon « à vérifier ».

Chancelio ne clique jamais sur « Envoyer », ne coche aucune case et ne répond à aucune question. Les publicités facultatives déjà cochées
sont décochées. Aucun cookie n'est conservé.

Si tu participes ailleurs, utilise **Autres actions → J'ai participé…**

## 4. Automatisation

**À faire toi-même** explique pourquoi ton intervention est nécessaire et donne les étapes.

**Envoi autorisé** ne contient que les concours dont le règlement autorise **noir sur blanc** l'envoi automatique, ce qui est rare. Dans la fiche :

1. Onglet *Modifier* : Gratuit = Oui, Ouvert aux résidents belges = Oui.
2. Onglet *Règlement* : coche « J'ai lu le règlement… », Automatisation = « Autorisée (explicitement) », Méthode = « Formulaire web ».
   Coche l'acceptation du règlement si le formulaire la demande.
3. Dans **Automatisation → Envoi autorisé** : **Simuler, sans envoi**, puis **Envoyer la sélection**.

Tout est contrôlé à nouveau avant chaque envoi. Au moindre doute, rien n'est envoyé.

## 5. Résultats et gains

- **Mes participations → Déclarer le résultat…** Un gain exige une preuve : e-mail, courrier ou publication officielle.
- **Mes gains** suit la valeur, la date limite de réclamation, la livraison et les démarches. Tu es prévenu trois jours avant la limite.
- La valeur d'un lot n'est jamais comptée comme de l'argent : seule une vente encaissée l'est.
- Un vrai gain ne se paie pas : méfie-toi des frais demandés.

## 6. Arrière-plan

Les recherches et les notifications fonctionnent tant que Chancelio est ouvert. Dans **Paramètres → Arrière-plan**, choisis la fréquence et
**Rester actif quand je ferme la fenêtre** : Chancelio reste alors près de l'horloge, avec **Quitter** dans son menu.

**Arrêt d'urgence** stoppe toutes les connexions jusqu'à ce que tu cliques sur **Reprendre**.

## 7. Données et sécurité

Dans **Paramètres → Données et sécurité** :

- **Phrase secrète** : nécessaire pour relire ton profil sur un autre ordinateur. Une phrase oubliée ne peut pas être retrouvée.
- **Sauvegarder** et **Restaurer** : une sauvegarde est aussi faite chaque jour (les 20 dernières sont gardées). Une copie est faite avant
  chaque restauration.
- **Exporter mes données** : une copie lisible de tes données.
- **Tout supprimer** : efface définitivement profil, accès, participations, gains, e-mails reconnus, journal, exports et sauvegardes de cet
  ordinateur. Les copies que tu as placées ailleurs ne sont pas touchées.

## 8. Dépannage

| Problème | Solution |
|---|---|
| Python introuvable | Installe Python, puis les bibliothèques (partie 1) |
| « Chancelio est déjà ouvert » | Regarde près de l'horloge |
| Une source est en erreur | **Recherche de concours** : colonne « Résultat ». Elle sera réessayée |
| Rien ne se lance | L'arrêt d'urgence est peut-être actif |
| Erreur inattendue | Détails dans `donnees\journaux\application.log` |
