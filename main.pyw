"""Point d'entrée de ConcoursAutomatisés (lancé par Lancer_ConcoursAutomatises.bat)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.platform == "win32":
    try:  # affichage net sur les écrans à haute résolution
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

if __name__ == "__main__":
    if "--formulaire" in sys.argv:
        from concours.bureau.fenetre_formulaire import lancer
        sys.exit(lancer())
    from concours.interface.app import lancer
    lancer()
