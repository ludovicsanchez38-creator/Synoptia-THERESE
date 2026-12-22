"""0.93 : trois défauts vus sur les documents produits dans l'application lancée.

- « Mairie de Forcalquier », écrit juste au-dessus de « À l'attention de… »,
  restait à gauche, dans l'adresse de l'expéditeur (deux lettres sur cinq).
- « ##Organisez votre prochain buffet », sans espace, s'imprimait tel quel et
  la diapositive n'avait plus son titre.
- Trois produits et leur total : la quatrième courbe reprenait la couleur de la
  première."""

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pptx_generator import PptxSkill
from app.services.style_document import palette_des_diapositives, palette_des_pages
from app.services.tool_confirmations import canoniser_arguments
from docx import Document
from docx.shared import Cm
from pptx import Presentation

LETTRE = """Camille Arnaud
Boulangerie Arnaud
[adresse]
[téléphone]

Mairie de Forcalquier
À l’attention de Monsieur ou Madame le Maire
[adresse de la mairie]

Forcalquier, le 22 décembre 2026

Objet : demande d’autorisation d’installation d’un stand

Madame, Monsieur,

Je souhaite installer un stand de pain place du Bourguet.

Je vous prie d’agréer, Madame, Monsieur, mes salutations distinguées.

Camille Arnaud
"""


@pytest.mark.parametrize("lettre", [LETTRE, LETTRE.replace("Mairie de Forcalquier\n", "")],
                         ids=["mairie au-dessus", "sans mairie"])
async def test_le_destinataire_garde_toute_son_adresse(tmp_path: Path, lettre: str):
    resultat = await DocxSkill(output_dir=tmp_path).execute(SkillParams(title="Courrier", content=lettre, metadata={}))
    a_droite = {p.text: (p.paragraph_format.left_indent or 0) > Cm(8)
                for p in Document(str(resultat.file_path)).paragraphs if p.text}
    for ligne in ("À l’attention de Monsieur ou Madame le Maire", "[adresse de la mairie]", "Forcalquier, le 22 décembre 2026"):
        assert a_droite[ligne], ligne
    assert a_droite.get("Mairie de Forcalquier", True)
    assert not any(a_droite[ligne] for ligne in ("Boulangerie Arnaud", "[adresse]", "[téléphone]"))


async def test_un_titre_sans_espace_reste_un_titre(tmp_path: Path):
    contenu = canoniser_arguments("generate_document", {
        "format": "pptx", "content": "# Nos buffets\n\n##Le tarif\n- 18 € par personne\n\n##Organisez votre buffet\n- Appelez-nous\n"})["content"]
    assert "\n## Organisez votre buffet\n" in contenu
    resultat = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title="Buffets", content=contenu, metadata={}))
    textes = [f.text_frame.text for d in Presentation(str(resultat.file_path)).slides for f in d.shapes if f.has_text_frame]
    assert "Organisez votre buffet" in textes and not any("##" in t for t in textes)


@pytest.mark.parametrize("contenu", ["## Déjà bien écrit", "#Noël en fête", "| ##N° | Total |", "### ", "Réf. ##12"])
def test_le_reste_du_texte_ne_bouge_pas(contenu):
    assert canoniser_arguments("generate_document", {"format": "docx", "content": contenu})["content"] == contenu


@pytest.mark.parametrize("palette", [palette_des_pages, palette_des_diapositives])
def test_trois_produits_et_leur_total_ont_quatre_couleurs(palette):
    assert len(set(palette(None).suite(4))) == 4
