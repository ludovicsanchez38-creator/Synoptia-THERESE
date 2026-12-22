"""0.93 (Plateau, passe 7), BLOQUANT : « ajoute un forfait Climatisation à 89 € » dans « Nos trois forfaits ».

Chaque carte est faite d'un fond, d'un nom, d'une description et d'un prix, quatre cadres. Le moteur lisait la rangée des noms comme
trois petites cartes : le titre corrigé s'y glissait, 89 € entrait dans la rangée des prix, et « Pneus hiver » passait à 178 €. Le reçu
disait que le reste n'avait pas bougé. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.cartes_composees import decouper, grille, repartir
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Cm, Pt

FORFAITS = (("Pneus hiver", "Montés et équilibrés", "440 €"), ("Batterie", "Contrôle et remplacement", "178 €"), ("Contrôle hiver", "Freins, balais, liquides", "59 €"))


def _presentation(tmp_path: Path, *, par_rangee: bool = False) -> Path:
    p = Presentation()
    p.slide_width, p.slide_height = Cm(33.87), Cm(19.05)
    s = p.slides.add_slide(p.slide_layouts[6])

    def texte(x, y, large, dit, corps):
        zone = s.shapes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(2))
        zone.text_frame.word_wrap = True
        run = zone.text_frame.paragraphs[0].add_run()
        run.text, run.font.size = dit, Pt(corps)

    texte(2, 1, 28, "Nos trois forfaits", 32)
    poses = [(k, c) for c in range(3) for k in range(3)] if par_rangee else [(k, c) for k in range(3) for c in range(3)]
    for k in range(3):
        s.shapes.add_shape(1, Cm(2 + 10.2 * k), Cm(5), Cm(9.4), Cm(9))
    for k, c in poses:
        texte(2.5 + 10.2 * k, 5.6 + 2.8 * c, 8.4, FORFAITS[k][c], 22)
    p.save(tmp_path / "forfaits.pptx")
    return tmp_path / "forfaits.pptx"


def _cartes(chemin: Path) -> list[list[str]]:
    """Le texte de chaque fond, par ce qui se trouve vraiment dessus."""
    s = Presentation(str(chemin)).slides[0]
    fonds = sorted((f for f in s.shapes if f.shape_type == 1), key=lambda f: f.left)
    zones = [f for f in s.shapes if f.has_text_frame and f.shape_type != 1 and f.text_frame.text.strip() and f.top > Cm(4)]
    dedans = [[z for z in zones if f.left <= z.left and z.left + z.width <= f.left + f.width + Cm(0.1)] for f in fonds]
    assert sum(len(x) for x in dedans) == len(zones), "un texte est à cheval sur deux cartes"
    assert all(a.left + a.width <= b.left for a, b in zip(fonds, fonds[1:], strict=False)) and fonds[-1].left + fonds[-1].width <= Cm(33.87)
    return [[z.text_frame.text for z in sorted(x, key=lambda z: z.top)] for x in dedans]


@pytest.mark.parametrize("par_rangee", [False, True])
def test_un_quatrieme_forfait_laisse_a_chacun_son_prix(tmp_path, par_rangee):
    source = _presentation(tmp_path, par_rangee=par_rangee)
    contenu = extract_text(source).replace("trois", "quatre")
    if par_rangee:
        contenu = contenu.replace("Contrôle hiver", "Contrôle hiver\nClimatisation").replace("59 €", "59 €\n89 €")
    else:
        contenu = contenu.rstrip().replace("59 €", "59 €\n\nClimatisation\n89 €")
    bilan = retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="ajoute un forfait Climatisation à 89 €")
    assert _cartes(tmp_path / "s.pptx") == [*(list(f) for f in FORFAITS), ["Climatisation", "89 €"]]
    assert bilan.ajoutes == ["« Climatisation / 89 € »"] and ("Nos trois forfaits", "Nos quatre forfaits") in bilan.modifies


def test_deux_forfaits_au_milieu_et_un_prix_change(tmp_path):
    source = _presentation(tmp_path)
    contenu = extract_text(source).replace("440 €", "460 €\nClimatisation\n89 €\nGéométrie\nRéglage des deux trains\n75 €")
    retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="passe les pneus à 460 € et ajoute deux forfaits après")
    assert [c[0] for c in _cartes(tmp_path / "s.pptx")] == ["Pneus hiver", "Climatisation", "Géométrie", "Batterie", "Contrôle hiver"]
    assert [c[-1] for c in _cartes(tmp_path / "s.pptx")] == ["460 €", "89 €", "75 €", "178 €", "59 €"]


def test_un_forfait_retire_emporte_son_fond(tmp_path):
    source = _presentation(tmp_path)
    contenu = extract_text(source).replace("Batterie\nContrôle et remplacement\n178 €\n", "")
    assert "Batterie" not in contenu
    bilan = retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="enlève le forfait Batterie")
    assert _cartes(tmp_path / "s.pptx") == [list(FORFAITS[0]), list(FORFAITS[2])] and bilan.retires


def test_un_prix_change_seul_ne_cree_aucune_carte(tmp_path):
    source = _presentation(tmp_path)
    bilan = retoucher("pptx", source, extract_text(source).replace("178 €", "185 €"), tmp_path / "s.pptx", message="passe la batterie à 185 €")
    assert _cartes(tmp_path / "s.pptx")[1][-1] == "185 €" and len(_cartes(tmp_path / "s.pptx")) == 3 and not bilan.ajoutes


def test_les_morceaux_vont_dans_le_bon_cadre():
    modele = ["Pneus hiver", "Montés et équilibrés", "440 €"]
    assert repartir(["Climatisation", "89 €"], modele) == ["Climatisation", "", "89 €"]
    assert repartir(["Climatisation", "Recharge de gaz"], modele) == ["Climatisation", "Recharge de gaz", ""]
    assert decouper(["A", "10 €", "B", "détail", "20 €"], modele) == [["A", "10 €"], ["B", "détail", "20 €"]]


def test_trois_cadres_sans_grille_ne_font_pas_de_cartes(tmp_path):
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for k in range(3):
        s.shapes.add_textbox(Cm(2 + 5 * k), Cm(3), Cm(4), Cm(2)).text_frame.text = f"Seul {k}"
    assert grille(s.shapes._spTree) is None
