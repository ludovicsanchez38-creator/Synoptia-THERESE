"""Une présentation dont le texte s'aligne par des tabulations, des cartes groupées en carré, un titre qui compte ses cartes, un prix dans sa pastille.
Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Cm, Pt


def _texte(formes, x, y, large, haut, lignes, corps=16):
    f = formes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(haut))
    f.text_frame.word_wrap = True
    for k, ligne in enumerate(lignes):
        p = f.text_frame.paragraphs[0] if not k else f.text_frame.add_paragraph()
        r = p.add_run()
        r.text, r.font.size = ligne, Pt(corps)
    return f


def _vide() -> Presentation:
    p = Presentation()
    p.slide_width, p.slide_height = Cm(33.867), Cm(19.05)
    return p


@pytest.fixture
def soins(tmp_path: Path) -> Path:
    p = _vide()
    _texte(p.slides.add_slide(p.slide_layouts[6]).shapes, 3, 6, 27, 3, ["Institut Fictif", "Cassis"], 40)
    s = p.slides.add_slide(p.slide_layouts[6]).shapes
    _texte(s, 1.5, 1, 30, 2, ["La carte"], 30)
    _texte(s, 1.5, 4, 14, 9, ["Visage", "Soin éclat, 45 min\t48 €", "Soin profond, 1 h\t62 €"])
    _texte(s, 17, 4, 14, 9, ["Corps", "Dos, 30 min\t39 €", "Complet, 1 h\t72 €"])
    p.save(str(tmp_path / "soins.pptx"))
    return tmp_path / "soins.pptx"


@pytest.mark.parametrize("en_tableau", [False, True], ids=["tel quel", "en tableaux"])
def test_un_texte_a_tabulations_se_retouche(tmp_path, soins, en_tableau):
    neuf = extract_text(soins).replace("62 €", "65 €").replace("Dos, 30 min\t39 €", "Dos, 30 min\t39 €\nPieds, 20 min\t25 €")
    attendu = neuf
    if en_tableau:
        neuf = "\n".join(f"| {' | '.join(x.split(chr(9)))} |" if "\t" in x else x for x in neuf.split("\n"))
    bilan = retoucher("pptx", soins, neuf, tmp_path / "c.pptx", message="Le soin profond passe à 65 €, ajoute les pieds à 25 €.", comprise={"reprise": "corriger"})
    assert extract_text(tmp_path / "c.pptx") == attendu and len(bilan.modifies) == len(bilan.ajoutes) == 1


@pytest.fixture
def carre(tmp_path: Path) -> Path:
    p = _vide()
    s = p.slides.add_slide(p.slide_layouts[6]).shapes
    _texte(s, 1.5, .7, 30, 1.8, ["Quatre services"], 30)
    for k, (nom, quoi, prix) in enumerate((("Ourlet", "à la main", "12 €"), ("Fermeture", "zip fourni", "18 €"), ("Doublure", "veste ou manteau", "65 €"), ("Rideaux", "le mètre", "9 €"))):
        x, y = 1.5 + 15.8 * (k % 2), 3.2 + 7.4 * (k // 2)
        z = s.add_group_shape().shapes
        z.add_shape(MSO_SHAPE.RECTANGLE, Cm(x), Cm(y), Cm(15), Cm(6.6))
        z.add_shape(MSO_SHAPE.OVAL, Cm(x + .6), Cm(y + 1.5), Cm(3.4), Cm(3.4))
        _texte(z, x + 4.6, y + .8, 10, 1.4, [nom], 22)
        _texte(z, x + 4.6, y + 2.4, 10, 1.4, [quoi], 14)
        _texte(z, x + 4.6, y + 4, 10, 1.6, [prix], 26)
    p.save(str(tmp_path / "carre.pptx"))
    return tmp_path / "carre.pptx"


def test_une_cinquieme_carte_groupee(tmp_path, carre):
    """Elle s'écrivait dans la case du prix de la quatrième, en débordant de la diapositive."""
    neuf = extract_text(carre).replace("Quatre services", "Cinq services") + "\nBroderie\nprénom ou logo\n22 €"
    retoucher("pptx", carre, neuf, tmp_path / "c.pptx", message="Ajoute la broderie à 22 €.", comprise={"reprise": "corriger"})
    p = Presentation(str(tmp_path / "c.pptx"))
    formes = list(p.slides[0].shapes)
    groupes = [f for f in formes if f.shape_type == 6]
    assert formes[0].text_frame.text == "Cinq services" and [[x.text_frame.text for x in g.shapes if x.text_frame.text] for g in groupes][-1] == ["Broderie", "prénom ou logo", "22 €"]
    cadres = [(g.left, g.top, g.left + g.width, g.top + g.height) for g in groupes]
    assert len(cadres) == 5 and all(a >= 0 and b >= 0 and c <= p.slide_width and d <= p.slide_height for a, b, c, d in cadres)
    assert not any(max(a[0], b[0]) < min(a[2], b[2]) - 1 and max(a[1], b[1]) < min(a[3], b[3]) - 1 for i, a in enumerate(cadres) for b in cadres[i + 1:])
    for g in groupes:
        rond = next(x for x in g.shapes if "Oval" in x.name)
        assert abs(rond.width / rond.height - 1) < 0.03


