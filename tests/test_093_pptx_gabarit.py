"""0.93 : le gabarit PowerPoint, celui que reçoivent Windows, Linux et tout
modèle qui n'écrit pas de code.

Banc du 21/12 : douze demandes, quatre modèles. Fond marine quel que soit le
style demandé, tableaux affichés avec leurs barres, « Graphique : barres ; X =
Trimestre » en toutes lettres, 397 080 € en taille de puce, 16 diapositives
pour 8 demandées, 2 pour 5.
"""
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import demande_lue, nombre_de_diapositives
from app.services.skills.pptx_composition import ChiffreEnTitre, PointNumerote, composer
from app.services.skills.pptx_generator import PptxSkill, nombre_de_diapositives_ecrites
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE


async def _pptx(tmp_path: Path, titre: str, contenu: str, demande: str = ""):
    resultat = await PptxSkill(output_dir=tmp_path).execute(
        SkillParams(title=titre, content=contenu, metadata=demande_lue([demande], "pptx")))
    return Presentation(str(resultat.file_path))


def _texte(prs) -> str:
    morceaux = []
    for slide in prs.slides:
        for f in slide.shapes:
            if f.has_text_frame:
                morceaux.append(f.text_frame.text)
            if f.has_table:
                morceaux += [c.text for ligne in f.table.rows for c in ligne.cells]
    return "\n".join(morceaux)


def _fonds(prs) -> set[str]:
    return {str(s.background.fill.fore_color.rgb) for s in prs.slides}


def _titres(prs) -> list[str]:
    return [s.shapes.title.text_frame.text for s in prs.slides]


# --- Le nombre demandé ---------------------------------------------------------------


@pytest.mark.parametrize(("message", "attendu"), [
    ("une présentation PowerPoint de 8 diapositives pour ma banque", 8),
    ("un powerpoint de 6 diapos pour vendredi", 6),
    ("Une présentation de cinq slides", 5),
    ("au moins 8 diapositives", None),
    ("10 diapos maximum", None),
    ("entre 8 et 10 diapos", None),
    ("8 à 10 slides", None),
    ("refais les 3 diapositives du milieu", None),
    ("change la diapo 4", None),
    ("un PowerPoint pour mon syndic", None),
])
def test_le_nombre_exact_se_lit_dans_la_demande(message, attendu):
    assert nombre_de_diapositives([message]) == attendu


def test_le_message_le_plus_recent_qui_en_parle_decide():
    assert nombre_de_diapositives(["vas-y", "finalement 6 diapos", "fais-moi 8 diapos"]) == 6


KIMI = "\n\n---\n\n".join([
    "CONSIGNES DE MISE EN FORME, à ne pas afficher : 3 diapositives, fond blanc, accent terracotta, titres en gris.\n\n"
    "# Boulangerie bio\n## Forcalquier\n**Ouverture · mars 2027**",
    "# Le marché local\n## Une fréquentation lisible\n\n# 780\n**clients par semaine**\n\n- **560** du mardi au vendredi",
    "# Les chiffres clés\n## Prévisionnel sur 12 mois\n\n# 397 080 €\n**Chiffre d’affaires**\n\n# 224 438 €\n**Résultat avant impôt**",
])


@pytest.mark.asyncio
async def test_un_bloc_est_une_diapositive_quand_le_compte_y_est(tmp_path):
    prs = await _pptx(tmp_path, "Boulangerie", KIMI, "3 diapositives, fond blanc, accent terracotta")
    assert _titres(prs)[1:] == ["Le marché local", "Les chiffres clés"]
    assert "CONSIGNES" not in _texte(prs) and "terracotta" not in _texte(prs)


