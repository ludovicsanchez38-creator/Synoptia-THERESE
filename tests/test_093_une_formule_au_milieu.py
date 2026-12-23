"""0.93 (Plateau, passe 9) : une carte neuve avant la dernière. Vu à la mesure d'arrivée, corrigé après. Données inventées."""

from app.services.retouche.cartes_composees import glisser_les_numeros


def test_une_carte_numerotee_glissee_avant_la_derniere():
    """« 3 Prestige » avant « 4 Grand soir » : le texte de Prestige s'imprimait lettre sous lettre dans la pastille du numéro."""
    lues = [("1", 0), ("Découverte", 0), ("8 €", 0), ("2", 1), ("Vigneronne", 1), ("19 €", 1), ("3", 2), ("Grand soir", 2), ("52 €", 2)]
    nouvelles = ["1", "Découverte", "8 €", "2", "Vigneronne", "19 €", "3", "Prestige", "35 €", "4", "Grand soir", "52 €"]
    couples = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 10, 8: 11}
    assert glisser_les_numeros(lues, couples, nouvelles)[6] == 9
    sans_numero = [("Découverte", 0), ("Trois vins", 0), ("8 €", 0)]
    assert glisser_les_numeros(sans_numero, {0: 0, 1: 2, 2: 3}, ["Découverte", "Nouveau", "Trois vins", "8 €"]) == {0: 0, 1: 2, 2: 3}, "une ligne ajoutée dans une carte y reste"


def test_dans_un_vrai_fichier_la_carte_se_pose_entre_ses_voisines(tmp_path):
    """Quatre cartes, leurs numéros, leurs prix ; rien dans la pastille d'une autre."""
    from app.services.file_parser import extract_text
    from app.services.retouche.geste import retoucher
    from pptx import Presentation
    from pptx.util import Emu, Pt

    p = Presentation()
    p.slide_width, p.slide_height = Emu(12192000), Emu(6858000)
    d = p.slides.add_slide(p.slide_layouts[5])
    d.shapes.title.text = "Nos formules"
    formules = [("1", "Découverte", "Trois vins", "8 €"), ("2", "Vigneronne", "Cinq vins", "19 €"), ("3", "Grand soir", "Sept vins", "52 €")]
    for k, (n, nom, texte, prix) in enumerate(formules):
        x = 600000 + k * 3700000
        d.shapes.add_shape(5, Emu(x), Emu(1800000), Emu(3300000), Emu(3600000))
        for dit, dx, dy, large, haut, corps in ((n, 150000, 200000, 400000, 400000, 14), (nom, 700000, 200000, 2400000, 400000, 18), (texte, 200000, 1200000, 2900000, 900000, 14), (prix, 200000, 2900000, 2900000, 450000, 16)):
            cadre = d.shapes.add_textbox(Emu(x + dx), Emu(1800000 + dy), Emu(large), Emu(haut)).text_frame
            cadre.text = dit
            cadre.paragraphs[0].runs[0].font.size = Pt(corps)
    p.save(tmp_path / "f.pptx")
    neuf = "## Nos formules\n1\nDécouverte\nTrois vins\n8 €\n2\nVigneronne\nCinq vins\n19 €\n3\nPrestige\nSix vins\n35 €\n4\nGrand soir\nSept vins\n52 €"
    bilan = retoucher("pptx", tmp_path / "f.pptx", neuf, tmp_path / "s.pptx", message="ajouter Prestige : 35 €, six vins")
    lignes = [x for x in (extract_text(tmp_path / "s.pptx") or "").split("\n") if x.strip()]
    assert lignes[1:] == ["Nos formules", "1", "Découverte", "Trois vins", "8 €", "2", "Vigneronne", "Cinq vins", "19 €", "3", "Prestige", "Six vins", "35 €", "4", "Grand soir", "Sept vins", "52 €"]
    assert len(bilan.ajoutes) == 1 and bilan.modifies == [("3", "4")]
