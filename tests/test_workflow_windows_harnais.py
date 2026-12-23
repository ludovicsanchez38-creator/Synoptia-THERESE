"""B-306 : le workflow Windows ne rejoue plus le backend dans un enfant imbriqué.

La suite principale atteignait 99 %, puis le test du harnais relançait toute la
seconde racine dans un sous-processus. Le workflow exécute désormais cette
racine directement, puis la suite principale sans le seul cas runtime devenu
redondant. Les collectes fichier par fichier restent actives.
"""

from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
WORKFLOW = RACINE / ".github" / "workflows" / "tests-windows.yml"


def _commandes_pytest() -> list[str]:
    contenu = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    etapes = [
        etape
        for job in contenu["jobs"].values()
        for etape in job["steps"]
    ]
    return [etape["run"] for etape in etapes if "pytest" in etape.get("name", "").lower()]


def test_le_backend_autonome_est_execute_directement_une_seule_fois():
    commandes = _commandes_pytest()

    assert len(commandes) == 2
    assert "pytest src/backend/tests/" in commandes[0]
    assert "pytest tests/" in commandes[1]
    assert "tests/ src/backend/tests/" not in commandes[1]


def test_la_suite_principale_ecarte_seulement_la_reexecution_runtime():
    commande_principale = _commandes_pytest()[1]

    assert '-k "not test_le_dossier_src_backend_tests_tient_seul and ($FILTRE_DU_LOT)"' in commande_principale
    assert "--ignore=tests/e2e" in commande_principale


def test_les_deux_rapports_junit_sont_publies():
    contenu = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    publications = [
        etape
        for job in contenu["jobs"].values()
        for etape in job["steps"]
        if etape.get("uses") == "actions/upload-artifact@v4"
    ]

    assert {
        chemin
        for publication in publications
        for chemin in publication["with"]["path"].splitlines()
    } == {
        "junit-windows-backend.xml",
        "junit-windows.xml",
        "junit-windows-partiel.xml",
        "junit-windows-phases.jsonl",
    }


def test_le_lot_principal_identifie_le_cas_interrompu_et_publie_ses_phases():
    commande = _commandes_pytest()[1]
    assert "pytest tests/ --ignore=tests/e2e -vv" in commande
    assert "-p scripts.journal_pytest_windows" in commande
    assert "--journal-phases=junit-windows-phases.jsonl" in commande

    contenu = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    bilan = next(
        etape
        for etape in contenu["jobs"]["backend-tests-windows"]["steps"]
        if etape.get("name") == "Bilan des échecs de la suite principale"
    )
    assert bilan["if"] == "always()"
    assert "choisir_rapport" in bilan["run"]
    assert "junit-windows-partiel.xml" in bilan["run"]


def test_les_deux_racines_tournent_dans_des_jobs_paralleles_et_bornes():
    contenu = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    jobs = contenu["jobs"]

    assert set(jobs) == {"backend-autonomous-windows", "backend-tests-windows"}
    assert "needs" not in jobs["backend-autonomous-windows"]
    assert "needs" not in jobs["backend-tests-windows"]

    etape_autonome = next(
        etape
        for etape in jobs["backend-autonomous-windows"]["steps"]
        if etape.get("name") == "Tests backend autonomes (pytest)"
    )
    # 08/09/2026 : la même suite a pris 5 min 42 puis plus de 10 min sur le
    # runner partagé (ralentissement d'exécution, pas de sortie). Le pas garde
    # une borne mesurée, strictement sous celle du job.
    # 26/09/2026 : 22 min (le job, 25), il coupait à 15 sous charge.
    assert etape_autonome["timeout-minutes"] == 22
    assert etape_autonome["timeout-minutes"] < jobs["backend-autonomous-windows"]["timeout-minutes"] == 25
    assert "--timeout=60" in etape_autonome["run"]


def test_la_suite_principale_repartit_les_tests_en_deux_partitions_complementaires():
    contenu = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))
    suite = contenu['jobs']['backend-tests-windows']
    strategy = suite['strategy']
    assert strategy['fail-fast'] is False
    lots = strategy['matrix']['include']
    assert [lot['filtre'] for lot in lots] == [
        '(test_b or test_r)', 'not (test_b or test_r)',
    ]
    commande = _commandes_pytest()[1]
    assert 'and ($FILTRE_DU_LOT)' in commande
    assert '--timeout=60' in commande
    assert '${{ matrix.lot }}' in _nom_artifact_suite_principale(suite)
    etape = next(e for e in suite['steps'] if 'pytest' in e.get('name', ''))
    assert etape['timeout-minutes'] == 54 < suite['timeout-minutes'] == 60


def _nom_artifact_suite_principale(suite):
    return next(e['with']['name'] for e in suite['steps'] if e.get('uses') == 'actions/upload-artifact@v4')
