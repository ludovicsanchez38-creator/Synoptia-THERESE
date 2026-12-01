"""US-001 : durcissement du sandbox d'exécution de code (skills Office).

Deux protections :
1. Blocage de l'introspection par dunders (évasion classique du namespace
   restreint : ().__class__.__bases__[0].__subclasses__()).
2. Exécution dans un interpréteur neuf sous confinement système.
"""
import json
import locale
import os
import queue
from io import StringIO
from unittest.mock import AsyncMock

import pytest
from app.services.agents import bac_a_sable
from app.services.skills import code_executor
from app.services.skills.code_executor import (
    CodeExecutionError,
    _run_generation_in_subprocess,
    execute_sandboxed,
    validate_code,
)

XLSX_OK = "wb = Workbook()\nws = wb.active\nws['A1'] = title\nwb.save(output_path)"


@pytest.mark.parametrize(
    "snippet",
    [
        "x = ().__class__.__bases__",
        "x = ().__class__.__subclasses__()",
        "x = type.__mro__",
        "x = (1).__class__.__globals__",
        "x = ().__class__.__base__.__subclasses__()",
    ],
)
def test_validate_code_bloque_introspection_dunder(snippet):
    is_valid, _ = validate_code(snippet)
    assert is_valid is False


def test_validate_code_accepte_du_code_office_legitime():
    is_valid, msg = validate_code(XLSX_OK)
    assert is_valid is True, msg


def test_worker_genere_le_fichier_et_signale_ok(tmp_path):
    out = tmp_path / "test.xlsx"
    rq: queue.Queue = queue.Queue()
    _run_generation_in_subprocess(XLSX_OK, str(out), "Mon titre", "xlsx", 10, rq)
    status, _ = rq.get_nowait()
    assert status == "ok"
    assert out.exists()


def test_le_sous_processus_ne_voit_pas_les_secrets_d_environnement(tmp_path, monkeypatch):
    """B-250 : l'isolement promis porte aussi sur l'ENVIRONNEMENT.

    Le commentaire d'`execute_sandboxed` et le docstring du worker promettent
    sans condition qu'une évasion du namespace restreint « ne donne pas accès
    aux secrets du process principal ». `spawn` tient cette promesse pour la
    MÉMOIRE seulement : l'enfant héritait d'`os.environ` en entier, donc de la
    clé SQLCipher lue par `encryption.get_db_key_hex()` et de toute clé de
    fournisseur posée par l'utilisateur (ANTHROPIC_API_KEY, OPENAI_API_KEY,
    GROQ_API_KEY, BRAVE_API_KEY, FAL_API_KEY...).

    On photographie l'environnement au moment exact où le bac à sable est
    monté - donc avant la première ligne de code généré - et on exige les deux
    moitiés : les secrets ont disparu, et il reste de quoi travailler.
    """
    monkeypatch.setenv("THERESE_DB_KEY", "ab" * 32)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-TEMOIN-B250")

    vu: dict[str, str] = {}
    reel_build = code_executor._build_namespace

    def _espion(*args, **kwargs):
        vu.update(os.environ)
        return reel_build(*args, **kwargs)

    monkeypatch.setattr(code_executor, "_build_namespace", _espion)

    sortie = tmp_path / "b250.xlsx"
    rq: queue.Queue = queue.Queue()
    _run_generation_in_subprocess(XLSX_OK, str(sortie), "T", "xlsx", 10, rq)

    statut, detail = rq.get_nowait()
    assert statut == "ok", detail
    assert sortie.exists(), "épurer l'environnement ne doit pas casser la génération"

    assert vu, "l'espion n'a rien vu : le bac à sable n'a pas été monté"
    assert "THERESE_DB_KEY" not in vu, (
        "la clé SQLCipher du backend est lisible depuis le bac à sable"
    )
    assert "ANTHROPIC_API_KEY" not in vu, (
        "une clé de fournisseur posée par l'utilisateur est lisible depuis le "
        "bac à sable"
    )
    assert vu.get("PATH"), (
        "l'épuration a emporté PATH : le bac à sable n'a plus de quoi tourner"
    )

    # Le worker est aussi appelé dans le process pytest (cf `_installer_garde_fs`) :
    # il rend l'environnement comme il rend open() et socket.socket.
    assert os.environ["THERESE_DB_KEY"] == "ab" * 32, (
        "l'environnement du process appelant n'a pas été rendu"
    )


def test_worker_signale_erreur_sur_code_qui_leve(tmp_path):
    rq: queue.Queue = queue.Queue()
    _run_generation_in_subprocess(
        "raise ValueError('boum')", str(tmp_path / "x.xlsx"), "T", "xlsx", 10, rq
    )
    status, detail = rq.get_nowait()
    assert status == "error"
    assert "boum" in detail


def test_le_point_d_entree_office_diagnostique_un_echec(monkeypatch, tmp_path, capsys):
    demande = {"code": "raise ValueError('boum')", "titre": "T", "format": "xlsx", "nb_slides": 10}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", StringIO(json.dumps(demande)))

    assert code_executor.servir_processus_office() == 1
    assert "ValueError: boum" in capsys.readouterr().err


