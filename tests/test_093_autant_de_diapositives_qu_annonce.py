"""0.93 (Plateau, passe 9) : « cinq diapositives », six rendues ; « sans la 4 », quatre annoncées et cinq rendues, l'une coupée en deux.

Le nombre se lisait dans les mots de la personne. Il se compte maintenant dans ce que le modèle a écrit, qui est aussi ce qu'il annonce."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.pptx_generator import PptxSkill, diapositives_annoncees
from app.services.skills.voie_code import nombre_de_slides
from pptx import Presentation

CINQ = """## Domaine des Tilleuls
Vigneronne à Montfort

**12 hectares de vignes**

Présentation du domaine et de ses vins

---
## Trois couleurs
- **Rosé**
- **Blanc**
- **Rouge**

---
## La vendange à la main
- Récolte manuelle des raisins
- Une attention particulière

---
## Livraison sous 48 h
Un service pensé pour les professionnels

---
## Tarifs professionnels
- **Rosé : 7,20 € HT**
- **Blanc : 10,00 € HT**
- **Rouge : 9,50 € HT**"""
CONTACT = "\n\n---\n## Travaillons ensemble\n- **Anne Vidal** : Domaine des Tilleuls\n- **Contact** : anne@tilleuls.test\n- **Localisation** : Montfort"


async def _compte(tmp_path, contenu: str, demande: list[str], **k) -> int:
    arguments = {"format": "pptx", "title": "Domaine des Tilleuls — Présentation", "content": contenu}
    poser_la_demande(arguments, demande, **k)
    chemin = tmp_path / "p.pptx"
    await PptxSkill(tmp_path)._fallback_execute(SkillParams(title=arguments["title"], content=contenu, metadata=arguments), "p", chemin)
    return len(Presentation(str(chemin)).slides)


async def test_cinq_pages_pour_cinq_blocs(tmp_path):
    assert await _compte(tmp_path, CINQ, ["Prépare-moi de quoi lui montrer le domaine à l'écran, cinq pages"]) == 5


@pytest.mark.parametrize("suite", ["sans la 4", "la page 3 fait doublon, je préfère qu'on la saute", "el ser a rien la 3"])
async def test_quatre_annoncees_quatre_rendues(tmp_path, suite):
    quatre = "\n---\n".join(CINQ.split("\n---\n")[i] for i in (0, 1, 3)) + CONTACT
    assert await _compte(tmp_path, quatre, [suite, "ppt 5 diapos pour un restaurateur"], deja_rendu=True) == 4


async def test_avant_le_premier_fichier_le_nombre_demande_tient(tmp_path):
    """« 5 diapos », une question, « oui » : le modèle en écrit quatre, le fichier en a cinq comme demandé."""
    quatre = "\n---\n".join(CINQ.split("\n---\n")[:4])
    assert await _compte(tmp_path, quatre, ["oui", "ppt 5 diapos pour un restaurateur"]) == 5


def test_le_compte_annonce_ne_se_devine_pas():
    assert diapositives_annoncees(CINQ) == 5 == nombre_de_slides(CINQ, "Domaine", {})
    assert diapositives_annoncees("# Titre\n\n---\n\n## A\n- a\n\n## B\n- b\n\n---\n## C\n- c") is None, "deux titres dans un bloc : le découpage habituel décide"
    assert diapositives_annoncees("## A\n- a\n## B\n- b") is None


def test_un_plan_montre_ne_revient_pas_quand_le_modele_dit_ce_qu_il_ote():
    """« Vas-y mais la 4 on s'en fiche » : le plan de cinq diapositives, plus riche, reprenait la place des quatre demandées."""
    from app.services.skills.pptx_generator import reprendre_plan_vu

    blocs = CINQ.split("\n---\n")
    quatre = "\n---\n".join(b for i, b in enumerate(blocs) if i != 3)
    appel = {"format": "pptx", "title": "Domaine", "content": quatre}
    demande = "vas-y mais la 4 on s'en fiche"
    assert reprendre_plan_vu(appel, "", [CINQ], demande)["content"] != quatre, "sans le champ, le plan le plus riche décide, comme avant"
    assert reprendre_plan_vu({**appel, "a_retirer": ["## Livraison sous 48 h"]}, "", [CINQ], demande)["content"] == quatre
    assert reprendre_plan_vu({**appel, "reprise": "corriger"}, "", [CINQ], demande)["content"] == quatre
