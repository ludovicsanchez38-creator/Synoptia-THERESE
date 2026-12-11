"""Le tableau visible dans le fil reste éditable dans son export Word."""

from io import BytesIO

import pytest
from app.models.database import get_session_context
from app.models.entities import Message
from app.services.skills import close_skills, init_skills
from docx import Document
from httpx import AsyncClient


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entete", "separateur", "ligne"),
    [
        ("Article | Prix", "--- | ---:", "Roses | 12,50 €"),
        ("Article | Prix", "| --- | ---: |", "| Roses | 12,50 € |"),
        ("| Article | Prix |", "| --- | ---: |", "Roses | 12,50 €"),
        ("| Article | Prix |", "| --- | ---: |", "| Roses | 12,50 € |"),
    ],
    ids=["sans-bordures", "entete-sans-bordures", "corps-sans-bordures", "avec-bordures"],
)
async def test_export_word_garde_le_tableau_des_tarifs(
    client: AsyncClient, entete: str, separateur: str, ligne: str,
):
    conversation = await client.post("/api/chat/conversations", json={"title": "Tarifs"})
    assert conversation.status_code in (200, 201)
    identifiant = conversation.json()["id"]
    pivoines = r"Pivoines \| blanches | **18,00 €**"
    if ligne.startswith("|"):
        pivoines = f"| {pivoines} |"
    async with get_session_context() as session:
        session.add(Message(
            conversation_id=identifiant,
            role="assistant",
            content=(
                f"Le tarif de la semaine.\n\n{entete}\n{separateur}\n{ligne}\n{pivoines}"
                "\n## Retrait | vendredi\n\nSur place | sur rendez-vous."
                "\n\n```text\nArticle | Prix\n--- | ---:\nTémoin | 1\n```"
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

    word = Document(BytesIO(telechargement.content))
    assert len(word.tables) == 1
    tableau = word.tables[0]
    assert [[cellule.text for cellule in rang.cells] for rang in tableau.rows] == [
        ["Article", "Prix"],
        ["Roses", "12,50 €"],
        ["Pivoines | blanches", "18,00 €"],
    ]
    assert tableau.cell(0, 0).paragraphs[0].runs[0].bold is True
    assert tableau.cell(2, 1).paragraphs[0].runs[0].bold is True
    assert any(p.style.name == "Heading 2" and p.text == "Retrait | vendredi" for p in word.paragraphs)
    assert [p.text for p in word.paragraphs][-4:] == [
        "Sur place | sur rendez-vous.", "Article | Prix", "--- | ---:", "Témoin | 1",
    ]
