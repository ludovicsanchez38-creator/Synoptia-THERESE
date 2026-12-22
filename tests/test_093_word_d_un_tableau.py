"""0.93, Plateau (passe 4) : « mes tarifs dans un Word » est un tableau, et c'est assez."""
import pytest
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest

TARIFS = "| Prestation | Prix HT |\n| --- | --- |\n| Tonte | 280 € |\n| Haies | 18 € le mètre |\n| Gazon | 17,50 € le m² |\n"


@pytest.mark.parametrize(("contenu", "accepte"), [
    (TARIFS, True), ("# Nos tarifs\n\n" + TARIFS, True), ("Tarifs valables jusqu'en juin.\n\n" + TARIFS, True),
    ("Voici le document :", False), ("| | |\n| --- | --- |\n| | |\n", False),
])
async def test_un_tableau_est_du_contenu(contenu, accepte):
    await init_skills()
    rendu = await get_skills_registry().execute("docx-pro", SkillExecuteRequest(prompt="Mes tarifs dans un Word", title="Nos tarifs"), contenu)
    assert rendu.success is accepte