def test_un_titre_qui_compte_ses_cartes_se_met_a_jour(tmp_path):
    p = _vide()
    s = p.slides.add_slide(p.slide_layouts[6]).shapes
    _texte(s, 1.5, .7, 30, 1.8, ["Deux formules"], 30)
    for k, (nom, prix) in enumerate((("La matinée", "18 €"), ("La journée", "42 €"))):
        s.add_shape(MSO_SHAPE.RECTANGLE, Cm(3 + 15 * k), Cm(4), Cm(13), Cm(9))
        _texte(s, 3.5 + 15 * k, 5, 12, 1.5, [nom], 22)
        _texte(s, 3.5 + 15 * k, 9, 12, 1.5, [prix], 24)
    p.save(str(tmp_path / "s.pptx"))
    neuf = "## Trois formules\nLa matinée\n18 €\nLa journée\n42 €\nLa semaine\n190 €"
    retoucher("pptx", tmp_path / "s.pptx", neuf, tmp_path / "c.pptx", message="Ajoute la semaine à 190 €.", comprise={"reprise": "corriger"})
    lu = extract_text(tmp_path / "c.pptx")
    assert "Trois formules" in lu and "Deux formules" not in lu and lu.count("190 €") == 1


def test_un_prix_ne_se_coupe_pas_dans_sa_pastille(tmp_path):
    """Trois pastilles deviennent quatre, plus petites : « 140 € » passait sur deux lignes, et « Finitions » se coupait dans sa flèche."""
    p = _vide()
    s = p.slides.add_slide(p.slide_layouts[6]).shapes
    _texte(s, 1.5, .7, 30, 1.8, ["Trois cadeaux"], 30)
    for k, (nom, prix) in enumerate((("Pause", "48 €"), ("Évasion", "95 €"), ("Rituel", "140 €"))):
        x = 1.5 + 10.6 * k
        s.add_shape(MSO_SHAPE.RECTANGLE, Cm(x), Cm(3.4), Cm(9.6), Cm(6.4))
        rond = s.add_shape(MSO_SHAPE.OVAL, Cm(x + 6.4), Cm(6.4), Cm(3), Cm(3))
        r = rond.text_frame.paragraphs[0].add_run()
        r.text, r.font.size = prix, Pt(16)
        _texte(s, x + .3, 4, 6, 1.4, [nom], 22)
    p.save(str(tmp_path / "s.pptx"))
    neuf = extract_text(tmp_path / "s.pptx").replace("Trois cadeaux", "Quatre cadeaux") + "\n180 €\nDuo"
    retoucher("pptx", tmp_path / "s.pptx", neuf, tmp_path / "c.pptx", message="Ajoute Duo à 180 €.", comprise={"reprise": "corriger"})
    ronds = [f for f in Presentation(str(tmp_path / "c.pptx")).slides[0].shapes if "Oval" in f.name]
    assert sorted(f.text_frame.text for f in ronds) == ["140 €", "180 €", "48 €", "95 €"]
    for f in ronds:
        corps = f.text_frame.paragraphs[0].runs[0].font.size.pt
        assert len("140 €") * corps * 0.56 <= f.width / 12700 * 0.707 - 14.4 + 0.6, "le prix tient sur une ligne dans le rond"
