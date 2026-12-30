# sitecustomize de la version Windows : Chancelio.exe est le pythonw.exe officiel, signé par son éditeur et non modifié.
# Ouvert seul (double-clic), il se relance avec le programme.
import os
import sys

if len(sys.orig_argv) == 1 and os.path.basename(sys.executable).lower() == "chancelio.exe":
    import subprocess
    ici = os.path.dirname(sys.executable)
    subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ici, "programme", "main.pyw")], cwd=ici)
    os._exit(0)
