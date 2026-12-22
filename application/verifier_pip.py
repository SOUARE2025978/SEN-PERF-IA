"""Rétablir pip uniquement dans l'environnement virtuel actif de SEN-PERF."""
from pathlib import Path
import subprocess
import sys


def pip_disponible():
    return subprocess.run(
        [sys.executable, "-I", "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def main():
    dossier = Path(__file__).resolve().parent / ".venv"
    if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != dossier.resolve():
        sys.exit("Utilisez OUVRIR.cmd pour reparer l'environnement local de SEN-PERF.")
    if pip_disponible():
        return
    print("Restauration de pip dans .venv depuis Python...", flush=True)
    subprocess.run([sys.executable, "-I", "-m", "ensurepip", "--upgrade", "--default-pip"])
    if not pip_disponible():
        sys.exit("Impossible de restaurer pip. Reparez Python 3.12 avec les composants pip et venv, puis relancez OUVRIR.cmd.")
    print("pip est de nouveau disponible.", flush=True)


if __name__ == "__main__":
    main()
