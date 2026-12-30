"""Point d'entrée de Chancelio.

--formulaire : fenêtre de participation assistée (ouverte par l'application)
--ancienne   : interface de la version 1.0
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    if "--formulaire" in sys.argv:
        from concours.bureau.fenetre_formulaire import lancer
        sys.exit(lancer())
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
        from concours.bureau.application import lancer
        sys.exit(lancer())
