"""Une restauration interrompue doit retrouver un profil cohérent après redémarrage."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
PASSERELLE = "phrase-fictive-pour-la-restauration-046"


def _moteur(profil: Path, phase: str):
    variables = os.environ.copy()
    variables.update(
        PYTHONPATH=str(RACINE / "src/backend"),
        THERESE_DATA_DIR=str(profil),
        THERESE_DB_KEY="59" * 32,
        PYTHONUTF8="1",
    )
    return subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), phase],
        env=variables, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
    )


def _resultat(processus):
    assert processus.returncode == 0, processus.stderr
    return json.loads(processus.stdout.splitlines()[-1])


@pytest.mark.parametrize("panne", ["coupure", "double", "retour", "nettoyage"])
def test_reprise_apres_redemarrage(tmp_path, panne):
    profil = tmp_path / "profil"
    tentative = _moteur(profil, panne)
    observations = "observer-deux-demarrages" if panne in {"coupure", "retour"} else "observer"
    constats = _resultat(_moteur(profil, observations))
    apres = constats[0] if isinstance(constats, list) else constats
    if panne == "coupure":
        assert tentative.returncode == 83, tentative.stderr
    elif panne == "nettoyage":
        assert tentative.returncode == 84, tentative.stderr
        assert apres["projets"] == ["Projet de l’archive"], apres
        assert apres["fichiers"] == {}
        assert not apres["claires"]
        return
    else:
        assert _resultat(tentative)["restauration"] == 500
    if panne == "double":
        assert apres["sante"] == "recovery", apres
        assert apres["projets"] is None
        assert len(apres["chiffrees"]) == 1 and not apres["claires"]
        secours = apres["secours"]
        assert secours and Path(secours) == profil / "backups" / apres["chiffrees"][0]
        assert apres["secours_verifie"] is True
    else:
        assert apres["projets"] == ["Projet avant la tentative"], apres
        assert apres["fichiers"] == {"recent.txt": "avant la tentative"}
        assert not apres["claires"]
        assert constats[1] == apres


def _jouer(phase):
    if phase == "observer-deux-demarrages":
        return [_jouer("observer"), _jouer("observer")]

    import tarfile

    from app.config import settings
    from app.main import app
    from app.routers import data
    from app.services.encryption import decrypt_backup_archive
    from fastapi.testclient import TestClient

    outputs = settings.data_dir / "outputs"
    backups = settings.data_dir / "backups"
    with TestClient(app) as client:
        entetes = {"X-Therese-Token": app.state.session_token}
        if phase == "observer":
            fichiers = {p.name: p.read_text(encoding="utf-8") for p in outputs.glob("*.txt")}
            etat = client.get("/health").json()["status"]
            projets = client.get("/api/memory/projects", headers=entetes)
            secours = client.get("/api/reprise/copies", headers=entetes)
            chemin = secours.json().get("archive_avant_restauration")
            secours_verifie = False
            if chemin:
                copie = backups / "temoin-essai.tar.gz"
                decrypt_backup_archive(Path(chemin), copie, PASSERELLE)
                with tarfile.open(copie) as tar:
                    fichier = tar.extractfile("outputs/recent.txt")
                    secours_verifie = fichier is not None and fichier.read() == b"avant la tentative"
            return {
                "sante": etat,
                "projets": [p["name"] for p in projets.json()] if projets.status_code == 200 else None,
                "fichiers": fichiers,
                "claires": sorted(p.name for p in backups.glob("pre_restore_*.tar.gz")),
                "chiffrees": sorted(p.name for p in backups.glob("pre_restore_*.tar.gz.enc")),
                "secours": chemin,
                "secours_verifie": secours_verifie,
            }
        projet = client.post("/api/memory/projects", headers=entetes, json={"name": "Projet de l’archive"})
        projet.raise_for_status()
        projet_id = projet.json()["id"]
        sauvegarde = client.post("/api/data/backup", headers=entetes, json={"password": PASSERELLE})
        sauvegarde.raise_for_status()
        nom = sauvegarde.json()["backup_name"]
        client.patch(f"/api/memory/projects/{projet_id}", headers=entetes,
                     json={"name": "Projet avant la tentative"}).raise_for_status()
        outputs.mkdir(exist_ok=True)
        (outputs / "recent.txt").write_text("avant la tentative", encoding="utf-8")
        if phase == "coupure":
            extraire = tarfile.TarFile._extract_member

            def extraire_puis_couper(self, membre, dest, *args, **kwargs):
                extraire(self, membre, dest, *args, **kwargs)
                if membre.name == "therese.db":
                    # Arrêt du processus, à la frontière entre SQLite et les fichiers.
                    os._exit(83)

            tarfile.TarFile._extract_member = extraire_puis_couper
        elif phase == "nettoyage":
            def couper_avant_finalisation(*args, **kwargs):
                os._exit(84)

            data._finalize_safety_archive = couper_avant_finalisation
        else:
            extraire_archive = data._safe_extractall
            premiere = True

            def refuser(tar, dest):
                nonlocal premiere
                if premiere or phase == "double":
                    premiere = False
                    raise OSError("Panne d’écriture fictive")
                return extraire_archive(tar, dest)

            data._safe_extractall = refuser
        reponse = client.post(f"/api/data/restore/{nom}?confirm=true", headers=entetes,
                              json={"password": PASSERELLE})
        return {"restauration": reponse.status_code}


if __name__ == "__main__":
    print(json.dumps(_jouer(sys.argv[1]), ensure_ascii=False))