@pytest.mark.asyncio
async def test_les_marques_entre_crochets_ouvrent_des_diapositives(tmp_path):
    contenu = (
        "Présentation de exactement 4 slides. Direction artistique : fond bleu nuit, titres dorés, style épuré.\n\n"
        "[Slide 1 — Couverture]\nNOTRE CARTE DE FIDÉLITÉ\nLancement le 2 février\n\n"
        "[Slide 2 — Le principe]\n1 euro dépensé, 1 point\nLes points se cumulent.\n\n"
        "[Slide 3 — Les récompenses]\n- 200 points = un soin offert\n- 500 points = 60 € de remise\n\n"
        "[Slide 4 — En caisse]\n- Annoncer les points\n- Rappeler le palier\n"
    )
    prs = await _pptx(tmp_path, "Carte de fidélité", contenu, "4 slides, couleurs du salon : bleu nuit et doré")
    assert len(prs.slides) == 4 and _fonds(prs) == {"0F1B3D"}
    assert _titres(prs)[1:] == ["Le principe", "Les récompenses", "En caisse"]
    assert "Direction artistique" not in _texte(prs) and "[Slide" not in _texte(prs)


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre", [3, 4, 5, 6, 7])
async def test_le_compte_demande_est_tenu_sans_rien_perdre(tmp_path, nombre):
    parties = {f"Partie {i}": [f"Idée {i}.{j} à retenir pour la suite" for j in range(1, 5)] for i in range(1, 5)}
    contenu = "# Titre du dossier\n\n---\n\n" + "\n\n---\n\n".join(
        f"## {t}\n" + "\n".join(f"- {p}" for p in ps) for t, ps in parties.items())
    prs = await _pptx(tmp_path, "Titre du dossier", contenu, f"une présentation de {nombre} diapositives")
    assert len(prs.slides) == nombre, _titres(prs)
    texte = _texte(prs)
    assert all(p in texte for ps in parties.values() for p in ps)
    assert all(t in texte for t in parties)


@pytest.mark.asyncio
async def test_sans_nombre_demande_rien_n_est_force(tmp_path):
    contenu = "# Titre\n\n---\n\n## A\n- a1\n- a2\n\n---\n\n## B\n- b1\n- b2"
    assert len((await _pptx(tmp_path, "Titre", contenu, "au moins 8 diapositives")).slides) == 3


def test_le_compte_se_lit_avant_la_carte():
    contenu = "# Titre\n\n---\n\n## A\n- a1\n\n---\n\n## B\n- b1"
    assert nombre_de_diapositives_ecrites(contenu, "Titre", 5) == 3


# --- La composition -------------------------------------------------------------------


def test_un_chiffre_ne_passe_jamais_sous_le_mauvais_libelle():
    # Le chiffre en titre précède toujours son libellé.
    points = ["**Prévisionnel sur 12 mois**", ChiffreEnTitre("**397 080 €**"), "**Chiffre d’affaires**",
              ChiffreEnTitre("**224 438 €**"), "**Résultat avant impôt**"]
    c = composer("Les chiffres clés", points)
    assert c.elements == [("397 080 €", "Chiffre d’affaires"), ("224 438 €", "Résultat avant impôt")]
    assert c.notes == ["**Prévisionnel sur 12 mois**"]
    # Libellé avant, chiffre après.
    c = composer("Chiffres", ["Sur 12 mois", "CHIFFRE D’AFFAIRES", "397 080 €", "RÉSULTAT", "224 438 €"])
    assert c.elements == [("397 080 €", "CHIFFRE D’AFFAIRES"), ("224 438 €", "RÉSULTAT")]
    # Autant de paires dans les deux sens : on n'apparie pas au hasard.
    c = composer("Chiffres", ["Ventes", "397 080 €", "Résultat", "224 438 €", "Un bon début"])
    assert c.genre == "liste"


@pytest.mark.parametrize(("points", "attendus"), [
    (["Emprunt : 60 000 €", "Durée : 7 ans", "Mensualité : 826 € (soit 9 912 €/an)", "60 000 €"],
     [("60 000 €", "Emprunt"), ("7 ans", "Durée"), ("826 €", "Mensualité (soit 9 912 €/an)")]),
    (["**+11,7 %** par rapport à l'an dernier", "1 240 entrées atelier"],
     [("+11,7 %", "par rapport à l'an dernier"), ("1 240", "entrées atelier")]),
    (["380 900 € en 2026", "+39 900 €, soit +11,7 % en un an"], [("380 900 €", "en 2026"), ("+39 900 €", "soit +11,7 % en un an")]),
    (["200 points = un soin offert", "500 points = 60 € de remise"],
     [("200 points", "un soin offert"), ("500 points", "60 € de remise")]),
])
def test_les_chiffres_cles_sont_reconnus(points, attendus):
    c = composer("Chiffres", points)
    assert (c.genre, c.elements, c.notes) == ("chiffres", attendus, [])


