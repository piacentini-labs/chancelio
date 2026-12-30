"""Lance chaque classe de tests dans son propre processus, plusieurs à la fois."""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TESTS = Path(__file__).resolve().parent.parent / "tests"


def lancer(cible: str):
    p = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "unittest", cible], cwd=TESTS, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return cible, p.returncode, p.stderr


if __name__ == "__main__":
    debut = time.time()
    cibles = [f"{f.stem}.{c}" for f in sorted(TESTS.glob("test_*.py"))
              for c in re.findall(r"^class (Test\w+)\(", f.read_text(encoding="utf-8"), re.M)]
    total = echecs = 0
    with ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 4) // 2))) as ex:
        for cible, code, sortie in ex.map(lancer, cibles):
            total += int((re.search(r"Ran (\d+) test", sortie) or [0, 0])[1])
            if code:
                echecs += 1
                print(f"ÉCHEC {cible}\n{sortie}")
    print(f"{total} tests, {echecs} groupe(s) en échec, {time.time() - debut:.0f} s")
    sys.exit(bool(echecs))
