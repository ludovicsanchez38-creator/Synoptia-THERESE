"""0.93 (Plateau, passe 11) : une formule de plus, ou de moins, à n'importe quelle place d'une présentation. Ajoutée en premier, elle s'écrivait aussi dans
sa voisine ; « 8 € » passait pour un numéro ; deux formules n'étaient pas des cartes ; et un modèle qui récrit chaque carte sur une ligne, ou oublie les
pastilles, imprimait les prix deux fois."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.commun import Bloc
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Cm, Pt

FORMULES = (("Découverte", "Trois vins, 45 minutes", "8 €"), ("Vigneronne", "Cinq vins et une planche de fromages", "19 €"), ("Grand soir", "Sept vins, repas au chai", "52 €"))
NEUVE = ("Prestige", "Six vins, deux heures", "35 €")


def _dessiner(tmp_path, *, combien=3, ronds=False, badge=False, rangees=False, tableau=False):
    p = Presentation()
    p.slide_width, p.slide_height = Cm(33.87), Cm(19.05)
    s = p.slides.add_slide(p.slide_layouts[6])

    def texte(x, y, large, dit, corps=16):
        t = s.shapes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(1.5))
        r = t.text_frame.paragraphs[0].add_run()
        r.text, r.font.size = dit, Pt(corps)

    texte(2, 1, 28, "Nos formules", 32)
    formules = FORMULES[:combien]
    if tableau:
        t = s.shapes.add_table(3, combien, Cm(2), Cm(4), Cm(29), Cm(9)).table
        for c, formule in enumerate(formules):
            for r, dit in enumerate(formule):
                t.cell(r, c).text = dit
    else:
        pas, large = (10.2, 9.4) if combien == 3 else (15.2, 14.2)
        places = [(5.2, 0, 22), (8, 1, 16), (13, 2, 24)]
        for k in range(combien):
            s.shapes.add_shape(5, Cm(2 + pas * k), Cm(4.4), Cm(large), Cm(11))
            if ronds:
                s.shapes.add_shape(9, Cm(2.4 + pas * k), Cm(5), Cm(1.4), Cm(1.4)).text_frame.text = str(k + 1)
            if not rangees:
                for y, rang, corps in places:
                    texte(2.5 + pas * k + (1.8 if ronds and not rang else 0), y, 7, formules[k][rang], corps)
        if rangees:
            for y, rang, corps in places:
                for k in range(combien):
                    texte(2.5 + pas * k, y, 7, formules[k][rang], corps)
        if badge:
            s.shapes.add_shape(5, Cm(14.2), Cm(3.8), Cm(5), Cm(1.1)).text_frame.text = "Le plus choisi"
    p.save(tmp_path / "formules.pptx")
    return tmp_path / "formules.pptx"


def _ecrire(formules, facon="cartes"):
    if facon == "ligne":
        corps = [f"- {n} : {x}, {y}" for n, x, y in formules]
    elif facon == "table":
        corps = ["| Formule | Contenu | Prix |", "|---|---|---|", *(f"| {n} | {x} | {y} |" for n, x, y in formules)]
    elif facon == "colonnes":
        rangs = list(zip(*formules, strict=True))
        corps = ["| " + " | ".join(rangs[0]) + " |", "|" + "---|" * len(formules), *("| " + " | ".join(r) + " |" for r in rangs[1:])]
    else:
        corps = [f"**{n}**\n{x}\n{y}" + ("\nLe plus choisi" if facon == "badge" and n == "Vigneronne" else "") + "\n" for n, x, y in formules]
    return "## Nos formules\n" + "\n".join(corps)


def _colonnes(chemin):
    """Les textes de chaque colonne de l'écran, de haut en bas ; une forme par texte."""
    lus = []
    for f in Presentation(str(chemin)).slides[0].shapes:
        if f.has_table:
            return [tuple(f.table.cell(r, c).text for r in range(len(f.table.rows))) for c in range(len(f.table.columns))]
        if f.has_text_frame and f.text_frame.text.strip() and f.text_frame.text != "Nos formules":
            assert "\n" not in f.text_frame.text, f"deux textes dans le même cadre : {f.text_frame.text!r}"
            lus.append((f.left, f.top, f.text_frame.text))
    fonds = sorted(f.left + f.width / 2 for f in Presentation(str(chemin)).slides[0].shapes if f.has_text_frame and f.shape_type == 1 and f.height > Cm(5))
    rendues = [[] for _ in fonds]
    pas = fonds[1] - fonds[0]
    for gauche, haut, dit in lus:
        rendues[min(range(len(fonds)), key=lambda c: abs(fonds[c] - pas / 2.4 - gauche) if gauche < fonds[c] else 9e9)].append((haut, dit))
    return [tuple(d for _, d in sorted(c)) for c in rendues]


