"""L'export Word conserve les repères d'une procédure numérotée."""

from pathlib import Path

import pytest
from app.models.database import get_session_context
from app.models.entities import Message
from app.services.skills import close_skills, init_skills
from docx import Document
from docx.oxml.ns import qn
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_export_word_reprend_au_numero_indique_et_redemarre_la_liste(
    client: AsyncClient, tmp_path: Path
):
    conversation = await client.post("/api/chat/conversations", json={"title": "Procédure"})
    assert conversation.status_code in (200, 201)
    identifiant = conversation.json()["id"]
    async with get_session_context() as session:
        session.add(Message(
            conversation_id=identifiant,
            role="assistant",
            content=(
                "## Reprendre la procédure\n\n"
                "7. Vérifier le niveau.\n\n"
                "8. Relever la mesure.\n\n"
                "## À la fin\n\n"
                "1. Ranger le matériel.\n"
                "1. Noter la date."
            ),
        ))
        await session.commit()

    await init_skills()
    try:
        export = await client.get(f"/api/chat/conversations/{identifiant}/export?format=docx")
        assert export.status_code == 200
        telechargement = await client.get(export.json()["download_url"])
        assert telechargement.status_code == 200
    finally:
        await close_skills()

    sortie = tmp_path / "procedure.docx"
    sortie.write_bytes(telechargement.content)
    word = Document(str(sortie))
    etapes = [p for p in word.paragraphs if p.style.name == "List Number"]
    assert [p.text for p in etapes] == [
        "Vérifier le niveau.", "Relever la mesure.", "Ranger le matériel.", "Noter la date.",
    ]

    ids = [
        p._p.find(f"{qn('w:pPr')}/{qn('w:numPr')}/{qn('w:numId')}")
        for p in etapes
    ]
    assert all(identifiant is not None for identifiant in ids), (
        "Chaque liste doit avoir sa propre numérotation Word."
    )
    numerotations = [int(identifiant.get(qn("w:val"))) for identifiant in ids]
    assert numerotations[0] == numerotations[1]
    assert numerotations[2] == numerotations[3]
    assert numerotations[0] != numerotations[2]

    definitions = word.part.numbering_part.element
    assert [
        definitions.num_having_numId(n).find(f"{qn('w:lvlOverride')}/{qn('w:startOverride')}")
        .get(qn("w:val"))
        for n in (numerotations[0], numerotations[2])
    ] == ["7", "1"]