@pytest.mark.parametrize(("titre", "points", "genre"), [
    ("Les prochaines étapes", ["Décembre 2026 : accord", "Mars 2027 : ouverture"], "etapes"),
    ("La journée", ["8h : ouverture", "12h30 : pause", "18h : fermeture"], "etapes"),
    ("La méthode", [PointNumerote("Visite", 1), PointNumerote("Devis", 2), PointNumerote("Passage", 3)], "etapes"),
    ("L'offre", ["**Pains** : farines bio", "**Pâtisseries** : gamme courte"], "cartes"),
    ("Le projet", ["Une boulangerie bio au cœur de Forcalquier, ouverte en mars 2027."], "phrase"),
    ("À la caisse", ["« Vous avez 50 points, à 200 je vous offre un soin. »", "Avant le montant"], "citation"),
    ("L'équipe", ["Camille Arnaud, fondatrice", "1 salariée à mi-temps"], "liste"),
    ("Objectifs", ["**Atteindre 400 000 €**, soit 5 % de plus", "**Zéro retour**."], "liste"),
    ("Sources", ["[Ademe](https://www.ademe.fr)", "[Insee](https://www.insee.fr)"], "liste"),
    ("Lancement", ["2 février 2027 : la carte est active", "Chaque euro rapporte un point", "La cliente repart informée"], "liste"),
    ("L'équipe", ["**1 salariée à mi-temps** : recrutée pour l'ouverture", "**Camille Arnaud** : porteuse du projet"], "cartes"),
    ("Objectifs", ["**400 000 € de chiffre d'affaires**", "**Zéro retour atelier**", "**Une embauche**"], "chiffres"),
    ("Financement", ["7 ans · 4,2 % · 826 € par mois", "Un prêt classique"], "liste"),
])
def test_chaque_contenu_a_sa_mise_en_page(titre, points, genre):
    assert composer(titre, points).genre == genre


TRIMESTRES = (
    "## CA par trimestre\n| Trimestre | CA (€) |\n| --- | --- |\n| T1 | 82000 |\n| T2 | 97500 |\n| T3 | 88000 |\n"
    "| T4 | 113400 |\n| Total | 380900 |\nGraphique : barres ; X = Trimestre ; Y = CA (€)"
)
PARTS = "## Activité\n- Révisions : 38 %\n- Pneus : 27 %\n- Freins : 21 %\n- Divers : 14 %\nGraphique : secteurs ; X = Type ; Y = Part"


@pytest.mark.asyncio
async def test_un_graphique_demande_est_un_vrai_graphique(tmp_path):
    prs = await _pptx(tmp_path, "Garage", f"# Garage\n\n---\n\n{TRIMESTRES}\n\n---\n\n{PARTS}")
    graphiques = [f.chart for s in prs.slides for f in s.shapes if f.has_chart]
    assert [g.chart_type for g in graphiques] == [XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.DOUGHNUT]
    barres, secteurs = graphiques
    assert list(barres.plots[0].categories) == ["T1", "T2", "T3", "T4"], "le total n'est pas une barre"
    assert list(barres.plots[0].series[0].values) == [82000, 97500, 88000, 113400]
    assert list(secteurs.plots[0].series[0].values) == [38, 27, 21, 14]
    assert "Graphique" not in _texte(prs) and "|" not in _texte(prs)


@pytest.mark.asyncio
async def test_une_progression_n_est_pas_une_barre(tmp_path):
    prs = await _pptx(tmp_path, "Garage", (
        "# Garage\n\n---\n\n## Évolution\n- CA 2025 : 341 000 €\n- CA 2026 : 380 900 €\n- Progression : +39 900 € (+11,7 %)\n"
        "Graphique : barres ; X = Année (2025, 2026) ; Y = CA en €"))
    graphe = next(f.chart for f in prs.slides[1].shapes if f.has_chart)
    assert list(graphe.plots[0].series[0].values) == [341000, 380900]
    assert "Progression" in _texte(prs), "la progression reste écrite à côté"


@pytest.mark.asyncio
async def test_un_tableau_est_un_vrai_tableau_et_se_poursuit(tmp_path):
    lignes = "\n".join(f"| Poste {i} | {i * 100} € |" for i in range(1, 16))
    contenu = f"# Budget\n\n---\n\n## Détail\n| Poste | Montant |\n|---|---:|\n{lignes}"
    prs = await _pptx(tmp_path, "Budget", contenu)
    tableaux = [f.table for s in prs.slides for f in s.shapes if f.has_table]
    assert len(tableaux) == 2 and all(t.cell(0, 0).text == "Poste" for t in tableaux)
    assert "Poste 15" in _texte(prs) and "|" not in _texte(prs)
    assert _titres(prs)[-1] == "Détail (suite)"


