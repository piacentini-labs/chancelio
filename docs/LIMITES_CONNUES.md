# Limites connues

Chancelio 0.2.0 est une version de développement.

Ce qui fonctionne est testé ; ce qui suit est volontairement limité ou reste à développer.

## Découverte
- La découverte n'est **pas exhaustive** : elle lit uniquement les sources configurées (pages belges et flux fournis dans `config/sources_defaut.json`)
  et les adresses que tu ajoutes. Aucun moteur de recherche n'est interrogé (pas d'API gratuite fiable disponible).
- L'analyse des pages repose sur des mots-clés français. Elle peut se tromper (date limite, valeur, organisateur) ;
  la fiche du concours permet de tout corriger. En cas de doute, elle répond « inconnu » plutôt que de deviner.
- Les règlements **PDF** sont lus grâce à `pypdf` (40 premières pages). Un PDF numérisé en image reste illisible.
- « Belgique : probable » signifie que seule la source est belge : le règlement doit encore être vérifié.
- Beaucoup d'annonces mènent à Facebook ou Instagram : leurs conditions ne sont pas lues automatiquement.
- Les pages construites entièrement en JavaScript (sans HTML initial) sont peu ou pas analysables.
- Les agrégateurs renvoient souvent vers des formulaires de partenaires publicitaires (collecte de données
  marketing) : lis les accords avant de participer.

## Participation automatisée
- Seule la méthode « formulaire web simple » (envoi HTTP d'un formulaire HTML) est prise en charge.
- Elle ne s'applique qu'aux concours dont le règlement autorise **explicitement** l'automatisation et que tu
  as vérifiés : en pratique, très peu de concours. La grande majorité passera par « À faire toi-même ».
- Les formulaires en JavaScript, en plusieurs étapes, avec captcha, connexion, fichier, question ou choix
  multiple ne sont jamais automatisés (renvoi en manuel).
- La détection de confirmation se fait sur le texte de la réponse ; sinon le statut reste « À vérifier ».

## Divers
- La découverte automatique périodique ne fonctionne que **pendant que l'application est ouverte**.
- Les notifications demandent que Chancelio reste ouvert, au besoin près de l'horloge.
- L'interface n'a pas encore été essayée avec un lecteur d'écran, ni sur un bureau Linux réel.
- « Tout supprimer » n'efface pas les copies placées ailleurs (support externe, sauvegarde de l'ordinateur).
- Interface en français uniquement.
- Sans phrase secrète, le profil ne peut être relu que sur l'ordinateur et le compte d'origine.
- Le trousseau Linux est testé avec un trousseau simulé, pas encore sur un bureau Linux réel.

## E-mails
- Google seulement. Les phrases reconnues sont en français, néerlandais et anglais ; un message inhabituel peut être manqué.
- Un message envoyé par un prestataire sous un autre nom que l'organisateur n'est pas trouvé.
- Les messages classés comme indésirables par Gmail ne sont pas lus.

## IA facultative
- Une proposition dont la phrase n'est pas retrouvée mot pour mot est rejetée, même si elle est juste.
- L'IA ne lit que le texte déjà enregistré par Chancelio. Elle ne lit ni les images, ni Facebook ou Instagram.
- Elle n'aide pas à remplir les formulaires.

## Participation assistée
- La reconnaissance des champs couvre le français, le néerlandais et l'anglais. Un champ douteux est laissé vide.
- Une date de naissance sans format indiqué est écrite JJ/MM/AAAA : à vérifier.
- Les sites qui bloquent les navigateurs intégrés doivent être ouverts avec « Ouvrir le concours ».
- Facebook et Instagram restent manuels.

## Versions compilées
- L'installateur Windows n'est pas signé : le Contrôle intelligent des applications de Windows 11 peut le bloquer. La version portable fonctionne
  avec cette protection. Dans les deux versions, `Chancelio.exe` garde l'icône de Python ; la fenêtre et les raccourcis ont celle de Chancelio.
- Linux : les versions sont contrôlées sous Ubuntu 24.04 (x86_64, glibc). Elles demandent un système aussi récent. Pas de version ARM.
- L'AppImage demande `libfuse2`. Sinon, prends la version portable.
- Linux : le trousseau du système n'est pas utilisé par les versions compilées ; une phrase secrète protège le profil.
- Certains Ubuntu bloquent l'isolation du navigateur intégré : la participation assistée est alors refusée, jamais ouverte sans protection.
- Aucune mise à jour automatique.
