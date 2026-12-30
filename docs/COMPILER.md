# Compiler Chancelio

Chaque système compile ses propres versions. Les fichiers sont créés dans `Distributions/<version>/`, à côté du dossier du code, avec leurs
empreintes dans `SHA256SUMS.txt`.

| Système | Fichiers |
|---|---|
| Windows 10 ou 11 | `…-Windows-installateur.exe` et `…-Windows-portable.zip` |
| Linux x86_64 (glibc 2.39 ou plus récente si compilé sous Ubuntu 24.04) | `….AppImage` et `…-portable.tar.gz` |

## Windows

1. Python 3.13 et [Inno Setup 6](https://jrsoftware.org/isdl.php).
2. Dans ce dossier :

```
py -3.13 -m venv ..\venv
..\venv\Scripts\python -m pip install -r requirements.txt
..\venv\Scripts\python outils\construire.py
```

Rien n'est compilé : le script réunit le Python officiel, les bibliothèques et le code. `Chancelio.exe` est le `pythonw.exe` officiel, signé par
la Python Software Foundation et non modifié. Le Contrôle intelligent des applications de Windows 11 peut ainsi rester actif. L'installateur,
lui, n'est pas signé.

## Linux (Ubuntu 24.04)

1. `sudo apt install python3-venv squashfs-tools`
2. Un démarreur AppImage : `runtime-x86_64`, fourni par https://github.com/AppImage/type2-runtime
3. Dans ce dossier :

```
python3 -m venv ~/chancelio-venv
~/chancelio-venv/bin/pip install -r requirements.txt -r requirements-compilation.txt
CHANCELIO_DEMARREUR_APPIMAGE=~/runtime-x86_64 ~/chancelio-venv/bin/python outils/construire.py
```

## Contrôler une version compilée

L'autocontrôle ouvre les neuf rubriques, vérifie le coffre et préremplit une page d'essai locale. Aucun site n'est contacté. Donne toujours un
dossier de données vide avec `CONCOURS_HOME` :

```
set CONCOURS_HOME=%TEMP%\essai-chancelio
Chancelio.exe programme\main.pyw --verifier %TEMP%\rapport.json
```

Le rapport doit contenir `"reussi": true`. Sous Linux : `./chancelio --verifier rapport.json`, avec un compte ordinaire, pas `root`.

## Avant de publier

- Augmente `VERSION` dans `concours/__init__.py`. Garde le même `AppId` dans `outils/construction/windows.iss`, sinon les mises à jour ne
  remplacent plus l'ancienne version.
- Lance les tests, compile, puis contrôle les quatre fichiers.
- Si une nouvelle fonction utilise un autre module de Qt, ajoute-le dans `outils/construction/composants_qt.py`.
- Garde le dossier `licences` et les bibliothèques Qt en fichiers séparés : la licence LGPL l'exige.
