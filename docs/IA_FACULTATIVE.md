# IA facultative

Chancelio fonctionne **entièrement sans IA**. Elle est désactivée au départ.

Si tu l'actives, elle lit le texte public d'un concours et propose les informations manquantes : gratuité, ouverture à la
Belgique, date limite, valeur, organisateur, interdiction des robots.

- Chaque proposition cite une phrase du règlement. Chancelio vérifie que la phrase existe et qu'elle dit bien cela.
- **Tu acceptes ou tu refuses.** Rien n'est modifié sans toi.
- Elle ne peut pas rendre participable un concours que Chancelio a écarté, ni autoriser un envoi automatique.
- Ton profil, tes participations et tes e-mails ne lui sont jamais transmis.

## Choix 1 : sur ton ordinateur (gratuit, conseillé)

Le texte reste sur ton ordinateur.

1. Installe Ollama depuis <https://ollama.com/download>. Prévois environ 4 Go, plus la place du modèle.
2. Ouvre un terminal et télécharge un modèle, par exemple `ollama pull qwen3.5:4b` (3 à 4 Go) ou, pour un ordinateur
   plus modeste, `ollama pull qwen3.5:2b` (environ 3 Go).
3. Dans Chancelio : **Paramètres → Général → Régler l'IA… → Sur cet ordinateur**, puis **Détecter les modèles installés** et **Enregistrer**.

Sans carte graphique dédiée, la lecture d'un règlement peut prendre plusieurs minutes. Les modèles « cloud » d'Ollama sont
refusés, car ils envoient le texte sur Internet.

## Choix 2 : service en ligne avec ta clé

Tout service proposant une interface compatible « chat/completions » peut convenir. Indique son adresse (elle se termine souvent
par `/v1`), le modèle et ta clé.

- Le texte public du concours est envoyé à ce service, selon ses conditions.
- **Certains services sont payants.** Vérifie les tarifs avant. Chancelio limite le nombre de demandes par jour (30 au départ).
- La clé est gardée dans le coffre chiffré et n'est envoyée qu'à l'adresse pour laquelle tu l'as saisie.

## Utilisation

Dans **Découverte** : **Lire la sélection avec l'IA** ou **Lire les concours incomplets** (10 au maximum à la fois), puis
**Propositions à vérifier**.