def _jouer(tmp_path, avant, apres, message, facon="cartes", **dessin):
    source = _dessiner(tmp_path, **dessin)
    retoucher("pptx", source, _ecrire(apres, facon), tmp_path / "s.pptx", message=message)
    return _colonnes(tmp_path / "s.pptx")


@pytest.mark.parametrize("dessin", [{}, {"rangees": True}, {"combien": 2}, {"tableau": True}])
@pytest.mark.parametrize("place", [0, 1, 2])
def test_une_formule_de_plus_a_sa_place(tmp_path, dessin, place):
    formules = FORMULES[:dessin.get("combien", 3)]
    voulues = [*formules[:place], NEUVE, *formules[place:]]
    facon = "colonnes" if dessin.get("tableau") else "cartes"
    assert _jouer(tmp_path, formules, voulues, "ajoute une formule Prestige à 35 €", facon, **dessin) == [tuple(f) for f in voulues]


@pytest.mark.parametrize("facon", ["ligne", "table"])
@pytest.mark.parametrize("place", [0, 3])
def test_une_carte_par_ligne_ou_un_tableau_retrouvent_leurs_cadres(tmp_path, facon, place):
    voulues = [*FORMULES[:place], NEUVE, *FORMULES[place:]]
    assert _jouer(tmp_path, FORMULES, voulues, "ajoute une formule Prestige à 35 €", facon) == [tuple(f) for f in voulues]


@pytest.mark.parametrize("place", [0, 2, 3])
def test_les_pastilles_oubliees_par_le_modele_se_recomptent(tmp_path, place):
    voulues = [*FORMULES[:place], NEUVE, *FORMULES[place:]]
    lues = _jouer(tmp_path, FORMULES, voulues, "ajoute une formule Prestige à 35 €", ronds=True)
    assert lues == [(str(k + 1), *f) for k, f in enumerate(voulues)]


@pytest.mark.parametrize("place", [0, 1, 2, 3])
def test_le_badge_ecrit_avec_sa_carte_reste_sur_elle(tmp_path, place):
    voulues = [*FORMULES[:place], NEUVE, *FORMULES[place:]]
    lues = _jouer(tmp_path, FORMULES, voulues, "ajoute une formule Prestige à 35 €", "badge", badge=True)
    assert lues == [(("Le plus choisi",) if f[0] == "Vigneronne" else ()) + f for f in voulues]


@pytest.mark.parametrize("dessin", [{"rangees": True}, {"tableau": True}, {"ronds": True}])
def test_la_premiere_formule_s_en_va_entiere(tmp_path, dessin):
    lues = _jouer(tmp_path, FORMULES, FORMULES[1:], "enlève la formule Découverte", "colonnes" if dessin.get("tableau") else "cartes", **dessin)
    assert lues == [((str(k + 1),) if dessin.get("ronds") else ()) + f for k, f in enumerate(FORMULES[1:])]


def test_avant_et_apres_sans_prix_ne_sont_pas_deux_formules(tmp_path):
    from app.services.retouche.cartes_composees import grille
    source = _dessiner(tmp_path, combien=2)
    p = Presentation(str(source))
    for f in p.slides[0].shapes:
        if f.has_text_frame and "€" in f.text_frame.text:
            f.text_frame.text = "Chaque mois"
    assert grille(Presentation(str(source)).slides[0].shapes._spTree) is not None and grille(p.slides[0].shapes._spTree) is None


def test_une_ligne_qui_a_change_garde_ses_voisines():
    from app.services.retouche.cartes_composees import une_carte_par_ligne
    cartes = [list(f) for f in FORMULES]
    corps = [Bloc("texte", "Découverte : Trois vins, 45 minutes, 9 €"), Bloc("texte", "Vigneronne : Cinq vins et une planche de fromages, 19 €"), Bloc("texte", "Grand soir : Sept vins, repas au chai, 52 €")]
    assert [b.texte for b in une_carte_par_ligne(corps, cartes)][:3] == ["Découverte", "Trois vins, 45 minutes", "9 €"]
    assert une_carte_par_ligne([Bloc("texte", "Un devis sous trois jours : promis")], cartes)[0].texte == "Un devis sous trois jours : promis"


