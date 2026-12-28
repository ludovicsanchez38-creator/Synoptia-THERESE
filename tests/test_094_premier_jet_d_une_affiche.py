"""À texte égal, le premier jet d'une affiche ne descend plus sous la taille que donnait la 0.93, et « plus gros » lui donne encore un quart. Données inventées."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill

FERME = "# FERMÉ POUR CONGÉS\n\ndu 3 au 18 août\n\nRéouverture mardi 19 août à 8 h 30\n\nUrgence : 06 12 00 00 00"
PORTES = ("# PORTES OUVERTES\n\nSamedi 14 et dimanche 15 mars\n\nde 10 h à 18 h\n\nDémonstrations de tournage sur bois\n\nCafé et gâteaux offerts\n\n"
          "Atelier Fictif, 3 chemin du Moulin, 26400 Crest\n\n04 75 00 00 00")


def _tailles(dossier, contenu, **style):
    meta = {"_affiche": True, **({"_style_demande": style} if style else {})}
    d, _ = DocxSkill(dossier).composer(SkillParams(title=contenu.split("\n")[0].strip("# "), content=contenu, metadata=meta))
    return [max((r.font.size.pt for r in p.runs if r.font.size), default=0) or p.style.font.size.pt for p in d.paragraphs if p.text.strip()]


@pytest.mark.parametrize(("contenu", "titre", "lignes"), [(FERME, 77.5, 48), (PORTES, 65, 35)], ids=["ferme", "portes"])
def test_le_premier_jet_vaut_celui_de_la_093(tmp_path, contenu, titre, lignes):
    premier = _tailles(tmp_path, contenu)
    assert premier[0] >= titre and min(premier) >= lignes, premier
    second = _tailles(tmp_path, contenu, grand=True, agrandir_affiche=True)
    assert all(b >= a * 1.24 for a, b in zip(premier, second, strict=True)), (premier, second)
