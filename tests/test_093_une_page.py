"""0.93, Plateau (passe 3) : « fais tenir deux bons sur une page ».

La réponse promettait « deux bons identiques sur une page A4 », le Word en
prenait deux. Données inventées.
"""
from io import BytesIO
from pathlib import Path

import pytest
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.demande_de_document import demande_lue
from app.services.skills.une_page import pages_estimees, une_page_demandee
from docx import Document
from pypdf import PdfReader

BON = """## Bon n° ........ - Date : ../../....
**Atelier Fictif** - 3 rue des Lilas

| Client | Vélo |
| --- | --- |
| Nom : .................... | Marque : ................ |
| Adresse : ................ | Numéro : ................ |
| Téléphone : .............. | État : .................. |

**Travaux demandés :**

..........................................................

| Montant | Remise |
| --- | --- |
| Total HT : ....... € | Date prévue : ../../.... |
| Total TTC : ...... € | Acompte : ........ € |

Le client accepte les travaux et le montant.

| Signature du client | Signature de l'atelier |
| --- | --- |
| Date : | Date : |
"""


@pytest.mark.parametrize("phrase,attendu", [
    ("Fais tenir deux bons sur une page", True), ("Il faut que ça tienne sur une seule page", True), ("2 bons par page", True),
    ("il m'en faut deux par page", True), ("Mets-en 4 sur la même feuille", True), ("Résume-moi ça en une page", True), ("Une page maximum", True), ("Fais-moi un document d'une page", True),
    ("Le corrigé sur une page à part", False), ("Publie-le sur une page web", False), ("Une page par client", False),
    ("Sur deux pages", False), ("Mets le total en gras", False)])
def test_la_phrase_se_lit(phrase, attendu):
    assert une_page_demandee([phrase]) is attendu
    assert ("_une_page" in demande_lue([phrase], "docx")) is attendu


def test_la_demande_la_plus_recente_decide():
    assert une_page_demandee(["Ajoute une case à cocher", "Sur une page"])
    assert not une_page_demandee(["Finalement sur deux pages", "Sur une page"])


async def _produire(skill: str, contenu: str, **contexte):
    await init_skills()
    registre = get_skills_registry()
    reponse = await registre.execute(skill, SkillExecuteRequest(prompt="Bons", title="Bons de réparation", context={"_demande_lue": True, **contexte}), contenu)
    assert reponse.success, reponse.error
    return Path(registre.output_dir) / reponse.file_name, reponse


async def test_plusieurs_bons_sur_une_page_word():
    bons = f"# Bons de réparation\n\n{BON}\n{BON}\n{BON}"
    large, _ = await _produire("docx-pro", bons)
    serre, reponse = await _produire("docx-pro", bons, _une_page=True)
    assert pages_estimees(Document(str(large))) > 1 >= pages_estimees(Document(str(serre)))
    assert reponse.avertissement is None
    d = Document(str(serre))
    assert d.styles["Normal"].font.size.pt >= 8 and len(d.tables) == 9
    assert Document(str(large)).styles["Normal"].font.size.pt == 11, "sans la demande, rien ne change"


async def test_un_texte_trop_long_le_dit():
    long = "\n\n".join(["Un paragraphe de contrat qui occupe plusieurs lignes sur la page. " * 6] * 60)
    _, reponse = await _produire("docx-pro", f"# Contrat\n\n{long}", _une_page=True)
    assert "ne tient pas sur une page" in reponse.avertissement
    chemin, reponse = await _produire("pdf-pro", long, _une_page=True)
    assert "ne tient pas sur une page" in reponse.avertissement
    assert len(PdfReader(BytesIO(chemin.read_bytes())).pages) > 1


async def test_un_pdf_d_une_page():
    texte = "\n\n".join(["Un paragraphe de notice, sur deux lignes à peu près, pour remplir la page sans déborder beaucoup."] * 34)
    large, _ = await _produire("pdf-pro", texte)
    serre, reponse = await _produire("pdf-pro", texte, _une_page=True)
    assert [len(PdfReader(BytesIO(x.read_bytes())).pages) for x in (large, serre)] == [2, 1]
    assert reponse.avertissement is None
