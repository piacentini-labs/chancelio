# Ajouter une source de concours

Une source est un endroit public où l'application va chercher de nouveaux concours.
Deux types sont pris en charge, sans clé API ni abonnement.

## Avant d'ajouter une source

- La page doit être **publique** (sans connexion) et son utilisation automatisée ne doit pas être interdite par
  les conditions du site. L'application lit toujours `robots.txt` et refuse les pages qu'il interdit.
- Préférez un **flux RSS** : c'est le format prévu pour être lu par des programmes.
- Astuce : beaucoup de sites WordPress ont un flux à l'adresse `…/feed/`, ou par catégorie
  `…/category/<nom>/feed/`.

## Depuis l'interface

*Paramètres → Sources de recherche → Ajouter une source…*

| Champ | Description |
|---|---|
| Nom | Nom affiché (unique) |
| Type | `rss` (flux RSS/Atom) ou `page` (page de liste HTML) |
| URL | Adresse du flux ou de la page |
| Motif des liens | Type `page` uniquement : expression régulière qui sélectionne les liens de concours, ex. `/concours/` ou `/jeu-concours/[a-z0-9-]+/?$`. Vide = liens contenant « concours », « gagne » ou « jeu » |
| Analyse | Coché : chaque page de concours est ouverte et analysée (date limite, lot, règlement, captcha…). Décoché : le concours est créé à partir du flux seul (utile pour des flux d'actualités) |
| Active | Source lue lors des découvertes |
| Fiabilité | 0-100, intervient pour 5 points dans le score d'intérêt |

Ensuite : **Lancer cette source** pour l'essayer immédiatement. Le résultat (nombre d'éléments ou erreur)
s'affiche dans la colonne « Résultat ».

## Par fichier (sources installées au premier lancement)

`config/sources_defaut.json` est lu **une seule fois**, au premier lancement. Format :

```json
[
  {
    "nom": "Mon agrégateur",
    "type": "rss",
    "url": "https://exemple.be/category/concours/feed/",
    "actif": true,
    "fiabilite": 60,
    "analyser_pages": true,
    "description": "Pourquoi cette source est utile"
  }
]
```

Pour une installation existante, utilisez l'interface (ou supprimez `donnees\concours.db` pour repartir de
zéro — après une sauvegarde).

## Sources installées par défaut (vérifiées le 11/10/2026)

| Source | Type | État |
|---|---|---|
| Face à la crise — Concours Belgique | RSS | active ; concours belges, souvent via un formulaire partenaire |
| Concours.fr | RSS | active ; beaucoup de concours réservés à la France (classés « non éligibles » quand c'est détecté) |
| Google Actualités « concours à gagner » | RSS | **désactivée** : résultats peu ciblés, liens de redirection |

## Ajouter un type de source par programmation

Le code se trouve dans `concours/decouverte.py`, méthode `Decouverte.lire_source()` :

1. ajouter le nouveau type dans la contrainte `CHECK (type IN (...))` de la table `sources`
   (`concours/db.py`, via une **nouvelle migration** dans `MIGRATIONS`, jamais en modifiant la v1) ;
2. dans `lire_source()`, produire une liste `elements = [(url, titre, resume), ...]` ;
3. tout le reste (doublons, file reprenable, analyse, classement, tâches manuelles) est automatique.

Respectez les mêmes règles : passer par `ClientHTTP` (limites de débit, robots.txt, arrêt d'urgence),
ne jamais contourner une protection, ne jamais se connecter à un compte.
