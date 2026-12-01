from unittest.mock import AsyncMock

import pytest
from app.services.agents import bac_a_sable
from app.services.skills.code_executor import CodeExecutionError, execute_sandboxed

CODE_XLSX = "wb = Workbook()\nwb.active['A1'] = title\nwb.save(output_path)"


@pytest.mark.asyncio
async def test_office_refuse_de_lancer_un_document_si_le_confinement_manque(tmp_path, monkeypatch):
    sonde = AsyncMock(return_value="confinement de test indisponible")
    monkeypatch.setattr(bac_a_sable, "confinement_indisponible", sonde)
    sortie = tmp_path / "tableau.xlsx"

    with pytest.raises(CodeExecutionError, match="confinement de test indisponible"):
        await execute_sandboxed(CODE_XLSX, str(sortie), "Tableau fictif", "xlsx")

    sonde.assert_awaited_once()
    assert not sortie.exists()
