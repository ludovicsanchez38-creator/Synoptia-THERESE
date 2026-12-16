"""Démarrage des connecteurs sous Windows (j-windows-001).

Sans SYSTEMROOT, la résolution de noms de l'environnement réduit de la
0.91.0 échouait avec le code 11003. Seules les variables système prévues
s'ajoutent sous Windows. Les réglages du connecteur gardent la priorité.
"""

import asyncio
import os
from types import SimpleNamespace

import pytest
from app.services import sous_processus
from app.services.mcp_service import MCPService, appliquer_env_propre

# Listes d'héritage par défaut des SDK MCP officiels sous win32, relevées le
# 14/12/2026 (Python `src/mcp/client/stdio.py`, TypeScript
# `packages/client/src/client/stdio.ts`, branches `main`, identiques).
LISTE_SDK_MCP_WIN32 = {
    "APPDATA", "COMSPEC", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "PATH", "PATHEXT",
    "PROCESSOR_ARCHITECTURE", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "PROGRAMW6432", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "USERNAME", "USERPROFILE", "WINDIR",
}

# Valeurs de test, sans rien de réel.
SYSTEME_TEMOIN = {
    "SYSTEMROOT": r"C:\Windows",
    "WINDIR": r"C:\Windows",
    "SYSTEMDRIVE": "C:",
    "COMSPEC": r"C:\Windows\system32\cmd.exe",
    "PATHEXT": ".COM;.EXE;.BAT;.CMD",
    "TEMP": r"C:\Users\temoin\AppData\Local\Temp",
    "TMP": r"C:\Users\temoin\AppData\Local\Temp",
    "USERPROFILE": r"C:\Users\temoin",
    "HOMEDRIVE": "C:",
    "HOMEPATH": r"\Users\temoin",
    "USERNAME": "temoin",
    "APPDATA": r"C:\Users\temoin\AppData\Roaming",
    "LOCALAPPDATA": r"C:\Users\temoin\AppData\Local",
    "PROGRAMDATA": r"C:\ProgramData",
    "PROGRAMFILES": r"C:\Program Files",
    "PROGRAMFILES(X86)": r"C:\Program Files (x86)",
    "PROGRAMW6432": r"C:\Program Files",
    "PROCESSOR_ARCHITECTURE": "AMD64",
}
CLE_TEMOIN = "cle-temoin-qui-ne-doit-pas-passer"
NOMS_CLES = [
    "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY",
    "GROQ_API_KEY", "OPENROUTER_API_KEY", "THERESE_DB_KEY", "THERESE_TOKEN",
]


class _EnvironDeWindows(dict):
    """`os.environ` de Windows : les noms ne distinguent pas la casse."""

    def __init__(self, valeurs):
        super().__init__({nom.upper(): valeur for nom, valeur in valeurs.items()})

    def __contains__(self, nom):
        return super().__contains__(str(nom).upper())

    def __getitem__(self, nom):
        return super().__getitem__(str(nom).upper())


def _environ_windows_complet():
    return _EnvironDeWindows({**SYSTEME_TEMOIN, **dict.fromkeys(NOMS_CLES, CLE_TEMOIN), "Path": r"C:\Windows"})


# ------------------------------------------------------------ la liste fermée


def test_la_liste_reprend_celle_des_sdk_mcp_plus_tmp():
    # PATH est construit à part par THÉRÈSE (PATH enrichi) ; TMP s'ajoute,
    # GetTempPath le lit avant TEMP.
    assert set(sous_processus.VARIABLES_SYSTEME_WINDOWS) == (LISTE_SDK_MCP_WIN32 - {"PATH"}) | {"TMP"}
    assert len(sous_processus.VARIABLES_SYSTEME_WINDOWS) == len(set(sous_processus.VARIABLES_SYSTEME_WINDOWS))


def test_la_liste_ne_porte_aucun_nom_de_secret():
    for nom in sous_processus.VARIABLES_SYSTEME_WINDOWS:
        assert nom == nom.upper()
        for motif in ("KEY", "TOKEN", "SECRET", "PASSWORD", "PROXY"):
            assert motif not in nom


# ------------------------------------------------------- sous Windows, simulé


def test_sous_windows_les_variables_presentes_passent():
    env: dict[str, str] = {"PATH": r"C:\Windows"}
    sous_processus.ajouter_variables_systeme_windows(env, _environ_windows_complet(), windows=True)
    for nom, valeur in SYSTEME_TEMOIN.items():
        assert env[nom] == valeur, f"{nom} n'est pas transmis au connecteur"


def test_sous_windows_aucune_cle_d_ia_ne_passe():
    env: dict[str, str] = {}
    sous_processus.ajouter_variables_systeme_windows(env, _environ_windows_complet(), windows=True)
    assert set(env) == set(SYSTEME_TEMOIN)
    for nom in NOMS_CLES:
        assert nom not in env
    assert CLE_TEMOIN not in env.values()


def test_sous_windows_une_variable_absente_n_est_pas_inventee():
    env: dict[str, str] = {}
    sous_processus.ajouter_variables_systeme_windows(env, _EnvironDeWindows({"SystemRoot": r"C:\Windows"}), windows=True)
    assert env == {"SYSTEMROOT": r"C:\Windows"}


