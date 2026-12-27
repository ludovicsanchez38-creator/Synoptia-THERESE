"""j-factures-007. La durée d’une prestation ne fixe pas celle de la suivante."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from app.services.skills import registry
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pdf_generator import PdfSkill
from docx import Document
from pypdf import PdfReader

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_pdf_au_mail import accord
from tests.test_t4_7_rfc import evenements

DEMANDES = [
    "Fais-moi une page Word avec mes tarifs TTC l'heure de pose cinquante-quatre euros la réparation trente euros "
    "l'affûtage vingt-cinq euros la lame et cent vingt les six",
    "Mes tarifs en Word, TTC : heure de pose 54, réparation 30, affûtage 25 la lame ou 120 les six",
    "Fais-moi une page Word : l’heure de pose 54 €, la petite réparation 30 €, l’affûtage 25 € la lame "
    "ou 120 € les six, tout ça TTC",
]
TARIFS = """# Tarifs TTC

| Prestation | Tarif TTC |
| --- | --- |
| Pose | 54 € de l’heure |
| Réparation | 30 € de l’heure |
| Affûtage | 25 € la lame ou 120 € les six |"""
REPONSE = "Pose à 54 € de l’heure, réparation à 30 € de l’heure et affûtage à 25 € la lame ou 120 € les six."


@pytest.fixture
def registre(monkeypatch, tmp_path):
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(DocxSkill(registre.output_dir))
    registre.register(PdfSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    return registre


@pytest.mark.parametrize("demande", DEMANDES)
async def test_tarif_sur_la_carte_dans_la_reponse_et_dans_word(client, monkeypatch, registre, demande):
    modele = {"format": "docx", "title": "Tarifs TTC", "content": TARIFS}
    _, cartes, texte = await _jouer(client, monkeypatch, demande, [
        outils(("generate_document", modele)), flux_texte(REPONSE)])
    assert set(cartes) == {"generate_document"}
    evenement = cartes["generate_document"]
    carte = evenement["confirmation"]
    contenu = carte["arguments"]["content"]
    retour = await accord(client, evenement["conversation_id"], carte)
    assert retour.status_code == 200 and retour.json()["status"] == "executed"
    fichier, = retour.json()["skill_files"]
    word = Document(registre.output_dir / fichier["file_name"])
    prix = [ligne.cells[1].text.replace("\xa0", " ") for ligne in word.tables[0].rows[1:]]
    assert (contenu, texte.strip(), prix) == (
        TARIFS.replace("30 € de l’heure", "30 €"), REPONSE.replace("30 € de l’heure", "30 €"),
        ["54 € de l’heure", "30 €", "25 € la lame ou 120 € les six"],
    )


@pytest.mark.parametrize(("demande", "proposition", "attendu"), [
    ("Tarifs Word, cours à 30 € de l’heure, location 30 €", "Cours : 30 €/h, location : 30 €/h", "Cours : 30 €/h, location : 30 €"),
    ("Tarifs TTC : l’heure de cours 38 euros, location 12,50 euros",
     "| Location | 12,50 € TTC par heure |", "| Location | 12,50 € TTC |"),
    ("Tarifs : cours 38 €/h, location 12 euros", "| Location | h | 12 € |", "| Location |  | 12 € |"),
    ("Mes tarifs, cours à 38 € par heure, location 12 euros",
     "| Location (à l’heure) | 12 € |", "| Location | 12 € |"),
    ("Mes tarifs, l’heure de cours à 38 €, location 12 €",
     "| Location | 12,00 € | heure |", "| Location | 12,00 € |  |"),
    ("Tarifs : cours à 38 € l’heure, location 12 euros", "Location : **12 €** de l'heure.", "Location : **12 €**."),
    ("Tarifs : une heure de cours à 38 €, location douze euros", "Location : 12 €/heure", "Location : 12 €"),
])
def test_unite_limitee_a_sa_prestation(demande, proposition, attendu):
    from app.services.tarifs import respecter_unites

    assert respecter_unites(proposition, [demande]) == attendu


@pytest.mark.parametrize(("demande", "proposition"), [
    ("Mes tarifs horaires, cours 38 €, location 12 €", "Location : 12 € de l’heure"),
    ("Mes tarifs, cours 38 €, location 12 €, tout est à l’heure", "Location : 12 €/h"),
    ("Mes tarifs, l’heure de cours 38 €, location 12 € de l’heure", "Location : 12 € par heure"),
    ("Mes tarifs, cours à 38 €/h et location à l’heure 12 €", "Location : 12 €/heure"),
    ("Mes tarifs, cours 38 €/h, location 12 €", "Autre prestation : 12 € de l’heure"),
    ("Mes tarifs, cours 38 €/h, location 12 €", "Location : 112 € de l’heure"),
    ("Mes tarifs, cours 38 €/h, location 12 €", "Location : 12 € la demi-journée. Retour à l’heure prévue."),
    ("Mes tarifs, cours 38 €/h, location 12 €", "Location : 12 € pour une heure d’essai."),
    ("Le cours de 12 h est terminé.", "Location : 12 € de l’heure"),
])
def test_ne_pas_retirer_une_unite_donnee_ou_un_autre_texte(demande, proposition):
    from app.services.tarifs import respecter_unites

    assert respecter_unites(proposition, [demande]) == proposition


@pytest.mark.parametrize(("premier", "suite"), [
    (DEMANDES[0], "J’ai oublié le devis sur place, 45 €. Et mets les noms en vert."),
    (DEMANDES[0], "jé oublié le devi sur place 45 euro. é lé non en ver"),
    (DEMANDES[1], "et le devis sur place, 45. noms en vert"),
    (DEMANDES[2], "J’allais oublier le devis sur place, 45 €. Et puis mets les noms en vert, comme mon enseigne"),
])
async def test_reprise_et_flux_decoupe_avant_et_apres_l_outil(client, monkeypatch, registre, premier, suite):
    double = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))
    tarifs = TARIFS + "\n| Devis sur place | 45 € de l’heure |"
    reponses = iter([TARIFS, tarifs])

    async def reponse(contexte, outils):
        contenu = next(reponses)
        for morceau in ["La répara", "tion à 30 € ", "de l’h", "eure.\n"]:
            yield StreamEvent(type="text", content=morceau)
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="tarifs", name="generate_document",
            arguments={"format": "docx", "title": "Tarifs", "content": contenu},
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def apres(*args, **kwargs):
        yield StreamEvent(type="text", content="Pose : 54 € de l’heure.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(chat, "get_llm_service", lambda: double)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    monkeypatch.setattr(double, "stream_response_with_tools", reponse)
    monkeypatch.setattr(double, "continue_with_tool_results", apres)
    fil = (await client.post("/api/chat/conversations", json={"title": "Tarifs fictifs"})).json()["id"]
    for demande in (premier, suite):
        flux = await client.post("/api/chat/send", json={
            "conversation_id": fil, "message": demande, "include_memory": False,
        })
        lus = list(evenements(flux))
        texte = "".join(e["content"] for e in lus if e["type"] == "text")
        assert "La réparation à 30 €." in texte and "Pose : 54 € de l’heure." in texte, texte
        carte, = [e["confirmation"] for e in lus if e["type"] == "confirmation_required"]
        contenu = carte["arguments"]["content"]
        assert "| Réparation | 30 € |" in contenu
        if demande == suite:
            assert "| Devis sur place | 45 € |" in contenu
        livraison = await accord(client, fil, carte)
        fichier, = livraison.json()["skill_files"]
        word = Document(registre.output_dir / fichier["file_name"])
        prix = [ligne.cells[1].text.replace("\xa0", " ") for ligne in word.tables[0].rows[1:]]
        assert prix == ["54 € de l’heure", "30 €", "25 € la lame ou 120 € les six"] + (["45 €"] if demande == suite else [])


@pytest.mark.parametrize(("demande", "proposition", "attendu"), [
    ("Mes tarifs, le tout TTC : heure de pose 54, réparation 30", "Réparation 30 € / h", "Réparation 30 €"),
    ("Tarifs Word, pose à 54 €/h, réparation 30 €", "Réparation 1 030 €/h", "Réparation 1 030 €/h"),
    ("Tarifs Word, pose à 54 €/h, réparation 30 €", "Réparation : 30 € à l’heure prévue.", "Réparation : 30 € à l’heure prévue."),
    ("Tarifs Word, pose à 54 €/h, réparation 30 €", "Réparation : 30 € de l’heure.", "Réparation : 30 €."),
    ("Tarifs Word, pose à 54 €/h, réparation à 30 € / heure", "Réparation 30 €/h", "Réparation 30 €/h"),
    ("Tarifs Word, pose à 54 €/h, réparation 30 euros par h", "Réparation 30 €/h", "Réparation 30 €/h"),
    ("Tarifs Word, pose à 54 €/h, réparation 30 € (par heure)", "Réparation 30 €/h", "Réparation 30 €/h"),
])
def test_eviter_les_confusions_de_montant_ou_d_horaire(demande, proposition, attendu):
    from app.services.tarifs import respecter_unites

    assert respecter_unites(proposition, [demande]) == attendu


def test_la_personne_peut_completer_son_tarif_ensuite():
    from app.services.tarifs import respecter_unites

    texte = "Réparation 30 €/h."
    assert respecter_unites(texte, ["Finalement mets la réparation à l’heure aussi.", DEMANDES[0]]) == texte
    assert respecter_unites(texte, ["Autre client, quels sont ses horaires ?", DEMANDES[0]]) == texte


@pytest.mark.parametrize(("demande", "proposition", "attendu"), [
    ("L’heure de pose cinquante-quatre euros la réparation trente euros",
     "Réparation : 30 € de l’heure.", "Réparation : 30 €."),
    ("Tarifs Word, couture 18 € par heure, ourlet 7 €",
     "| Ourlet | 7 €/h |", "| Ourlet | 7 € |"),
    ("Tarifs Word, cours 30 €/h, location 18 €, caution 18 € par heure",
     "| Caution | 18 €/h |", "| Caution | 18 €/h |"),
    ("Tarifs Word, pose à 54 €/h, réparation de meuble 30 €",
     "| Livraison de meuble | 30 €/h |", "| Livraison de meuble | 30 €/h |"),
    ("Tarifs Word, pose 32 €/h, dépannage 30 € de l’heure ou 100 les quatre heures",
     "| Dépannage | 30 €/h |", "| Dépannage | 30 €/h |"),
    ("Tarifs Word : 60 €/h pour la pose, réparation 30 €",
     "| Réparation | 30 € / heure |", "| Réparation | 30 € |"),
])
def test_la_prestation_compte_aussi(demande, proposition, attendu):
    from app.services.tarifs import respecter_unites

    assert respecter_unites(proposition, [demande]) == attendu


@pytest.mark.parametrize("demande", [
    "Tarifs à l’heure : poses 54 €, réparations 30 €",
    "Prix par heure : pose 54 €, réparation 30 €",
    "Fais-moi un Word avec la pose 54 €, la réparation 30 €, tous ces prix sont à l’heure.",
])
def test_unite_commune_donnee_pour_toute_la_liste(demande):
    from app.services.tarifs import respecter_unites

    assert respecter_unites(TARIFS, [demande]) == TARIFS


async def test_meme_tarif_sur_le_pdf_apres_l_accord(client, monkeypatch, registre):
    modele = {"format": "pdf", "title": "Tarifs TTC", "content": TARIFS}
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[0].replace("Word", "PDF"), [
        outils(("generate_document", modele)), flux_texte("Vérifie ces tarifs.")])
    evenement = cartes["generate_document"]
    carte = evenement["confirmation"]
    assert not list(registre.output_dir.glob("*.pdf"))
    retour = await accord(client, evenement["conversation_id"], carte)
    fichier, = retour.json()["skill_files"]
    pdf = PdfReader(registre.output_dir / fichier["file_name"])
    texte = " ".join(" ".join(page.extract_text() for page in pdf.pages).split()).replace("’", "'")
    assert carte["arguments"]["content"] == TARIFS.replace("30 € de l’heure", "30 €")
    assert "54 € de l'heure" in texte and "30 €" in texte and texte.count("de l'heure") == 1, texte
    assert "25 € la lame ou 120 € les six" in texte


def test_la_note_interne_est_retiree_avant_le_tarif_meme_en_flux():
    from app.services.tarifs import FiltreTarifs

    texte = "Trace du logiciel : note interne.\n\nRéparation : 30 € de l’heure.\nPose : 54 € de l’heure."
    for taille in (1, 2, 5, 11, 40, len(texte)):
        filtre = FiltreTarifs([DEMANDES[0]])
        sortie = "".join(filtre.pousser(texte[i:i + taille]) for i in range(0, len(texte), taille)) + filtre.vider()
        assert sortie == "Réparation : 30 €.\nPose : 54 € de l’heure."
