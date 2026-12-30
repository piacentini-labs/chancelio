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

from concours.interface.app import lancer  # noqa: E402

if __name__ == "__main__":
    lancer()
