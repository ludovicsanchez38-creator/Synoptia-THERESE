"""0.93 (Plateau, passe 10) : « Groupe : 15 € par personne, dès 10 personnes » laissait vide le bandeau du prix, et une diapositive de plus,
imitée d'une diapositive à cartes, gardait deux cartes vides. Données inventées."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.cartes_composees import repartir
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Cm, Pt

MODELE = ["3", "Grand soir", "Sept vins", "Repas au chai", "Trois heures", "52 € par personne"]


@pytest.mark.parametrize("lignes,attendu", [
    (["4", "Groupe", "Quatre vins", "15 € par personne", "Dès 10 personnes"], "15 € par personne"),
    (["4", "Groupe", "15 € par personne", "Quatre vins", "Une heure", "Dès 10 personnes"], "15 € par personne"),
    (["4", "Famille", "Quatre vins", "Un jeu", "Une heure", "12 € par personne"], "12 € par personne")])
def test_le_prix_va_dans_le_bandeau_du_prix(lignes, attendu):
    rendues = repartir(lignes, MODELE)
    assert rendues[-1] == attendu and rendues[:2] == lignes[:2] and sorted(x for x in rendues if x) == sorted(lignes)


def test_deux_prix_ou_aucun_ne_bougent_pas():
    assert repartir(["4", "Duo", "20 € à deux", "30 € à trois", "Sur réservation", "Le soir"], MODELE)[2:4] == ["20 € à deux", "30 € à trois"]
    assert repartir(["Nom", "Texte", "Autre"], ["Un", "Deux", "Trois"]) == ["Nom", "Texte", "Autre"]


def test_une_diapositive_de_plus_ne_garde_pas_de_cartes_vides(tmp_path):
    p = Presentation()
    p.slide_width, p.slide_height = Cm(33.87), Cm(19.05)

    def texte(s, x, y, large, dit, corps):
        zone = s.shapes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(2))
        run = zone.text_frame.paragraphs[0].add_run()
        run.text, run.font.size = dit, Pt(corps)

    s = p.slides.add_slide(p.slide_layouts[6])
    texte(s, 2, 6, 28, "Un café dans votre hôtel", 40)
    texte(s, 2, 12, 28, "Atelier Fictif", 20)
    s = p.slides.add_slide(p.slide_layouts[6])
    texte(s, 2, 1, 28, "Ce que nous proposons", 30)
    for k, (nom, dit) in enumerate((("La machine", "Prêtée et entretenue"), ("Le café", "Torréfié la semaine même"), ("La formation", "Une demi-journée"))):
        carte = s.shapes.add_shape(1, Cm(2 + 10 * k), Cm(5), Cm(9), Cm(9)).text_frame
        carte.text = nom
        carte.add_paragraph().text = dit
    p.save(tmp_path / "hotel.pptx")
    neuf = "## Un café dans votre hôtel\nAtelier Fictif\n---\n## Ce que nous proposons\nLa machine\nPrêtée et entretenue\nLe café\nTorréfié la semaine même\nLa formation\nUne demi-journée\n---\n## La garantie\nMachine de remplacement sous 24 h"
    bilan = retoucher("pptx", tmp_path / "hotel.pptx", neuf, tmp_path / "s.pptx", message="ajoute une diapo sur la garantie")
    derniere = Presentation(str(tmp_path / "s.pptx")).slides[2]
    assert bilan.ajoutes == ["diapositive « La garantie »"]
    assert [f.text_frame.text for f in derniere.shapes if f.has_text_frame] == ["La garantie", "Machine de remplacement sous 24 h"], "ni carte vide, ni texte d'une autre"
    titre, corps = derniere.shapes
    assert titre.top < corps.top and corps.top + corps.height <= p.slide_height and "La machine" in extract_text(tmp_path / "s.pptx")


@pytest.mark.parametrize(("a_sa_place", "prix"), [(True, "75 €"), (False, "75 €"), (True, "175 €")])
def test_une_carte_part_et_une_autre_arrive(tmp_path, a_sa_place, prix):
    """« Vire le forfait Batterie, et ajoute un forfait Vidange à 75 € » : la carte partait, et « Vidange, 75 € » s'imprimait sous les 440 € de sa voisine."""
    from tests.test_093_cartes_a_plusieurs_cadres import _cartes, _presentation

    chemin = _presentation(tmp_path)
    pneus, controle, vidange = "Pneus hiver\nMontés et équilibrés\n440 €", "Contrôle hiver\nFreins, balais, liquides\n59 €", f"Vidange\nHuile et filtre\n{prix}"
    neuf = "## Nos trois forfaits\n" + "\n".join([pneus, vidange, controle] if a_sa_place else [pneus, controle, vidange])
    bilan = retoucher("pptx", chemin, neuf, tmp_path / "s.pptx", message="vire le forfait Batterie, et ajoute un forfait Vidange", comprise={"a_retirer": ["Batterie Contrôle et remplacement 178 €"]})
    assert sorted(_cartes(tmp_path / "s.pptx")) == sorted(x.split("\n") for x in (pneus, vidange, controle))
    assert bilan.retires == ["Batterie / Contrôle et remplacement / 178 €"] and bilan.ajoutes == [f"« Vidange / Huile et filtre / {prix} »"] and not bilan.modifies
