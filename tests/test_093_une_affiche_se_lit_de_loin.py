"""0.93 (Plateau, passe 7) : « Une affiche pour la vitrine, garage fermé » sortait en corps 11, en haut d'une page vide. Et un contrat à
remettre au client portait « Note interne à retirer avant remise au client »."""
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import affiche_demandee, demande_lue
from app.services.skills.docx_generator import DocxSkill
from app.services.tool_capabilities import capacites_outils
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH

CONTENU = "# GARAGE DU LAC\n\n## Fermeture\n\nLe garage est fermé du 25 décembre au 3 janvier.\n\n**Réouverture le lundi 4 janvier à 8 h**"


async def _word(tmp_path: Path, messages: list[str], nom: str):
    sortie = tmp_path / f"{nom}.docx"
    await DocxSkill(tmp_path)._fallback_execute(SkillParams(title="Fermeture", content=CONTENU, metadata=demande_lue(messages, "docx")), nom, sortie)
    return Document(str(sortie))


async def test_une_affiche_est_en_grand_et_au_milieu(tmp_path):
    affiche, lettre = await _word(tmp_path, ["un orange plus foncé", "Prépare une affiche Word pour la vitrine"], "a"), await _word(tmp_path, ["Prépare un mot pour la vitrine"], "b")
    assert affiche.styles["Normal"].font.size.pt >= 2 * lettre.styles["Normal"].font.size.pt - 1
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in affiche.paragraphs if p.text.strip())
    assert 'w:vAlign w:val="center"' in affiche.sections[0]._sectPr.xml and "vAlign" not in lettre.sections[0]._sectPr.xml


async def test_la_taille_dite_par_la_personne_l_emporte(tmp_path):
    petite = await _word(tmp_path, ["le texte est trop gros", "Prépare une affiche Word pour la vitrine"], "c")
    assert petite.styles["Normal"].font.size.pt <= 12


@pytest.mark.parametrize(("messages", "attendu"), [
    (["Fais-moi une affiche pour le marché"], True), (["change la date", "une belle affichette pour l'entrée"], True),
    (["affiche le total en rouge"], False), (["Écris une lettre au propriétaire", "Fais une affiche"], False),
    (["Fais une lettre pour dire que l'affiche est prête"], False), (["Fais une affiche avec le menu du jour"], True),
])
def test_l_affiche_est_un_nom_pas_un_ordre(messages, attendu):
    assert affiche_demandee(messages) is attendu


def test_aucune_note_interne_dans_le_fichier():
    assert "aucune note interne" in capacites_outils(["generate_document"]) and "aucune note interne" not in capacites_outils(["generate_document"], dossier=True)