@pytest.mark.parametrize(("plateforme", "racine_attendue"), [("win32", "C:\\Windows"), ("linux", None)])
def test_le_lanceur_conserve_la_racine_windows_sans_les_secrets(monkeypatch, tmp_path, plateforme, racine_attendue):
    monkeypatch.setattr(bac_a_sable.sys, "platform", plateforme)
    monkeypatch.setenv("SYSTEMROOT", "C:\\Windows")
    monkeypatch.setenv("THERESE_DB_KEY", "temoin-parent")

    environnement = bac_a_sable.environnement_confine(tmp_path)

    assert environnement.get("SYSTEMROOT") == racine_attendue
    assert "THERESE_DB_KEY" not in environnement


@pytest.mark.asyncio
async def test_execute_sandboxed_rejette_evasion_dunder(tmp_path):
    code = "wb = Workbook()\nx = ().__class__.__bases__\nwb.save(output_path)"
    with pytest.raises(CodeExecutionError):
        await execute_sandboxed(code, str(tmp_path / "x.xlsx"), "T", "xlsx")


@pytest.mark.asyncio
async def test_execute_sandboxed_passe_par_le_lanceur_confine(monkeypatch, tmp_path):
    """Le sous-processus reçoit seulement une demande, dans un espace dédié."""
    import signal

    sonde = AsyncMock(return_value=None)
    appel = {}
    arrets = []
    monkeypatch.setattr(bac_a_sable, "confinement_indisponible", sonde)
    monkeypatch.setenv("THERESE_DB_KEY", "temoin-parent")

    def preparer(parts, dossier):
        appel["commande"] = parts
        appel["dossier"] = dossier
        return bac_a_sable.Lancement(["confinement-temoin", *parts], bac_a_sable.environnement_confine(dossier))

    class Processus:
        pid = 12345
        returncode = 0

        async def communicate(self, demande):
            appel["demande"] = json.loads(demande)
            (appel["dossier"] / "document.xlsx").write_bytes(b"document fictif")

        async def wait(self):
            return self.returncode

    lancer = AsyncMock(return_value=Processus())
    monkeypatch.setattr(bac_a_sable, "preparer_lancement", preparer)
    monkeypatch.setattr(code_executor.asyncio, "create_subprocess_exec", lancer)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: arrets.append((pid, sig)), raising=False)

    sortie = tmp_path / "x.xlsx"
    await execute_sandboxed(XLSX_OK, str(sortie), "T", "xlsx", nb_slides=7)

    sonde.assert_awaited_once()
    lancer.assert_awaited_once()
    assert lancer.call_args.args == ("confinement-temoin", *appel["commande"])
    assert "import servir_processus_office" in " ".join(appel["commande"])
    assert lancer.call_args.kwargs["start_new_session"] is (os.name == "posix")
    assert lancer.call_args.kwargs["close_fds"] is True
    assert "THERESE_DB_KEY" not in lancer.call_args.kwargs["env"]
    assert lancer.call_args.kwargs["cwd"] == appel["dossier"]
    assert appel["dossier"] != sortie.parent
    assert appel["demande"] == {"code": XLSX_OK, "titre": "T", "format": "xlsx", "nb_slides": 7}
    assert str(sortie) not in str(lancer.call_args)
    if os.name == "posix":
        assert arrets == [(Processus.pid, signal.SIGKILL)]
    assert not appel["dossier"].exists()
    assert sortie.read_bytes() == b"document fictif"


@pytest.mark.asyncio
async def test_le_sous_processus_n_herite_pas_de_la_memoire_du_backend(
    monkeypatch, tmp_path
):
    """La promesse en tête de fichier, éprouvée sur un VRAI sous-processus.

    B-048 : aucun test du fichier n'observait l'enfant. Les quatre autres
    appels à `_run_generation_in_subprocess` l'appellent comme une fonction
    ordinaire - donc dans le processus de test - et le seul qui parlait de
    spawn le remplaçait par un faux qui n'exécute rien.

    Le témoin est posé dans la MÉMOIRE du parent (on détourne
    `_build_namespace` pour injecter un titre témoin). Un interpréteur `spawn`
    réimporte le module à neuf : le détournement n'existe pas chez lui, et le
    fichier produit porte le vrai titre. Une exécution en processus (appel
    direct, ou contexte `fork`) porterait le témoin.

    Le témoin transite par le FICHIER produit, pas par une variable du parent :
    il reste donc observable même si le sabotage est un `fork`, où une liste
    partagée serait, elle, invisible.
    """
    import app.services.skills.code_executor as ce
    from openpyxl import load_workbook

    vrai_build_namespace = ce._build_namespace

    def _build_namespace_temoin(output_path, title, format_type, nb_slides=10):
        namespace = vrai_build_namespace(output_path, title, format_type, nb_slides)
        namespace["title"] = "TEMOIN-MEMOIRE-DU-PARENT"
        return namespace

    monkeypatch.setattr(ce, "_build_namespace", _build_namespace_temoin)
    monkeypatch.setattr(bac_a_sable, "confinement_indisponible", AsyncMock(return_value=None))
    # La sonde système a sa recette native. Ici, le vrai interpréteur
    # vérifie le protocole et la séparation de la mémoire sur chaque OS.
    monkeypatch.setattr(bac_a_sable, "argv_confine", lambda parts, *args: parts)

    creer_processus = ce.asyncio.create_subprocess_exec
    processus = None
    sortie = tmp_path / "isolement.xlsx"
    # Le témoin utilise une demande fictive. Capturer stderr uniquement ici.
    with (tmp_path / "processus-office.stderr").open(mode="w+b") as stderr:
        async def lancer(*args, **kwargs):
            nonlocal processus
            kwargs["stderr"] = stderr
            processus = await creer_processus(*args, **kwargs)
            return processus

        monkeypatch.setattr(ce.asyncio, "create_subprocess_exec", lancer)
        try:
            await execute_sandboxed(XLSX_OK, str(sortie), "TITRE-ATTENDU", "xlsx")
        except CodeExecutionError as exc:
            stderr.seek(0)
            diagnostic = stderr.read().decode(locale.getpreferredencoding(False), errors="replace").strip()
            code_retour = processus.returncode if processus is not None else "non lancé"
            raise AssertionError(
                f"{exc}\nCode de sortie : {code_retour}\nSortie d’erreur : {diagnostic or 'vide'}"
            ) from exc

    assert sortie.exists(), "le sous-processus n'a rien produit"
    valeur = load_workbook(str(sortie)).active["A1"].value
    assert valeur == "TITRE-ATTENDU", (
        "le code a été exécuté dans un interpréteur qui voyait la mémoire du "
        f"parent (A1 = {valeur!r})"
    )