def test_le_texte_se_lit_comme_avant(tmp_path):
    assert extract_text(_dessiner(tmp_path)).count("8 €") == 1


def _entreprise(tmp_path, *, ombre=False, bandeau=False, numeros_dehors=False):
    """Trois dessins trouvés dans de vraies présentations : une ombre sous chaque carte, un bandeau numéroté, une liste dont les numéros sont hors du cadre."""
    p = Presentation()
    p.slide_width, p.slide_height = Cm(33.87), Cm(19.05)
    s = p.slides.add_slide(p.slide_layouts[6])

    def texte(x, y, large, dit):
        t = s.shapes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(1))
        r = t.text_frame.paragraphs[0].add_run()
        r.text, r.font.size = dit, Pt(16)

    texte(2, 1, 28, "Le programme")
    for k, (nom, dit, _) in enumerate(FORMULES):
        if numeros_dehors:
            texte(2, 4.6 + 4 * k, 1.4, str(k + 1))
            s.shapes.add_shape(5, Cm(4), Cm(4 + 4 * k), Cm(27), Cm(3))
            texte(4.5, 4.6 + 4 * k, 24, nom)
            continue
        x = 2 + 10.2 * k
        if ombre:
            s.shapes.add_shape(5, Cm(x), Cm(6.1), Cm(9.4), Cm(8))
        if bandeau:
            s.shapes.add_shape(1, Cm(x), Cm(3.6), Cm(9.4), Cm(2.4))
            texte(x + 0.5, 4, (1.7, 2, 2)[k], f"0{k + 1}")
            texte(x + 7, 4.6, 2, f"{10 * (k + 1)} min")
        s.shapes.add_shape(5, Cm(x), Cm(6), Cm(9.4), Cm(8))
        texte(x + 0.5, 6.6, 8, nom)
        texte(x + 0.5, 8.6, 8, dit)
    p.save(tmp_path / "p.pptx")
    return tmp_path / "p.pptx"


def _places(chemin):
    return {f.text_frame.text: (f.left, f.top) for f in Presentation(str(chemin)).slides[0].shapes if f.has_text_frame and f.text_frame.text.strip()}


@pytest.mark.parametrize("dessin", ["ombre", "bandeau", "numeros_dehors"])
def test_tout_ce_que_porte_une_carte_la_suit(tmp_path, dessin):
    source = _entreprise(tmp_path, **{dessin: True})
    lignes = extract_text(source).replace("--- Diapositive 1 ---", "").strip().split("\n")
    neuve = {"ombre": ["Prestige", "Six vins"], "bandeau": ["04", "40 min", "Prestige", "Six vins"], "numeros_dehors": ["4", "Prestige"]}[dessin]
    retoucher("pptx", source, "\n".join([*lignes, *neuve]), tmp_path / "s.pptx", message="ajoute Prestige")
    avant, apres = _places(source), _places(tmp_path / "s.pptx")
    formes = [len(Presentation(str(c)).slides[0].shapes) for c in (source, tmp_path / "s.pptx")]
    assert (formes[1] - 1) * 3 == (formes[0] - 1) * 4  # Une carte entière de plus, son ombre et son bandeau compris.
    axe = 1 if dessin == "numeros_dehors" else 0
    assert all(texte in apres for texte in (*neuve, *avant))
    if axe:
        assert abs(apres["4"][1] - apres["Prestige"][1]) < Cm(0.1)
    else:
        assert apres["Découverte"][0] < apres["Vigneronne"][0] < apres["Grand soir"][0] < apres["Prestige"][0]


def test_la_liste_numerotee_hors_cadre_se_relit_sans_bouger(tmp_path):
    source = _entreprise(tmp_path, numeros_dehors=True)
    bilan = retoucher("pptx", source, extract_text(source), tmp_path / "s.pptx", message="relis")
    assert not (bilan.modifies or bilan.ajoutes or bilan.retires)


