"""Retire uniquement les anciens lanceurs et aperçus distribués, inchangés."""
from hashlib import sha256
from pathlib import Path

OBSOLETES = {
    "ACCES_*.cmd": "30a85e755f2bc150b4262ee6fd4732a005dab90fd3c35be2133264cb3cd0b7a7",
    "VOIR_LE_DESIGN.cmd": "f23a4e649e7ee575531c8dfbf40b62b341f4d3caf2893995af3e72223c9354ed",
    "APERCU_ASSISTANT.html": "c5915401978b45b9e198ca7307fad1ab1d02d5fc815ec2328be46dbb8557a5f4",
    "APERCU_180_JOURS.html": "807fd9ed919db5a26ab895b65c99a032ef0a760fa140fcd64d080ef59b7e6677",
    "APERCU.html": "6f25ef65908b667026e78a13c416d1c9f393c61f0dd8876a28cd2589b536b575",
    "APERCU_90_JOURS.html": "1fcebb549c51a059be3ee5b2fe5bde5fb28edcdb157988fbff5bd646c7ae212a",
    "APERCU_7_JOURS.html": "6b50f9b677e239104fb2c104827c48fd35aa00cd05cf90d6b33977f295b1b6f7",
    "APERCU_365_JOURS.html": "42318767ede71b8663cc0ce7a53acb0a189c8b4e280af4828f9bab94d111f4cc",
    "application/apps/core/management/commands/preparer_acces.py": "aab203dc940e02156ebf655cd68de24dda8edbacf4038afb1a1e1e56339b0a1f",
    "application/apps/core/management/commands/seed_demo.py": "384bb0a2a0bf95988116e1f1caceb7db527137c57269fb002dfbf614eef9f39d",
    "application/templates/components/demo_donnees.html": "dbd48995e4e67b54d335e693c8ee386f32c2ae62434a19b26e9b78df6222a1cf",
    "application/templates/demo_donnees.html": "97f01076bae774e2c7ee3e85271086824d624cde8d0c99635841e741a50acbc6",
    "application/tools/make_visual_preview.py": "a946f9b2957e90b3ffc8ca1f6be4ec035a8fbc11976eb4381fc7e29a71ab7086",
    "application/tools/capture_visual.py": "1bb7558cbb9a447c03b8a059f86cb34c6e4b84040ccaa76eaff05f9168c29ed3"
}

def nettoyer(dossier):
    dossier=dossier.resolve()
    for motif,signature in OBSOLETES.items():
        for fichier in dossier.glob(motif):
            if fichier.is_symlink() or not fichier.is_file() or not fichier.resolve().is_relative_to(dossier):
                continue
            if sha256(fichier.read_bytes()).hexdigest()==signature:
                fichier.unlink()

if __name__=='__main__':
    nettoyer(Path(__file__).resolve().parents[1])
