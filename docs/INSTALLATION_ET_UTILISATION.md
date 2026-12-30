# Installation et utilisation

## 1. Installation

Il faut Python 3.10 ou plus récent et les bibliothèques gratuites de `requirements.txt` :

```
py -m pip install -r requirements.txt
```

Les futures versions compilées contiendront déjà tout.

Sur un autre PC sans Python : installer gratuitement Python depuis https://www.python.org/downloads/
(laisser cochée l'option « tcl/tk and IDLE »).

## 2. Lancement

Double-cliquez sur `Lancer_ConcoursAutomatises.bat`. Le script cherche un Python complet
(avec Tkinter et SQLite) puis ouvre l'application sans fenêtre console.

Au **premier lancement**, le dossier `donnees\` est créé automatiquement :

| Élément | Emplacement |
|---|---|
| Base SQLite | `donnees\concours.db` |
| Sauvegardes (quotidiennes + manuelles) | `donnees\sauvegardes\` |
| Journal technique (sans secrets) | `donnees\journaux\application.log` |
| Exports CSV / JSON | `donnees\exports\` |

Fermer puis relancer l'application ne perd aucune donnée.

## 3. Premières actions

1. **Paramètres** : vérifiez le pays (Belgique), les limites et la fréquence de découverte automatique.
2. **Tableau de bord → Lancer la découverte** : les sources actives sont lues (par défaut
   *Face à la crise — Concours Belgique* et *Concours.fr*). La barre d'état indique l'avancement ;
   l'interface reste utilisable pendant la recherche.
3. **Découverte des concours** : la liste est triée par score d'intérêt. Filtres : type de lot, valeur,
   échéance, organisateur, mode de participation, confiance, catégorie, statut.
4. **À faire manuellement** : sélectionnez une tâche → **Ouvrir le concours** (navigateur), suivez les étapes,
   puis **J'ai participé…** ou **Marquer comme traité**. Une tâche reste dans la liste jusqu'à ce que vous la
   traitiez ou que le concours expire.
5. Ajoutez vos propres trouvailles : **Ajouter une URL…** ou **Importer un fichier TXT/CSV…**
   (TXT : une URL par ligne ; CSV : colonne `url`, et facultativement `titre`).

## 4. Les trois catégories

| Catégorie | Signification | Où ? |
|---|---|---|
| Automatisation autorisée | Règlement vérifié **par vous**, automatisation explicitement autorisée, gratuit, ouvert aux Belges, aucun obstacle humain | onglet *Automatisation autorisée* |
| Manuel | Un obstacle impose une action humaine (captcha, question, réseau social, consentement, robots interdits, règlement défavorable…) | onglet *À faire manuellement* |
| À vérifier | Conditions inconnues (règlement non vérifié, gratuité ou éligibilité belge non confirmée) | onglet *À faire manuellement* (motif « Règlement à lire ») |

Les concours payants ou réservés à un autre pays sont gardés mais marqués « Non éligible » (masqués par défaut).

## 5. Faire passer un concours en « Automatisation autorisée »

Ce n'est possible que si **le règlement l'autorise noir sur blanc** (c'est rare). Dans la fiche du concours :

1. Onglet *Concours* : Gratuit = Oui, Ouvert aux résidents belges = Oui, nombre de participations autorisées.
2. Onglet *Règlement et conditions* : cochez « J'ai lu le règlement… », Automatisation = « Autorisée
   (explicitement) », Méthode = « Formulaire web », et cochez « Mon consentement » si le formulaire demande
   d'accepter le règlement. Laissez décochés captcha, questions, etc. seulement s'ils sont réellement absents.
3. Renseignez **Paramètres → Mon profil de participant** (chiffré, jamais en clair).
4. Onglet *Automatisation autorisée* : **Simuler (sans envoi)** pour voir le formulaire qui serait rempli,
   puis **Participer (sélection)**.

Avant chaque envoi, l'application recontrôle tout. Elle n'envoie rien et renvoie le concours vers l'onglet
manuel si : captcha, champ obligatoire inconnu, case de consentement non autorisée, mot de passe demandé,
robots.txt défavorable, limite atteinte. Une réponse sans message de confirmation reconnu donne le statut
« À vérifier » (jamais « Confirmée »). Pour un message de confirmation particulier, renseignez
« Texte de confirmation attendu » dans la fiche.

## 6. Participations et résultats

- **Confirmée** exige une confirmation reçue ou une référence.
- **Gagnée** exige une preuve (e-mail de l'organisateur, courrier, référence, publication officielle).
  Le lot est alors créé automatiquement dans *Lots et revente* (statut « À recevoir »).
- Une participation **À vérifier** bloque tout nouvel envoi automatique sur ce concours.
- Le nombre de participations autorisées (au total / par jour / par semaine) est appliqué partout.

## 7. Lots et revente

- *Valeur commerciale* et *revente estimée* sont des valeurs **théoriques**, jamais comptées comme de l'argent.
- Seule une vente marquée « Vente conclue » compte dans **Argent réellement encaissé**.
- Montant net = prix − frais de plateforme − autres frais (envoi…) − frais du lot (port, taxe payés pour le recevoir).

## 8. Sécurité et fiabilité

- **ARRÊT D'URGENCE** (bouton rouge, bas à droite) : interrompt immédiatement découverte, actualisation et
  participations ; reste actif après redémarrage jusqu'à sa désactivation.
- Une découverte interrompue (arrêt, fermeture, coupure réseau) reprend avec **Reprendre la file**.
- Une source indisponible n'empêche pas les autres d'être lues ; l'erreur est visible dans *Paramètres → Sources*.
- Réseau coupé ≠ page disparue ≠ concours terminé : une coupure ne modifie rien, une page en erreur passe en
  « Inaccessible », une page annonçant la fin passe en « Terminé ».
- Sauvegarde automatique quotidienne (20 dernières conservées) ; **Restaurer une sauvegarde…** fait d'abord
  une copie de sécurité de l'état actuel.

## 9. Participation assistée et coffre

1. **Paramètres → Mon profil de participant** : prénom, nom et e-mail au minimum.
2. **À faire manuellement → Participer avec mon profil…** : la page du concours s'ouvre dans Chancelio.
3. Choisis toi-même les cookies, puis clique sur **Préremplir avec mon profil**.
4. Vérifie, réponds aux questions, lis et coche les accords, puis envoie toi-même le formulaire.
5. Clique sur **J'ai envoyé ma participation**. Elle est « confirmée » si le site affiche un message reconnu, sinon « à vérifier ».

Chancelio ne clique jamais sur « Envoyer », ne coche aucune case et ne répond à aucune question. Les publicités
facultatives déjà cochées sont décochées. Aucun cookie n'est conservé après la fermeture.

**Paramètres → Phrase secrète du coffre…** : nécessaire pour relire le profil sur un autre ordinateur. Une phrase oubliée
ne peut pas être retrouvée ; il faut alors effacer le profil et le saisir à nouveau.

## 10. Tests

`Lancer_tests.bat` exécute les 179 tests dans un dossier temporaire (vos données ne sont jamais touchées ;
les tests réseau utilisent un serveur local, aucun site réel n'est contacté).

## 11. Dépannage

| Problème | Solution |
|---|---|
| « Python introuvable » | Installer Python 3.10+ depuis python.org |
| Une source est en erreur | *Paramètres → Sources* : voir « Résultat » ; elle sera réessayée à la découverte suivante |
| Rien ne se passe au clic sur « Lancer » | L'arrêt d'urgence est peut-être actif (bandeau rouge) |
| Erreur inattendue | Détails dans `donnees\journaux\application.log` |
