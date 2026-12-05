"""B-306 : le gate Linux ne rejoue plus le backend dans un enfant imbriqué."""

import re
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
WORKFLOW = RACINE / ".github" / "workflows" / "ci.yml"


def _jobs() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _commande(job: dict, nom_etape: str) -> str:
    return next(etape["run"] for etape in job["steps"] if etape.get("name") == nom_etape)


def test_le_backend_autonome_linux_est_execute_directement_en_parallele():
    jobs = _jobs()
    autonome = jobs["backend-autonomous"]
    commande = _commande(autonome, "Tests backend autonomes (pytest)")

    assert "pytest src/backend/tests/" in commande
    assert "needs" not in autonome
    assert autonome["timeout-minutes"] == 15


def test_la_suite_principale_linux_ecarte_seulement_la_reexecution_runtime():
    jobs = _jobs()
    principale = jobs["backend-tests"]
    commande = _commande(principale, "Tests unitaires (pytest)")

    assert "pytest tests/" in commande
    assert "tests/ src/backend/tests/" not in commande
    assert '-k "not test_le_dossier_src_backend_tests_tient_seul"' in commande
    assert "--ignore=tests/e2e" in commande


def test_le_backend_autonome_linux_garde_ses_bornes_et_son_rapport():
    autonome = _jobs()["backend-autonomous"]
    etape = next(
        etape
        for etape in autonome["steps"]
        if etape.get("name") == "Tests backend autonomes (pytest)"
    )
    publication = next(
        etape
        for etape in autonome["steps"]
        if etape.get("uses") == "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"  # v4.6.2
    )

    assert etape["timeout-minutes"] == 12
    assert etape["timeout-minutes"] < autonome["timeout-minutes"]
    assert "--timeout=60" in etape["run"]
    assert publication["with"]["path"] == "pytest-backend-autonomous.xml"


def test_la_suite_principale_garde_sa_marge_et_des_plafonds_emboites():
    """0.90 : la release 0.89 a été coupée à 96 % par le plafond de 24 min.

    La session dure 17 à 23 min selon le runner : le seuil de session garde
    une fois et demie cette durée, sous le plafond de l'étape, lui-même sous
    celui du job, et le timeout par test reste là pour les vrais blocages.
    """
    principale = _jobs()["backend-tests"]
    etape = next(e for e in principale["steps"] if e.get("name") == "Tests unitaires (pytest)")
    commande = etape["run"]
    seuil = int(re.search(r"^\s*timeout (\d+) uv run pytest", commande, re.M).group(1))

    assert seuil >= 1.5 * 23 * 60
    assert seuil < etape["timeout-minutes"] * 60
    assert etape["timeout-minutes"] < principale["timeout-minutes"]
    assert "--timeout=30" in commande
    assert f"pytest tué après {seuil // 60} min" in commande