def test_sous_windows_une_variable_deja_posee_n_est_pas_remplacee():
    env: dict[str, str] = {"Temp": r"D:\temp-propre"}
    sous_processus.ajouter_variables_systeme_windows(env, _environ_windows_complet(), windows=True)
    assert env["Temp"] == r"D:\temp-propre"
    assert "TEMP" not in env
    assert env["TMP"] == SYSTEME_TEMOIN["TMP"]


def test_sous_windows_une_valeur_en_forme_de_fonction_ne_passe_pas():
    env: dict[str, str] = {}
    sous_processus.ajouter_variables_systeme_windows(
        env, _EnvironDeWindows({"COMSPEC": "() { :; }; echo piege", "WINDIR": r"C:\Windows"}), windows=True
    )
    assert env == {"WINDIR": r"C:\Windows"}


@pytest.mark.parametrize("nom_propre", ["SYSTEMROOT", "SystemRoot", "systemroot"])
def test_sous_windows_le_reglage_propre_garde_la_priorite(nom_propre):
    env: dict[str, str] = {}
    sous_processus.ajouter_variables_systeme_windows(env, _environ_windows_complet(), windows=True)
    appliquer_env_propre(env, {nom_propre: r"D:\Autre"}, insensible=True)
    assert [nom for nom in env if nom.upper() == "SYSTEMROOT"] == [nom_propre]
    assert env[nom_propre] == r"D:\Autre"


# ------------------------------------------------------ hors Windows, inchangé


def test_hors_windows_rien_n_est_ajoute():
    env: dict[str, str] = {"PATH": "/usr/bin"}
    sous_processus.ajouter_variables_systeme_windows(env, dict(SYSTEME_TEMOIN), windows=False)
    assert env == {"PATH": "/usr/bin"}


def test_le_choix_par_defaut_suit_le_systeme():
    env: dict[str, str] = {}
    sous_processus.ajouter_variables_systeme_windows(env, dict(SYSTEME_TEMOIN))
    assert env == (SYSTEME_TEMOIN if os.name == "nt" else {})


# ------------------------------------------- de bout en bout, par le connecteur

# Le processus vérifie lui-même les valeurs et répond au protocole MCP.
# Seuls les noms en écart remontent, jamais le contenu de l'environnement.
_TEMOIN = """
import json
import os
import sys

erreurs = [nom for nom, valeur in attendues.items() if os.environ.get(nom) != valeur]
erreurs.extend(nom for nom in interdites if nom in os.environ)
if any(temoin in valeur for valeur in os.environ.values()):
    erreurs.append("clé témoin")
for ligne in sys.stdin:
    message = json.loads(ligne)
    if "id" not in message:
        continue
    reponse = {"jsonrpc": "2.0", "id": message["id"]}
    if erreurs:
        reponse["error"] = {"code": -32000, "message": "Écart sur " + ", ".join(erreurs)}
    elif message["method"] == "initialize":
        reponse["result"] = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}}
    elif message["method"] == "tools/list":
        reponse["result"] = {"tools": [{"name": "temoin"}]}
    print(json.dumps(reponse), flush=True)
"""


async def _verifier_demarrage(tmp_path, monkeypatch, *, windows):
    for nom, valeur in SYSTEME_TEMOIN.items():
        monkeypatch.setenv(nom, valeur)
    for nom in NOMS_CLES:
        monkeypatch.setenv(nom, CLE_TEMOIN)

    propre = {"TEMP": "/temp-propre"} if windows else {}
    attendues = {**SYSTEME_TEMOIN, **propre} if windows else {}
    interdites = NOMS_CLES if windows else [*NOMS_CLES, *SYSTEME_TEMOIN]
    script = tmp_path / "temoin.py"
    script.write_text(
        f"attendues = {attendues!r}\ninterdites = {interdites!r}\ntemoin = {CLE_TEMOIN!r}\n" + _TEMOIN,
        encoding="utf-8",
    )
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(
        name="Témoin", command="python3", args=[str(script)], env=propre,
    )
    try:
        assert await asyncio.wait_for(service.start_server(serveur.id), timeout=30), serveur.error
        assert [outil.name for outil in serveur.tools] == ["temoin"]
    finally:
        await service.shutdown()


@pytest.mark.skipif(os.name == "nt", reason="Windows simulé sur un poste qui n'en est pas un")
@pytest.mark.asyncio
async def test_le_connecteur_recoit_les_variables_systeme_sous_windows(tmp_path, monkeypatch):
    # Ne pas changer os.name pour tout le processus Pytest.
    monkeypatch.setattr(sous_processus, "os", SimpleNamespace(name="nt", environ=os.environ))
    await _verifier_demarrage(tmp_path, monkeypatch, windows=True)


@pytest.mark.skipif(os.name == "nt", reason="vérifie le comportement hors Windows")
@pytest.mark.asyncio
async def test_hors_windows_le_connecteur_ne_recoit_rien_de_plus(tmp_path, monkeypatch):
    await _verifier_demarrage(tmp_path, monkeypatch, windows=False)
