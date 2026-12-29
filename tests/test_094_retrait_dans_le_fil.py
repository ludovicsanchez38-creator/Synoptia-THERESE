"""Un retrait dans le dernier document produit doit aussi parvenir au fichier de la carte."""
from types import SimpleNamespace

import pytest
from app.models.entities import Conversation, Message
from app.services.recu_du_document import extra_du_recu
from app.services.retouche import CLE_A_REVOIR, poser_la_demande_du_fil, poser_la_retouche
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pdf_generator import PdfSkill
from app.services.skills.pptx_generator import PptxSkill
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook
from pptx import Presentation

PLAN = "## Le fournil\nLe pain au levain\n\n---\n\n## Les farines\n- **Seigle** du moulin.\n\n---\n\n## Horaires\nTous les matins"
TABLE = "| Instrument | Durée |\n|---|---|\n| Clarinette | 30 min |\n| Violon | 45 min |"
SKILLS = {"pptx": PptxSkill, "pdf": PdfSkill, "docx": DocxSkill, "xlsx": XlsxSkill}


@pytest.fixture
async def reprendre(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.skills.get_skills_registry", lambda: SimpleNamespace(output_dir=tmp_path))
    db_session.add(Conversation(id="fil", title="Atelier"))

    async def corriger(fmt, contenu, message, cite, **options):
        produit = await SKILLS[fmt](tmp_path).execute(SkillParams(title="Atelier", content=contenu))
        recu = extra_du_recu([{"file_name": produit.file_path.name}], {"content": contenu})
        db_session.add(Message(conversation_id="fil", role="assistant", model="recu-confirme", content="Document créé", extra_data=recu))
        await db_session.commit()
        arguments = {"format": fmt, "reprise": "corriger", "content": options.pop("proposition", contenu), "a_retirer": [cite] if cite else [], **options}
        await poser_la_demande_du_fil(arguments, [message], db_session, "fil")
        await poser_la_retouche(arguments, db_session, "fil", message)
        return arguments
    return corriger


@pytest.mark.parametrize("cite", ["--- ## Les farines - **Seigle** du moulin.", "Les farines « Seigle du moulin »", "## Les farines\n• Seigle du moulin"])
async def test_la_diapositive_entiere_citee_disparait(reprendre, tmp_path, cite):
    a = await reprendre("pptx", PLAN, "Supprime la deuxième", cite)
    assert CLE_A_REVOIR not in a and "farines" not in a["content"]
    produit = await PptxSkill(tmp_path).execute(SkillParams(title="Atelier", content=a["content"], metadata=a))
    diapos = Presentation(str(produit.file_path)).slides
    assert len(diapos) == 2
    assert "Horaires" in " ".join(f.text for f in diapos[1].shapes if f.has_text_frame)


@pytest.mark.parametrize(("fmt", "texte", "message", "cite", "parti"), [
    ("docx", "# Reliure\n\n- Dorure **à chaud**.\n- Couture", "Ôte la dorure", "« Dorure à chaud »", "Dorure"),
    ("pdf", "# Reliure\n\n- Dorure **à chaud**.\n- Couture", "Sans la dorure", "• Dorure à chaud.", "Dorure"),
    ("xlsx", TABLE, "Le violon est annulé, retire la ligne", "**Violon** 45 min", "Violon"),
])
async def test_une_seule_ligne(reprendre, fmt, texte, message, cite, parti):
    a = await reprendre(fmt, texte, message, cite)
    assert parti not in a["content"] and CLE_A_REVOIR not in a
    assert a["content"].splitlines() == [x for x in texte.splitlines() if parti not in x]


@pytest.mark.parametrize(("fmt", "texte", "cite"), [
    ("pptx", PLAN, "Levain introuvable"),
    ("docx", "Folio A\nFolio A\nFolio B", "Folio A"),
    ("xlsx", TABLE, "Violon 4,5 min"),
    ("pdf", "Folio A\nFolio B", None),
])
async def test_identique_ou_equivoque_se_dit_avant_accord(reprendre, fmt, texte, cite):
    a = await reprendre(fmt, texte, "Retire la ligne en trop", cite)
    assert a["content"] == texte
    assert "identique" in a[CLE_A_REVOIR] and "identique" in a["a_savoir"]


async def test_le_numero_et_la_citation_doivent_concorder(reprendre):
    a = await reprendre("pptx", PLAN, "Supprime la troisième", "Les farines Seigle du moulin")
    assert a["content"] == PLAN and CLE_A_REVOIR in a


async def test_ne_pas_effacer_deux_fois_un_doublon(reprendre):
    a = await reprendre("docx", "Dos\nDos\nTranche", "Retire le doublon", "Dos", proposition="Dos\nTranche")
    assert a["content"] == "Dos\nTranche" and CLE_A_REVOIR not in a


async def test_changer_seulement_la_taille_est_une_vraie_demande(reprendre):
    a = await reprendre("docx", "Broderie\n\nLes tarifs de la saison", "Agrandis le texte", None, texte_plus_grand=True)
    assert CLE_A_REVOIR not in a and "a_savoir" not in a


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_le_plan_de_la_carte_tient_compte_de_la_ligne_citee(fmt):
    a = {"format": fmt, "reprise": "corriger", "content": TABLE, "a_retirer": ["| Clarinette | 30 min |"]}
    poser_la_demande(a, ["Enlève le cours de clarinette"], deja_rendu=True)
    assert "Clarinette" not in a["content"] and "Violon" in a["content"]


VENTES = """## Le marché
| Fruits | Paniers | Caisses |
|---|---|---|
| Pommes | 5 | 7 |
| Poires | 6 | 2 |
| Cerises | 1 | 4 |
| Total | =SUM(B2:B4) | =SUM(C2:C4) |
Graphique : barres ; X = Fruits ; Y = Paniers, Caisses"""


@pytest.mark.parametrize(("fruit", "totaux"), [("Pommes", [7, 6]), ("Poires", [6, 11]), ("Cerises", [11, 9])])
async def test_la_somme_et_le_graphique_suivent_les_lignes_restantes(tmp_path, fruit, totaux):
    ligne = next(t for t in VENTES.splitlines() if t.startswith(f"| {fruit}"))
    a = {"format": "xlsx", "content": VENTES, "reprise": "corriger", "a_retirer": [ligne]}
    poser_la_demande(a, [f"Retire les {fruit.lower()}"], deja_rendu=True)
    assert fruit not in a["content"]
    produit = await XlsxSkill(tmp_path).execute(SkillParams(title="Marché", content=a["content"], metadata=a))
    feuille = load_workbook(produit.file_path).active
    debut = next(c.row for c in feuille["A"] if c.value == "Fruits") + 1
    assert [feuille[f"{c}{debut+2}"].value for c in "BC"] == [f"=SUM({c}{debut}:{c}{debut+1})" for c in "BC"]
    assert [sum(feuille[f"{c}{i}"].value for i in [debut, debut+1]) for c in "BC"] == totaux
    assert len(feuille._charts) == 1
    assert len(feuille._charts[0].series) == 2
    assert all(serie.val.numRef.f.endswith(f"${debut+1}") for serie in feuille._charts[0].series)


@pytest.mark.parametrize("formule", ["=B3", "=SUM(B2:B3)", "=SUM(B2:B4)+2"])
def test_une_reference_incertaine_exige_une_nouvelle_lecture(formule):
    from app.services.retouche.retrait_du_fil import verifier_la_reprise

    texte = VENTES.replace("=SUM(B2:B4)", formule)
    a = {"format": "xlsx", "reprise": "corriger", "content": texte, "a_retirer": ["Poires 6 2"]}
    poser_la_demande(a, ["Retire les poires"], deja_rendu=True)
    assert "identique" in verifier_la_reprise(a, "xlsx", texte, "Retire les poires")
    assert a["content"] == texte
