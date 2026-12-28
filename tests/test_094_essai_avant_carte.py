"""Un document que la création refuserait revient au modèle avant sa carte. Avant : la personne disait oui, puis lisait « Données!B6 donne #VALUE! »."""
import pytest
from app.services import carte_executable
from app.services.skills import get_skills_registry, init_skills

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils

JUSTE = "| Poste | Montant (€) |\n|---|---|\n| Bois | 120 |\n| Colle | 30 |\n| Total | =SUM(B2:B3) |"
FAUX = {
    "autre onglet": ("xlsx", JUSTE.replace("=SUM(B2:B3)", "=SUM(B2:B3)+Achats!B9")),
    "texte additionné": ("xlsx", JUSTE.replace("| 30 |", "| 30 à 40 |")),
    "sans tableau": ("xlsx", "Bois 120 et colle 30"),
    "word vide": ("docx", "Voici le document demandé."),
    "diapositives répétées": ("pptx", "\n---\n".join(["## Un\n- A", "## Deux\n- B", "## Trois\n- C"] * 3)),
}


def _appel(fmt, contenu):
    return outils(("generate_document", {"format": fmt, "title": "Achats", "content": contenu}))


@pytest.fixture(autouse=True)
async def _registre():
    await init_skills()


@pytest.mark.parametrize("cas", FAUX)
async def test_le_modele_corrige_et_une_seule_carte_se_pose(client, monkeypatch, cas):
    fmt, faux = FAUX[cas]
    avant = set(get_skills_registry().output_dir.iterdir())
    appels, cartes, texte = await _jouer(client, monkeypatch, "Fais-moi le fichier de mes achats, un excel, un word ou un powerpoint", [
        _appel(fmt, faux), _appel("xlsx", JUSTE), flux_texte("C’est prêt.")])
    rendu = [m["content"] for m in appels[1]["messages"] if m.get("role") == "tool"][-1]
    assert rendu.startswith("Aucune carte posée") and len(appels) == 3 and "Aucun fichier" not in texte
    assert set(get_skills_registry().output_dir.iterdir()) == avant, "l'essai ne laisse aucun fichier"
    carte = cartes["generate_document"]
    oui = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": carte["conversation_id"]})
    assert "Document XLSX créé" in oui.json()["result"]


async def test_sans_carte_la_reponse_ne_dit_pas_que_c_est_pret(client, monkeypatch):
    _, cartes, texte = await _jouer(client, monkeypatch, "Fais-moi un excel de mes achats", [
        *[_appel(*FAUX["autre onglet"])] * 3, flux_texte("Ton classeur est prêt, valide la carte."), flux_texte("Voilà.")])
    assert not cartes and "Aucun fichier n’est préparé et aucune carte n’attend." in texte


async def test_une_question_du_modele_se_lit_seule(client, monkeypatch):
    _, cartes, texte = await _jouer(client, monkeypatch, "Fais-moi un excel de mes achats", [
        _appel(*FAUX["autre onglet"]), flux_texte("Quel onglet porte tes achats ?")])
    assert not cartes and texte.strip() == "Quel onglet porte tes achats ?"


@pytest.mark.parametrize("arguments", [
    {"format": "xlsx", "title": "Achats", "content": JUSTE}, {"format": "docx", "title": "Fermé", "content": "# FERMÉ", "_affiche": True},
    {"format": "docx", "title": "Fermé", "content": "FERMÉ", "_affiche": True}, {"format": "pdf", "title": "x", "content": "x"},
    {"format": "xlsx", "title": "Copie", "content": FAUX["autre onglet"][1], "_retouche": {"nom": "a.xlsx"}}])
def test_ce_que_le_clic_accepte_garde_sa_carte(arguments):
    assert carte_executable.motif("generate_document", arguments) is None


async def test_une_affiche_d_un_seul_mot_se_cree(tmp_path):
    """« FERMÉ », en grand : la carte était acceptée, puis « le document de repli n'est pas exploitable »."""
    from app.services.skills.base import SkillParams
    from app.services.skills.docx_generator import DocxSkill
    from docx import Document

    rendu = await DocxSkill(tmp_path).execute(SkillParams(title="Affiche", content="FERMÉ", metadata={"_affiche": True}))
    assert [p.text for p in Document(str(rendu.file_path)).paragraphs if p.text.strip()] == ["FERMÉ"]