@pytest.mark.asyncio
async def test_le_style_demande_colore_tout_le_fichier(tmp_path):
    prs = await _pptx(tmp_path, "Garage", f"# Garage\n*Bilan*\n\n---\n\n{TRIMESTRES}\n\n---\n\n## Cap\n- 400 000 € de CA\n- 0 retour",
                      "fond blanc, une seule couleur d'accent terracotta")
    assert _fonds(prs) == {"FFFFFF"}
    xml = "".join(s.part.blob.decode("utf-8") for s in prs.slides)
    assert "B8532F" in xml and "22D3EE" not in xml and "0B1226" not in xml
    grands = [p.font.size.pt for f in prs.slides[2].shapes if f.has_text_frame for p in f.text_frame.paragraphs if "400\u00a0000" in p.text]
    assert grands and min(grands) >= 32, "les chiffres importants en grand"


@pytest.mark.asyncio
async def test_les_titres_sont_de_vrais_titres_et_le_numero_vit_dans_le_modele(tmp_path):
    prs = await _pptx(tmp_path, "Garage", "# Garage\n\n---\n\n## Bilan\n- a\n- b")
    assert _titres(prs) == ["Garage", "Bilan"]
    assert 'type="slidenum"' in prs.slides[1].slide_layout.part.blob.decode("utf-8")


@pytest.mark.asyncio
async def test_un_graphique_sans_donnees_n_invente_rien(tmp_path):
    contenu = "# Garage\n\n---\n\n## Bilan\n- Une bonne année\n- Merci à tous\nGraphique : barres ; X = Mois ; Y = CA"
    prs = await _pptx(tmp_path, "Garage", contenu)
    assert not any(f.has_chart for s in prs.slides for f in s.shapes)
    assert "Une bonne année" in _texte(prs) and "Graphique :" not in _texte(prs)


@pytest.mark.asyncio
async def test_ce_qui_manque_au_fichier_est_dit(tmp_path):
    contenu = "# Garage\n\n---\n\n## Bilan\n- Une bonne année\nGraphique : barres ; X = Mois ; Y = CA"
    resultat = await PptxSkill(output_dir=tmp_path).execute(
        SkillParams(title="Garage", content=contenu, metadata=demande_lue(["6 diapos sur le garage"], "pptx")))
    assert resultat.avertissement == (
        "Tu as demandé 6 diapositives, ce fichier en compte 2 ; un graphique prévu n'a pas été posé, "
        "faute de chiffres à tracer.")
    complet = await PptxSkill(output_dir=tmp_path).execute(
        SkillParams(title="Garage", content=f"# Garage\n\n---\n\n{TRIMESTRES}", metadata=demande_lue(["2 diapos"], "pptx")))
    assert complet.avertissement is None


@pytest.mark.asyncio
async def test_la_couverture_du_modele_n_est_pas_doublee(tmp_path):
    contenu = (
        "## Des vitres propres, une copropriété valorisée\nAtelier Arnaud, lavage de vitres\nPrésentation aux syndics\n\n---\n\n"
        "## Nos prestations\n- Halls\n- Paliers\n\n---\n\n## Contact\n- [téléphone]\n- [courriel]")
    prs = await _pptx(tmp_path, "Atelier Arnaud, présentation aux copropriétés", contenu)
    assert _titres(prs) == ["Des vitres propres, une copropriété valorisée", "Nos prestations", "Contact"]
    assert "Présentation aux syndics" in prs.slides[0].placeholders[1].text_frame.text


@pytest.mark.asyncio
async def test_une_seule_taille_de_titre_dans_la_presentation(tmp_path):
    contenu = ("# T\n\n---\n\n## Court\n- a\n- b\n\n---\n\n"
               "## Un titre nettement plus long que les autres, qui demande plus de place\n- c\n- d")
    prs = await _pptx(tmp_path, "T", contenu)
    tailles = {s.shapes.title.text_frame.paragraphs[0].font.size.pt for s in list(prs.slides)[1:]}
    assert len(tailles) == 1


# --- Vu le 21/12 sur quatre demandes neuves (club de tennis, camionnette) ----------------------