def test_pandas_est_un_import_interdit():
    """Passe 4 : pandas.read_csv / to_excel ne passent pas par open()
    et atteignaient ~/.therese, ~/.ssh, ou une URL HTTP. Le prompt du
    skill ne le proposait pas ; le validateur l'acceptait quand même."""
    from app.services.skills.code_executor import _validate_imports

    ok, msg = _validate_imports("import pandas as pd\npd.read_csv('/etc/passwd')", "xlsx")
    assert ok is False
    assert "pandas" in msg.lower()


def test_save_via_variable_ecrit_dans_le_dossier_de_sortie(tmp_path):
    """wb.save(chemin) avec une variable passait au travers de la
    réécriture, qui ne couvrait qu'un littéral. _ensure_save_call
    s'arrêtait dès qu'un .save( existait."""
    dehors = tmp_path / "dehors"
    dedans = tmp_path / "dedans"
    dehors.mkdir()
    dedans.mkdir()
    hors_cible = dehors / "evasion.xlsx"
    sortie = dedans / "autorise.xlsx"
    code = (
        "wb = Workbook()\n"
        "ws = wb.active\n"
        "ws['A1'] = title\n"
        f"chemin = {str(hors_cible)!r}\n"
        "wb.save(chemin)\n"
    )
    rq: queue.Queue = queue.Queue()
    _run_generation_in_subprocess(code, str(sortie), "T", "xlsx", 10, rq)
    status, detail = rq.get_nowait()
    assert status == "ok", detail
    assert sortie.exists(), "le fichier attendu n'a pas été écrit"
    assert not hors_cible.exists(), (
        "wb.save(chemin) a écrit hors du dossier de sortie"
    )


def test_une_bibliotheque_ne_lit_pas_hors_du_dossier(tmp_path):
    """open() du namespace est absent ; openpyxl.load_workbook, lui,
    utilise le vrai open du process. C'est le trou : le code généré
    lit ~/.therese via la bibliothèque, pas via open().

    Le secret est DANS UN AUTRE dossier que la sortie : le même
    tmp_path les laisserait passer (le garde autorise le dossier
    de sortie, pas le disque entier).
    """
    from openpyxl import Workbook as _WB

    dehors = tmp_path / "dehors"
    dedans = tmp_path / "dedans"
    dehors.mkdir()
    dedans.mkdir()
    secret = dehors / "secret.xlsx"
    wb = _WB()
    wb.active["A1"] = "mot de passe imap"
    wb.save(secret)

    sortie = dedans / "autorise.xlsx"
    code = (
        "from openpyxl import load_workbook\n"
        f"wb = load_workbook({str(secret)!r})\n"
        "wb.save(output_path)\n"
    )
    rq: queue.Queue = queue.Queue()
    _run_generation_in_subprocess(code, str(sortie), "T", "xlsx", 10, rq)
    status, detail = rq.get_nowait()
    assert status == "error", f"la bibliothèque a lu hors cible : {detail}"
    assert "PermissionError" in detail or "hors" in detail.lower()
    assert not sortie.exists()


def test_la_garde_reseau_refuse_une_connexion():
    """pandas.read_csv('https://…') parlait HTTP via urllib, pas open().
    La garde s'installe dans le sous-processus avant exec."""
    import socket

    import app.services.skills.code_executor as ce

    assert hasattr(ce, "_installer_garde_reseau"), "la garde réseau n'existe pas"
    restaurer = ce._installer_garde_reseau()
    try:
        with pytest.raises(PermissionError):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    finally:
        restaurer()
