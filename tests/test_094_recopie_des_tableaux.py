"""Le même document revient du modèle en Markdown, avec des tabulations ou deux espaces entre les cases : la copie ne dépend plus de cette façon.

Un devis à lots finissait refait au gabarit, sans son logo ; les signatures d'un contrat à articles numérotés s'imprimaient deux fois, et l'ancien
client restait sous la sienne. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.skills.demande_de_document import poser_la_demande
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

LIGNES = [("Désignation", "Qté", "PU HT", "Total HT"), ("Atelier",), ("Ponçage du plateau", "1", "80,00 €", "80,00 €"), ("Vernis mat", "2", "35,00 €", "70,00 €"),
          ("Chez vous",), ("Livraison à l’étage", "1", "45,00 €", "45,00 €")]


def _tableau(d: Document, lignes, largeur: int, *, total=None) -> None:
    t = d.add_table(0, largeur)
    t.style = "Table Grid"
    for ligne in lignes:
        cases = t.add_row().cells
        if len(ligne) == 1:
            cases[0].merge(cases[-1]).text = ligne[0]
            continue
        for case, x in zip(cases, ligne, strict=True):
            case.text = x
    for nom, montant in total or ():
        cases = t.add_row().cells
        cases[0].merge(cases[-2]).text = nom
        cases[-1].text = montant


@pytest.fixture
def devis(tmp_path: Path) -> Path:
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Ébénisterie Fictive, 4 rue du Tour, 39000 Lons"
    d.add_paragraph("Devis de restauration, table Louis-Philippe")
    _tableau(d, LIGNES, 4, total=[("Total HT", "195,00 €"), ("TVA 20 %", "39,00 €"), ("Total TTC", "234,00 €")])
    d.add_paragraph("Acompte de 30 % à la commande, soit 70,20 €.")
    d.save(tmp_path / "devis.docx")
    return tmp_path / "devis.docx"


def _numerote(d: Document, texte: str) -> None:
    p = d.add_paragraph(style="List Number")
    r = p.add_run(texte)
    r.bold, r.font.color.rgb = True, RGBColor(0x8A, 0x2E, 0x1F)


@pytest.fixture
def contrat(tmp_path: Path) -> Path:
    d = Document()
    d.sections[0].footer.paragraphs[0].text = "Élagage Fictif, contrat 27-08"
    d.add_heading("Contrat d’élagage", 0)
    d.add_paragraph("Entre Élagage Fictif et M. Rémi Coudert, 9 chemin des Sorbiers, 24000 Périgueux.")
    for titre, texte in (("Travaux", "Deux tilleuls sont taillés en février."), ("Prix", "Le prix est de 640,00 € TTC, dont 192,00 € à la signature."),
                         ("Déchets", "Les branches sont broyées sur place.")):
        _numerote(d, titre)
        d.add_paragraph(texte)
    d.add_paragraph("Fait à Périgueux, le ______________")
    t = d.add_table(2, 2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Pour l’entreprise\nAlma Fictive", "Le client\nRémi Coudert"
    d.save(tmp_path / "contrat.docx")
    return tmp_path / "contrat.docx"


FACONS = {"tabulations": lambda t: t, "espaces": lambda t: t.replace("\t", "  ").replace("<br>", "\n"),
          "barres": lambda t: "\n".join(x.replace("\t", " | ") for x in t.split("\n"))}


@pytest.fixture(params=FACONS, ids=list(FACONS))
def facon(request):
    return FACONS[request.param]


def test_un_prix_dans_un_devis_a_lots(tmp_path, devis, facon):
    neuf = extract_text(devis)
    for a, b in (("Vernis mat\t2\t35,00 €\t70,00 €", "Vernis mat\t2\t40,00 €\t80,00 €"), ("195,00", "205,00"), ("39,00", "41,00"), ("234,00", "246,00"), ("70,20", "73,80")):
        assert a in neuf
        neuf = neuf.replace(a, b)
    bilan = retoucher("docx", devis, facon(neuf), tmp_path / "c.docx", message="Le vernis passe à 40 € le pot.", comprise={"reprise": "corriger"})
    assert extract_text(tmp_path / "c.docx") == neuf and not bilan.ajoutes and not bilan.gardes
    assert Document(tmp_path / "c.docx").sections[0].header.paragraphs[0].text.startswith("Ébénisterie Fictive")


def test_une_ligne_de_plus_dans_le_bon_lot(tmp_path, devis, facon):
    neuf = extract_text(devis).replace("Chez vous", "Reprise d’un pied\t1\t60,00 €\t60,00 €\n\nChez vous").replace("195,00", "255,00").replace("39,00", "51,00").replace("234,00", "306,00")
    bilan = retoucher("docx", devis, facon(neuf), tmp_path / "c.docx", message="Ajoute la reprise d'un pied, 60 €.", comprise={"reprise": "corriger"})
    lus = [[c.text for c in r.cells] for r in Document(tmp_path / "c.docx").tables[0].rows]
    assert lus[4] == ["Reprise d’un pied", "1", "60,00 €", "60,00 €"] and lus[5][0] == "Chez vous" and len(bilan.ajoutes) == 1


def test_les_signatures_ne_s_impriment_pas_deux_fois(tmp_path, contrat, facon):
    neuf = extract_text(contrat).replace("640,00", "700,00").replace("192,00", "210,00")
    assert "2. Prix" in neuf, "le modèle lit le numéro que Word calcule"
    bilan = retoucher("docx", contrat, facon(neuf), tmp_path / "c.docx", message="Le prix est de 700 €.", comprise={"reprise": "corriger"})
    assert extract_text(tmp_path / "c.docx") == neuf and not bilan.ajoutes and not bilan.gardes


def test_le_premier_client_ne_reste_pas_sous_la_signature(tmp_path, contrat, facon):
    neuf = extract_text(contrat).replace("M. Rémi Coudert, 9 chemin des Sorbiers, 24000 Périgueux", "Mme Inès Laval, 2 rue Haute, 24100 Bergerac").replace("Rémi Coudert", "Inès Laval")
    retoucher("docx", contrat, facon(neuf), tmp_path / "c.docx", message="Le même pour Mme Laval.", comprise={"reprise": "autre_destinataire"})
    lu = extract_text(tmp_path / "c.docx")
    assert "Coudert" not in lu and lu.count("Inès Laval") == 2 and lu.count("Pour l’entreprise") == 1


def test_un_article_de_plus_garde_l_aspect_des_autres(tmp_path, contrat, facon):
    neuf = extract_text(contrat).replace("Fait à Périgueux", "4. Assurance\n\nL’entreprise est assurée pour les travaux en hauteur.\n\nFait à Périgueux")
    retoucher("docx", contrat, facon(neuf), tmp_path / "c.docx", message="Ajoute un article sur l'assurance.", comprise={"reprise": "corriger"})
    article = next(p for p in Document(tmp_path / "c.docx").paragraphs if p.text == "Assurance")
    assert article.style.name == "List Number" and article.runs[0].bold and article.runs[0].font.color.rgb == RGBColor(0x8A, 0x2E, 0x1F)


def test_une_ligne_ajoutee_sans_puce_est_une_puce_de_plus(tmp_path, facon):
    d = Document()
    d.add_heading("Permis", 1)
    for x in ("Forfait 20 h : 1 190 €", "Forfait 30 h : 1 640 €"):
        d.add_paragraph(x, style="List Bullet")
    d.add_paragraph("Paiement en trois fois.")
    d.save(tmp_path / "s.docx")
    neuf = extract_text(tmp_path / "s.docx").replace("Forfait 30 h : 1 640 €", "Forfait 30 h : 1 640 €\n\nForfait 40 h : 2 090 €")
    retoucher("docx", tmp_path / "s.docx", facon(neuf), tmp_path / "c.docx", message="Ajoute 40 h à 2 090 €.", comprise={"reprise": "corriger"})
    assert [(p.text, p.style.name) for p in Document(tmp_path / "c.docx").paragraphs][3] == ("Forfait 40 h : 2 090 €", "List Bullet")


@pytest.fixture
def calendrier(tmp_path: Path) -> Path:
    d = Document()
    d.add_paragraph("Passages de l’année")
    _tableau(d, [("Travaux", "Mars", "Avril", "Mai", "Juin"), ("Tonte", "", "2", "2", "3"), ("Taille", "1", "", "", "1"), ("Paillage", "", "1", "", "")], 5)
    d.save(tmp_path / "calendrier.docx")
    return tmp_path / "calendrier.docx"


async def test_une_colonne_ne_se_devine_pas(tmp_path, db_session, monkeypatch, calendrier):
    """« Arrosage  2  2 » : avril et mai, ou mai et juin ? Le modèle récrit son tableau, aucune carte n'est posée."""
    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    message = "Ajoute l'arrosage, deux fois en mai et en juin."
    await _joint(db_session, calendrier, message)
    lu = extract_text(calendrier)
    a_plat = lu.replace("\t", "  ") + "\n\nArrosage  2  2"
    arguments = {"format": "docx", "content": a_plat, "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert "tableau Markdown" in arguments[CLE_A_REVOIR] and CLE_RETOUCHE not in arguments
    arguments = {"format": "docx", "content": lu + "\n\nArrosage\t\t\t2\t2", "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert CLE_A_REVOIR not in arguments
    retoucher("docx", calendrier, arguments[CLE_RETOUCHE]["contenu"], tmp_path / "c.docx", message=message, comprise={"reprise": "corriger"})
    assert [c.text for c in Document(tmp_path / "c.docx").tables[0].rows[-1].cells] == ["Arrosage", "", "", "2", "2"]


def test_une_photo_reste_dans_sa_case_quand_une_colonne_s_ajoute(tmp_path):
    """« Cave  À refaire  2 février » : la case de la photo est vide pour le modèle, pas pour la personne."""
    d = Document()
    _tableau(d, [("Porte", "Photo", "État"), ("Entrée", "", "Bon"), ("Cave", "", "À refaire")], 3)
    for r in (1, 2):
        dessin = OxmlElement("w:drawing")
        d.tables[0].cell(r, 1).paragraphs[0].add_run()._r.append(dessin)
    d.save(tmp_path / "s.docx")
    neuf = "Porte  Photo  État  Date\n\nEntrée  Bon\n\nCave  À refaire  2 février"
    retoucher("docx", tmp_path / "s.docx", neuf, tmp_path / "c.docx", message="Ajoute une colonne Date.", comprise={"reprise": "corriger"})
    copie = Document(tmp_path / "c.docx").tables[0]
    assert [[c.text for c in r.cells] for r in copie.rows][2] == ["Cave", "", "À refaire", "2 février"]
    assert all(copie.cell(r, 1)._tc.find(".//" + qn("w:drawing")) is not None for r in (1, 2))
