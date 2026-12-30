# Connecter ton compte Google

Cette connexion est facultative et gratuite. Elle permet à Chancelio de retrouver les e-mails des organisateurs auprès
desquels tu as participé : confirmations, demandes de validation et gains possibles.

Chancelio **lit seulement**. Il ne peut ni envoyer, ni modifier, ni supprimer un message, et il n'ouvre aucun lien.
Ton mot de passe reste chez Google.

## 1. Créer ton accès (une seule fois)

Les noms des boutons peuvent légèrement changer chez Google.

1. Ouvre <https://console.cloud.google.com/auth/overview/personal> avec **le compte Gmail à lire**. Cette page crée un projet
   en mode **Personal** (« Personnel »), réservé à ton propre compte et sans validation par Google. Seul le compte qui crée
   l'accès pourra se connecter, et ce mode est définitif pour ce projet.
2. Laisse Google créer un nouveau projet, puis choisis le type **Application de bureau** (« Desktop app »).
3. Termine la création et télécharge le fichier **JSON** de l'accès. S'il n'est pas proposé, il se trouve dans
   <https://console.cloud.google.com/auth/clients>. Ne l'envoie à personne et ne le publie jamais.
4. Ouvre <https://console.cloud.google.com/apis/library/gmail.googleapis.com>, vérifie que **le même projet** est sélectionné en
   haut, puis clique sur **Activer** (si ce n'est pas déjà fait).

Aucun moyen de paiement n'est nécessaire pour cet usage. Si Google demande une carte bancaire, arrête-toi là.

### Si le mode « Personal » n'est pas proposé

Choisis **Externe**, puis l'état **En production**. Google affichera « application non validée » à la connexion : c'est normal pour
ton propre accès. Évite l'état « Test » : la connexion y expire après 7 jours.

## 2. Connecter Chancelio

1. **Paramètres → Mon compte Google… → 1. Choisir le fichier d'accès Google…**
2. Clique sur **2. Connecter mon compte**. Ton navigateur s'ouvre.
3. Choisis ton compte et accepte la **lecture des e-mails**. Si une case est proposée, coche-la.
4. Reviens dans Chancelio. Tu peux supprimer le fichier JSON téléchargé : l'accès est dans le coffre chiffré.

## 3. Ce que fait Chancelio

| Message | Action |
|---|---|
| Confirmation du site de l'organisateur, authentifiée par Gmail | La participation passe en « confirmée », avec la preuve |
| Confirmation d'un autre expéditeur | À contrôler par toi |
| Demande de validation | Signalée ; tu ouvres toi-même le message |
| Gain possible | Signalé en priorité, avec le délai de réponse s'il est écrit. **Jamais enregistré sans toi** |

Les messages reconnus sont dans **Mes participations → E-mails des organisateurs…**.

**Méfie-toi des faux gains** : un vrai lot ne se paie pas. Ne donne jamais un code, un mot de passe ou un numéro de carte.

La lecture a lieu toutes les 6 heures quand l'application est ouverte. Le délai se règle dans **Paramètres** (0 = jamais).

## 4. Données conservées

- L'accès Google est chiffré dans le coffre.
- Pour un message utile : date, nature, domaine de l'expéditeur, objet et une phrase, sans ton nom ni ton adresse.
- Pour un autre message d'un organisateur : seulement son numéro, pour ne pas le relire.

**Déconnecter et effacer l'accès** annule l'autorisation et efface ces traces. Les anciennes sauvegardes gardent l'accès sous forme
chiffrée, mais il ne fonctionne plus une fois annulé. Contrôle possible sur <https://myaccount.google.com/connections>.

## Autres messageries

Outlook et Hotmail ne sont pas pris en charge : Microsoft demande un annuaire Azure pour créer l'accès.
