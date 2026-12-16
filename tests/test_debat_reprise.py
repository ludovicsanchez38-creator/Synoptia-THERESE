"""Deux processus sur une base jetable, avec une coupure réelle en plein tour de table."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch


def test_reprendre_apres_arret_du_moteur(tmp_path):
    racine = Path(__file__).resolve().parents[1]
    profil = tmp_path / "profil"
    profil.mkdir()
    variables = {
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "TMP": str(tmp_path),
        "TEMP": str(tmp_path),
        "PYTHONPATH": os.pathsep.join([str(racine), str(racine / "src/backend")]),
        "THERESE_ENV": "test",
        "THERESE_DATA_DIR": str(profil),
        "THERESE_DB_KEY": "bc" * 32,
        "THERESE_SONDE_CATALOGUE": "off",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
        "OLLAMA_BASE_URL": "http://127.0.0.1:18101",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "PYTHONUTF8": "1",
    }
    for cle in ("PATH", "SystemRoot", "WINDIR"):
        if cle in os.environ:
            variables[cle] = os.environ[cle]
    for phase, code in (("lancer", 17), ("reprendre", 0)):
        resultat = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), phase],
            cwd=tmp_path,
            env=variables,
            capture_output=True,
            timeout=12,
        )
        assert resultat.returncode == code, resultat.stderr.decode(errors="replace")[-1200:]


async def moteur(phase):
    from app.models.database import close_db, get_session_context, init_db
    from app.routers import board
    from app.services.debat import clore_interrompus
    from app.services.debat.carte import Confirmation

    from tests.doubles_board import AVIS, SILENCE, DoubleBoard
    from tests.poste_de_reference import fixer

    # Ce processus ne passe pas par conftest.py : même poste que le reste de la suite.
    fixer()
    await init_db()
    try:
        if phase == "lancer":
            # Ouverture, puis un avis validé en base et le suivant sans réponse.
            double = DoubleBoard(AVIS, AVIS, SILENCE)
            async with double.client() as http:
                with patch(
                    "app.services.http_client.get_http_client", AsyncMock(return_value=http)
                ):
                    demande = board.BoardRequest(
                        question="Faut-il ouvrir le samedi ?",
                        mode="sovereign",
                        ollama_models=dict.fromkeys(
                            [
                                "synthesis",
                                "analyst",
                                "strategist",
                                "devil",
                                "pragmatic",
                                "visionary",
                            ],
                            "qwen3:8b",
                        ),
                    )
                    carte = await board.preparer_debat(demande)
                    await board.lancer_debat(
                        Confirmation(demande=demande, empreinte=carte["empreinte"], categories=[])
                    )
                    await asyncio.wait_for(double.silence.wait(), 4)
                    os._exit(17)  # Ni finally du producteur, ni fermeture ordonnée du moteur.
        await clore_interrompus()
        async with get_session_context() as session:
            (decision,) = await board.list_decisions(limit=50, session=session)
            assert decision.raison == "interrompu"
            detail = await board.get_decision(decision.id, session)
            fil = detail["fil"]
            assert [e["texte"] for e in fil if e["type"] == "parole"] == [AVIS.texte]
            assert [e["seq"] for e in fil] == list(range(1, len(fil) + 1))
            assert fil[-1]["type"] == "fin" and fil[-1]["raison"] == "interrompu"
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(moteur(sys.argv[1]))
