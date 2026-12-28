"""B-128 : le cliquet mypy de la CI tolerait silencieusement des erreurs neuves.

L'etape `mypy - BLOQUANT au-dela de la baseline` (`.github/workflows/ci.yml`)
comparait le compte reel a `MYPY_BASELINE` avec `-gt` : tant que la constante
etait posee AU-DESSUS du compte reel, l'ecart devenait du mou, et le cliquet
laissait passer autant de nouvelles erreurs qu'il y avait d'ecart, sans un mot.
Le commentaire de l'etape raconte deja ce mecanisme d'usure : recalage de 999 a
1004 le 24/08 apres l'avoir laisse rouge plusieurs chantiers.

Le test n'appelle JAMAIS mypy (dix minutes en CI) : il extrait le vrai `run:`
du workflow, le lance avec un faux `uv` en tete de PATH qui rend K erreurs
mises en forme, et verifie les TROIS issues autour de la baseline. K < baseline
doit echouer aussi - sinon le mou peut se reconstituer a la prochaine
amelioration non repercutee.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="rejoue un script bash de CI ou de release : sur le runner Windows, bash invoque WSL sans distribution (constate le 02/09/2026, run 33674744677)",
)

RACINE = Path(__file__).resolve().parent.parent
WORKFLOW = RACINE / ".github" / "workflows" / "ci.yml"


def _etape_mypy() -> dict:
    contenu = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    etapes = contenu["jobs"]["mypy"]["steps"]
    for etape in etapes:
        if "mypy" in etape.get("name", "") and "run" in etape:
            return etape
    raise AssertionError("etape mypy introuvable dans ci.yml")


def _etape_installation_mypy() -> dict:
    contenu = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    etapes = contenu["jobs"]["mypy"]["steps"]
    for etape in etapes:
        if "dépendances de typage sans CUDA" in etape.get("name", ""):
            return etape
    raise AssertionError("étape d'installation mypy introuvable dans ci.yml")


def _lancer(tmp_path: Path, nombre_d_erreurs: int, baseline: str) -> subprocess.CompletedProcess:
    """Rejoue le `run:` du workflow avec un faux `uv` qui rend K erreurs."""
    faux_bin = tmp_path / "bin"
    faux_bin.mkdir(exist_ok=True)
    faux_uv = faux_bin / "uv"
    lignes = "\n".join(
        f"src/backend/app/faux{i}.py:1: error: Faux defaut de typage  [no-untyped-def]"
        for i in range(nombre_d_erreurs)
    )
    faux_uv.write_text(
        "#!/bin/sh\n"
        f"cat <<'FIN'\n{lignes}\nFIN\n"
        # mypy sort en 1 des qu'il trouve une erreur : le `|| true` du
        # workflow doit continuer a absorber ce code de sortie.
        "exit 1\n",
        encoding="utf-8",
    )
    faux_uv.chmod(0o755)

    script = tmp_path / "etape.sh"
    script.write_text(_etape_mypy()["run"], encoding="utf-8")

    return subprocess.run(
        ["bash", str(script)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={
            "PATH": f"{faux_bin}:/usr/bin:/bin",
            "MYPY_BASELINE": baseline,
        },
    )


class TestCliquetMypy:
    def test_au_dessus_de_la_baseline_echoue(self, tmp_path):
        resultat = _lancer(tmp_path, 6, "5")
        assert resultat.returncode == 1, resultat.stdout
        assert "baseline" in resultat.stdout

    def test_egal_a_la_baseline_passe(self, tmp_path):
        resultat = _lancer(tmp_path, 5, "5")
        assert resultat.returncode == 0, resultat.stdout + resultat.stderr

    def test_sous_la_baseline_echoue_et_donne_le_chiffre(self, tmp_path):
        """C'est LE defaut B-128 : sous `-gt`, un compte inferieur passait au
        vert et l'ecart devenait du mou tolere en silence."""
        resultat = _lancer(tmp_path, 4, "5")
        assert resultat.returncode == 1, resultat.stdout
        # Le message doit dire quoi ecrire, sinon personne ne recale.
        assert "MYPY_BASELINE" in resultat.stdout
        assert "4" in resultat.stdout

    def test_sortie_vide_reste_rouge(self, tmp_path):
        """Garde anti-fail-open deja en place : ne pas la perdre au passage."""
        resultat = _lancer(tmp_path, 0, "5")
        assert resultat.returncode == 1, resultat.stdout

    def test_la_baseline_est_celle_mesuree_sur_le_runner(self):
        """Le compte est mesure sur ubuntu-latest, pas sur un poste de dev :
        la mesure fraiche locale macOS a toujours donne UNE erreur de plus que
        le runner (1002 contre 1001 avant le lot RE23).

        ATTENTION : 986 est DEDUIT de ce decalage d'une unite (mesure locale
        fresh 987 le 02/09/2026), il n'a pas encore ete confirme par un run
        ubuntu-latest. Si le prochain run affiche 985 ou 987, c'est CE chiffre
        qui fait foi, ici comme dans ci.yml.

        Recale le 02/09/2026 avec le lot RE23 : le correctif B-100/B-139 a
        retire quinze erreurs (`db_event` n'est plus `CalendarEvent | None` a
        la construction de la reponse), et le cliquet exigeant l'EGALITE, la
        baisse impose de recaler. Le commit 22fb9f8b a bien porte
        `MYPY_BASELINE` de 1001 a 986 dans le workflow, mais a laisse cette
        garde sur l'ancien chiffre : la suite backend est rouge sur `main`
        depuis. Les deux chiffres se recalent ENSEMBLE, c'est tout l'objet de
        ce test."""
        # 05/09/2026 (release 0.67.0) : le runner a mesuré 995, treize erreurs
        # nouvelles du cycle 3 ont été annotées, le cliquet descend à 977
        # (le Mac lit 978, toujours un de plus que le runner).
        # 08/09/2026 (cycle 4) : le compte flottait (978 ou 977) à cause
        # d'attributs `= None` sans annotation dans browser_agent.py ; typés,
        # le runner mesure 954 (run 34173892609, job mypy vert en égalité
        # stricte) et le Mac aussi.
        # 10/09/2026 (cycle 6) : cinq annotations dans les fournisseurs e-mail
        # (afa28993) ; le runner mesure 951 (run 34479930815), le Mac aussi.
        # 25/09/2026 (cycle 13) : l'export complet XLSX sorti de la boucle
        # (B-1220) retire trois erreurs ; le Mac mesure 948 à froid, le runner
        # aussi. Puis la lecture JSON de l'import CRM (B-1301) retire quatre
        # no-any-return : 944 à froid sur le Mac. Puis P-122 (rejeu des blocs de
        # réflexion d'Anthropic) : 943.
        # 26/09/2026 (cycle 13) : le dossier des sauvegardes annoté (-> Path)
        # retire six erreurs et en révèle trois (une variable de boucle servait
        # de fichier ouvert puis de chemin), renommée : 937 à froid sur le Mac.
        # 09/10/2026 (cycle 18) : le chantier des derniers modèles retire une
        # erreur, 936 mesuré sur le runner.
        # 28/10/2026 (lot 11) : référence c21 mesurée à 936 sous Linux,
        # intégration corrigée à 935, sans diagnostic nouveau. La baisse
        # vient de CalDAV dans c22b ; confirmation sur le runner à venir.
        # 30/10/2026 (lot 4, intégration 0.83) : la confidentialité retire douze
        # erreurs (image_generator, openclaw_bridge) et en ajoute quatre
        # (chat, consentements, memory_cards, email_response_generator) : 927 à
        # froid sous Linux, base 08d0a8a0 à 935 avec la même commande.
        # 31/10/2026 (correctifs 0.83) : ces quatre erreurs sont corrigées,
        # rien d'autre ne bouge : 923 à froid sous Linux, même commande.
        # Confirmation sur le runner à venir.
        # 17/11/2026 (cycle 20, backend-donnees, passe 7) : les quatre erreurs
        # nouvelles du lot sont retirées ; le retour de purge_contact_vector
        # est aussi annoté : 922 à froid sous Linux, sans cache.
        # 30/11/2026 (cycle 60, n-B-069) : l’annotation de _sync_list retire
        # un diagnostic. Le banc Linux mesure 921 à froid.
        # 30/11/2026 (cycle 65, n-B-074) : le typage des métadonnées Gmail
        # retire trois diagnostics. Le banc Linux mesure 918 à froid.
        # 30/11/2026 (j-notes-002) : le chemin DOCX passé en chaîne retire
        # un diagnostic. Le typage du middleware d’authentification en retire deux autres.
        # Le banc Linux mesure 915 à froid sur l’arbre intégrant Notes et Bot.
        # 02/12/2026 (j-metier-022) : la boucle typée du rappel courrier
        # retire les deux diagnostics de l’ancien ordonnanceur. Total : 913.
        # 07/12/2026 (intégration 0.91) : le repli Word du lot fichiers retire
        # sept diagnostics, les annotations des lots en retirent quatre ; aucune
        # erreur neuve. Banc Linux à froid : base d9e9103454 à 913, candidate
        # 1e3ec198bf à 902, même commande. Confirmation sur le runner à venir.
        # 07/12/2026, 22h30 (lots des personas 0.91) : le lot ppt retire la
        # diapositive « Merci » et ses trois diagnostics ; les deux retours neufs
        # du lot excel sont typés. Banc Linux à froid : 899, même commande.
        # 07/12/2026, 23h55 (lot odoo3) : une erreur ancienne de routers/mcp.py
        # disparaît avec la sélection des variantes ; mêmes conditions : 898.
        # 10/12/2026 (j-tour-011) : la reprise des notes de l’import Clients
        # retire un diagnostic de crm_import.py ; 897 à froid sous Linux.
        # 16/12/2026 (j-integration-008), les plafonds du Board retirent
        # six diagnostics de services/board.py. Sous Linux à froid,
        # 897 sur d1f7e1b24f et 891 sur la fusion, sans nouveau diagnostic.
        # D10 précise le type de retour des flux des neuf fournisseurs.
        # À froid sous Linux, 18 diagnostics retirés et aucun ajouté.
        # 27/12/2026, correction des brouillons. Deux diagnostics en moins
        # dans routers/invoices.py à froid sous Linux, aucun ajouté.
        # 28/12/2026, j-courrier-015. Un diagnostic en moins dans
        # workspace_tools.py, aucun ajouté à froid sous Linux.
        assert _etape_mypy()["env"]["MYPY_BASELINE"] == "870"


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash requis")
def test_le_workflow_ne_compare_plus_avec_le_seul_gt():
    """Garde de lecture : la comparaison stricte doit rester a DEUX branches."""
    run = _etape_mypy()["run"]
    assert '-lt "$MYPY_BASELINE"' in run
    assert '-gt "$MYPY_BASELINE"' in run


def test_le_job_mypy_n_installe_pas_les_dependances_cuda_du_projet():
    """Le typage ne doit pas télécharger torch/CUDA avant de démarrer.

    L'export conserve les dépendances métier qui influencent le cliquet mais
    élague torch et son sous-arbre CUDA. La roue CPU rétablit les types de
    torch. Puis `uv run --no-sync` empêche une resynchronisation complète.
    """
    installation = _etape_installation_mypy()["run"]
    assert "uv export --dev --locked --prune torch" in installation
    assert "uv pip install --no-deps --requirements" in installation
    assert "torch==2.9.1" in installation
    assert "download.pytorch.org/whl/cpu" in installation
    assert "uv sync --dev" not in installation

    analyse = _etape_mypy()["run"]
    assert "uv run --no-sync mypy" in analyse
