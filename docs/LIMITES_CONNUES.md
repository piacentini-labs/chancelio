# Limites connues — version 1.0

Ce qui fonctionne est testé ; ce qui suit est volontairement limité ou reste à développer.

## Découverte
- La découverte n'est **pas exhaustive** : elle lit uniquement les sources configurées (2 flux actifs par défaut)
  et les URL que vous ajoutez. Aucun moteur de recherche n'est interrogé (pas d'API gratuite fiable disponible).
- L'analyse des pages repose sur des mots-clés français. Elle peut se tromper (date limite, valeur, organisateur) ;
  la fiche du concours permet de tout corriger. En cas de doute, elle répond « inconnu » plutôt que de deviner.
- Les règlements au format **PDF** ne sont pas lus (lien conservé, lecture manuelle).
- Les pages construites entièrement en JavaScript (sans HTML initial) sont peu ou pas analysables.
- Les agrégateurs renvoient souvent vers des formulaires de partenaires publicitaires (collecte de données
  marketing) : lisez les consentements avant de participer.

## Participation automatisée
- Seule la méthode « formulaire web simple » (envoi HTTP d'un formulaire HTML) est prise en charge.
- Elle ne s'applique qu'aux concours dont le règlement autorise **explicitement** l'automatisation et que vous
  avez vérifiés : en pratique, très peu de concours. La grande majorité passera par l'onglet manuel, comme prévu.
- Les formulaires en JavaScript, en plusieurs étapes, avec captcha, connexion, fichier, question ou choix
  multiple ne sont jamais automatisés (renvoi en manuel).
- La détection de confirmation se fait sur le texte de la réponse ; sinon le statut reste « À vérifier ».

## Divers
- La découverte automatique périodique ne fonctionne que **pendant que l'application est ouverte**.
- Les notifications sont des fenêtres locales de l'application (pas le centre de notifications Windows).
- Interface en français uniquement.
- Le profil chiffré (DPAPI) est lié à votre compte Windows : sur un autre PC ou compte, il faut le ressaisir
  (les sauvegardes de la base restent utilisables).