def test_une_carte_de_douze_lignes_a_puces_se_remplit():
    from app.services.retouche.cartes_composees import repartir
    modele = ["FORGER", "290 € HT", "Trois heures", "•", "Installation", "•", "Connexion", "•", "Prompts", "•", "Premier agent", "•", "Suivi"]
    assert repartir(["SOLO", "Une heure", "150 € HT", "Un appel"], modele)[:5] == ["SOLO", "150 € HT", "Une heure", "•", "Un appel"] or repartir(["SOLO", "150 € HT", "Une heure", "Un appel"], modele)[:5] == ["SOLO", "150 € HT", "Une heure", "•", "Un appel"]
    assert repartir(["SOLO", "150 € HT", "Une heure", "Un appel"], modele)[5:] == [""] * 8


def test_le_numero_de_page_ne_descend_pas_dans_la_carte_neuve(tmp_path):
    source = _dessiner(tmp_path, ronds=True)
    p = Presentation(str(source))
    p.slides[0].shapes.add_textbox(Cm(31), Cm(18), Cm(1.5), Cm(0.8)).text_frame.text = "2"
    p.save(source)
    voulues = [NEUVE, *FORMULES]
    contenu = "## Nos formules\n" + "\n".join(f"{k + 1}\n**{n}**\n{x}\n{y}" for k, (n, x, y) in enumerate(voulues)) + "\n2"
    retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="ajoute une formule Prestige à 35 €, en premier")
    textes = [f.text_frame.text for f in Presentation(str(tmp_path / "s.pptx")).slides[0].shapes if f.has_text_frame and f.text_frame.text.strip()]
    assert not any("\n" in t for t in textes) and sorted(t for t in textes if t.isdigit()) == ["1", "2", "2", "3", "4"]


@pytest.mark.parametrize("place", [0, 1, 2])
@pytest.mark.parametrize("facon", ["table", "colonnes", "cartes", "ligne"])
def test_deux_formules_dans_un_vrai_tableau(tmp_path, place, facon):
    """Le modèle peut recopier chaque colonne en ligne. Les prix restent sous les bonnes formules."""
    anciennes = FORMULES[:2]
    attendues = [*anciennes[:place], NEUVE, *anciennes[place:]]
    lues = _jouer(tmp_path, anciennes, attendues, "Ajoute la formule Prestige à 35 €", facon, tableau=True, combien=2)
    assert lues == attendues
    diapo = Presentation(tmp_path / "s.pptx").slides[0]
    assert len(diapo.shapes) == 2 and diapo.shapes[1].has_table
    assert abs(sum(c.width for c in diapo.shapes[1].table.columns) - Cm(29)) <= 3
    assert [f.text for f in diapo.shapes if f.has_text_frame] == ["Nos formules"]


@pytest.mark.parametrize("retiree", [0, 1])
def test_deux_cartes_recopiees_en_tableau_moins_une(tmp_path, retiree):
    """Les deux refus de la passe 11 en mode table sont les retraits de la première ou de la seconde formule."""
    avant = FORMULES[:2]
    gardee = avant[1 - retiree]
    source = _dessiner(tmp_path, combien=2)
    sortie = tmp_path / "moins.pptx"
    bilan = retoucher("pptx", source, _ecrire([gardee], "table"), sortie, message=f"Enlève la formule {avant[retiree][0]}")
    diapo = Presentation(sortie).slides[0]
    assert [f.text for f in diapo.shapes if f.has_text_frame and f.text.strip()] == ["Nos formules", *gardee]
    assert len([f for f in diapo.shapes if f.shape_type == 1 and f.height > Cm(5)]) == 1
    assert bilan.retires and not bilan.ajoutes


def test_ne_pas_reconnaitre_une_offre_dont_le_prix_a_change():
    from app.services.retouche.cartes_composees import carte_restante, formules_en_colonnes

    avant = [list(f) for f in FORMULES[:2]]
    fausse = [*avant[0][:-1], "80 €"]
    seule = [Bloc("tableau", lignes=[["Formule", "Contenu", "Prix"], fausse])]
    assert carte_restante(seule, avant) is seule
    grille = [list(rang) for rang in zip(*avant, strict=True)]
    for formules in ((fausse, avant[1], NEUVE), (avant[1], avant[0], NEUVE), (avant[0], avant[1], avant[1])):
        proposees = [Bloc("texte", valeur) for f in formules for valeur in f]
        assert formules_en_colonnes(proposees, grille) is proposees
