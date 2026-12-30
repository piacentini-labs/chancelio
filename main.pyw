"""Point d'entrée de Chancelio.

--formulaire : fenêtre de participation assistée (ouverte par l'application)
--ancienne   : interface de la version 1.0 (depuis le code source)
--verifier F : autocontrôle, rapport écrit dans le fichier F
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
    # les programmes ouverts par Chancelio (navigateur…) doivent utiliser les bibliothèques du système
    ancien = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    os.environ.pop("LD_LIBRARY_PATH", None)
    if ancien:
        os.environ["LD_LIBRARY_PATH"] = ancien

if __name__ == "__main__":
    if "--formulaire" in sys.argv:
        from concours.bureau.fenetre_formulaire import lancer
        sys.exit(lancer())
    if "--verifier" in sys.argv:
        from concours.bureau.verification import verifier
        sys.exit(verifier(sys.argv[sys.argv.index("--verifier") + 1]))
    if "--ancienne" in sys.argv:
        if sys.platform == "win32":
            try:  # affichage net sur les écrans à haute résolution
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        from concours.interface.app import lancer
        lancer()
    else:
        try:
            from concours.bureau.application import lancer
        except OSError as e:  # dossier de données impossible à écrire (support en lecture seule)
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication(sys.argv)
            QMessageBox.critical(None, "Chancelio", f"Impossible d'écrire les données. Place Chancelio dans un dossier modifiable.\n\n{e}")
            sys.exit(1)
        sys.exit(lancer())