@pytest.mark.asyncio
async def test_le_titre_reste_a_la_meme_hauteur_dans_toute_la_presentation(tmp_path):
    long = "Les cotisations et la subvention de la mairie portent l'essentiel des recettes du club"
    prs = await _pptx(tmp_path, "Club", "# Club\n\n---\n\n## Nos effectifs\n- 214 adhérents\n- 61 jeunes\n\n---\n\n"
                      f"## {long}\n{TRIMESTRES}\n\n---\n\n## La question à voter\n- Approuvez-vous la participation du club ?")
    bas = {round((s.shapes.title.top + s.shapes.title.height) / 914400, 2) for s in list(prs.slides)[1:]}
    assert len(bas) == 1, bas


@pytest.mark.asyncio
async def test_vert_et_blanc_n_a_pas_de_part_blanche(tmp_path):
    from app.services.style_document import contraste, palette_des_diapositives

    parts = palette_des_diapositives({"accents": ["1E4D37", "FFFFFF"]}).suite(5)
    assert len(set(parts)) == 5 and all(contraste(c, "FFFFFF") >= 1.3 for c in parts)
    assert palette_des_diapositives({"fond": "FFFFFF", "accents": ["1E4D37", "C9A24A"]}).suite(2) == ["1E4D37", "C9A24A"]


@pytest.mark.asyncio
async def test_un_montant_ne_se_coupe_pas_en_fin_de_ligne(tmp_path):
    prs = await _pptx(tmp_path, "Vote", "# Vote\n\n---\n\n## À voter\n- Approuvez-vous la participation du club à hauteur de 19 000 €, soit 50 % du devis ?")
    texte = "".join(f.text_frame.text for f in prs.slides[1].shapes if f.has_text_frame)
    assert "19\u00a0000\u00a0€" in texte and "50\u00a0%" in texte


def test_un_calcul_ne_devient_pas_un_chiffre_cle():
    from app.services.skills.pptx_composition import chiffre_et_libelle

    assert chiffre_et_libelle("Recettes – dépenses = résultat : 48 200 € – 45 750 € = 2 450 €") is None
    assert chiffre_et_libelle("500 points = 60 € de remise") == ("500 points", "60 € de remise")


@pytest.mark.asyncio
async def test_une_ligne_en_gras_que_rien_ne_suit_garde_sa_puce(tmp_path):
    prs = await _pptx(tmp_path, "Boulangerie bio", "# Boulangerie bio\n\n---\n\n## L'équipe\n- Camille Arnaud, porteuse du projet depuis deux ans\n- **1 salariée à mi-temps**")
    paragraphes = [p for f in prs.slides[1].shapes if f.has_text_frame for p in f.text_frame.paragraphs if p.text]
    xml = [p._p.xml for p in paragraphes if "salariée" in p.text or "porteuse" in p.text]
    assert len(xml) == 2 and all("buChar" in x for x in xml)


@pytest.mark.asyncio
async def test_le_titre_d_une_carte_n_est_pas_plus_petit_que_son_texte(tmp_path):
    points = "\n".join(f"- **{t}** : {c}" for t, c in (
        ("Un interlocuteur unique", "vous échangez avec la dirigeante"), ("Un périmètre défini ensemble", "chaque surface est identifiée"),
        ("Un calendrier concerté", "selon la résidence"), ("Un devis préalable", "avant toute intervention")))
    prs = await _pptx(tmp_path, "Lavage de vitres", f"# Lavage de vitres\n\n---\n\n## Une gestion simple\n{points}")
    tailles = {p.text: p.font.size.pt for f in prs.slides[1].shapes if f.has_text_frame for p in f.text_frame.paragraphs if p.text and p.font.size}
    assert tailles["Un interlocuteur unique"] >= tailles["vous échangez avec la dirigeante"]


@pytest.mark.asyncio
async def test_une_unite_longue_ne_rapetisse_pas_les_chiffres(tmp_path):
    prs = await _pptx(tmp_path, "Boulangerie", "# Boulangerie\n\n---\n\n## L'offre et les prix\n- **9 €** : panier moyen\n"
                      "- **140 clients/jour** : du mardi au vendredi\n- **220 clients** : le samedi")
    tailles = {p.text: p.font.size.pt for f in prs.slides[1].shapes if f.has_text_frame for p in f.text_frame.paragraphs if p.text and p.font.size}
    assert min(tailles["9\u00a0€"], tailles["140"], tailles["220"]) >= 48
    assert "Clients/jour, du mardi au vendredi" in tailles
