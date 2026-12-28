"""Comparer le tableau montré dans ce fil avec les cellules de la carte Excel."""

from uuid import uuid4

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Message
from app.routers import chat
from app.services.providers.base import LLMProvider
from app.services.tool_confirmations import cartes_du_fil

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

TABLEAU = """Voici les points du marché.

| Point | État | Qui s’en occupe | Note d’origine |
| --- | --- | --- | --- |
| Électricité du stand : à demander à la mairie | À faire | Non désigné | [sources/marche-de-noel.md] |
| Rubans rouges : commander 10 rouleaux | À faire | Non désigné | [sources/fournitures.md] |
| Horaires : pas encore communiqués par l’organisateur | À faire | Non désigné | [sources/marche-de-noel.md] |
| Adresse du marché : information manquante, à préciser | À faire | Non désigné | [sources/marche-de-noel.md] |
| Stand l’après-midi : personne n’est désignée | À décider | Non désigné | [sources/02-compte-rendu.md] |
| Atelier pour enfants le samedi : à trancher | À décider | Non désigné | [sources/02-compte-rendu.md] |

À vérifier avant la création."""
CLASSEUR = "\n".join(ligne for ligne in TABLEAU.splitlines() if ligne.startswith("|") and "Adresse du marché" not in ligne)


async def _carte(client, monkeypatch, demande, avant=TABLEAU, apres=CLASSEUR):
    fil = str(uuid4())
    async with get_session_context() as session:
        session.add(Conversation(id=fil, title="Suivi du marché"))
        await session.flush()
        for role, texte in (("user", "Montre les points dans un tableau."), ("assistant", avant)):
            message = Message(conversation_id=fil, role=role, content=texte)
            chat.memoriser_provenance(message, False)
            session.add(message)
            await session.flush()
    poster = client.post

    async def dans_le_fil(chemin, **options):
        if chemin == "/api/chat/send":
            options["json"]["conversation_id"] = fil
        return await poster(chemin, **options)

    monkeypatch.setattr(client, "post", dans_le_fil)
    appel = flux_outils(LLMProvider.SYNTHETIC, [("generate_document", {
        "format": "xlsx", "title": "Suivi des réunions", "content": apres,
    })])
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [appel, flux_texte("Vérifiez la carte.")])
    arguments = cartes["generate_document"]["confirmation"]["arguments"]
    assert cartes_du_fil(fil)[0]["arguments"].get("_apercu_classeur") == arguments.get("_apercu_classeur")
    return arguments


@pytest.mark.parametrize("demande", [
    "C’est bon. Crée maintenant le classeur Excel avec ces lignes.",
    "Mets tout ça dans un fichier que je puisse ouvrir avec Excel.",
    "Un tableur à partir de ta réponse, merci.",
    "Ça me va, fais le fichier avec ce qu’on vient de voir.",
])
async def test_la_carte_signale_la_ligne_absente_avant_accord(client, monkeypatch, demande):
    carte = await _carte(client, monkeypatch, demande)
    grille = carte["_apercu_classeur"]
    avis = " ".join(grille["constats"])
    assert "Adresse du marché" in avis and "6" in avis and "5" in avis
    assert "Adresse du marché" not in carte["content"]
    assert "Atelier pour enfants" in str(grille["feuilles"])


async def test_un_tableau_complet_dans_un_autre_ordre_ne_declenche_pas_d_alerte(client, monkeypatch):
    lignes = [ligne for ligne in TABLEAU.splitlines() if ligne.startswith("|")]
    contenu = "\n".join(lignes[:2] + lignes[:1:-1])
    carte = await _carte(client, monkeypatch, "Prépare le fichier Excel", apres=contenu)
    assert not carte.get("_apercu_classeur", {}).get("constats")


async def test_un_autre_classeur_avec_colonnes_inversees_et_doublon(client, monkeypatch, tmp_path):
    import json

    from app.services.skills.base import SkillParams
    from app.services.skills.xlsx_generator import XlsxSkill
    from openpyxl import load_workbook

    avant = """Atelier | Salle
---|---
Vitrail | Est
Photo | Nord
Vitrail | Ouest
Dessin | Sud"""
    apres = json.dumps({"headers": ["Salle", "Atelier"], "rows": [
        ["Sud", "Dessin"], ["Est", "Vitrail"], ["Nord", "Photo"],
    ]})
    carte = await _carte(client, monkeypatch, "En Excel s’il te plaît", avant, apres)
    grille = carte["_apercu_classeur"]
    assert "Vitrail" in grille["constats"][0]
    chemin = tmp_path / "ateliers.xlsx"
    await XlsxSkill(tmp_path)._fallback_execute(
        SkillParams(title=carte["title"], content=carte["content"]), "essai", chemin,
    )
    classeur = load_workbook(chemin)
    try:
        assert [c.value for c in classeur.active["B"] if c.value] == ["Atelier", "Dessin", "Vitrail", "Photo"]
    finally:
        classeur.close()


async def test_un_autre_tableau_ne_declenche_pas_de_comparaison(client, monkeypatch):
    carte = await _carte(client, monkeypatch, "Un classeur de tarifs", apres="| Nom | Prix |\n|---|---|\n|Thé|2|")
    assert not carte.get("_apercu_classeur", {}).get("constats")


async def test_un_titre_abrege_dans_le_classeur_ne_cache_pas_la_perte(client, monkeypatch):
    contenu = CLASSEUR.replace("Qui s’en occupe", "Qui").replace("Note d’origine", "Source")
    carte = await _carte(client, monkeypatch, "Mets les points dans Excel.", apres=contenu)
    assert "Adresse du marché" in str(carte["_apercu_classeur"]["constats"])


async def test_un_petit_tableau_json_passe_la_carte_et_le_clic(monkeypatch, tmp_path):
    from app.services.skills import registry
    from app.services.skills.base import SkillParams
    from app.services.skills.essai_avant_carte import refus_du_clic
    from app.services.skills.xlsx_generator import XlsxSkill
    from openpyxl import load_workbook

    skill = XlsxSkill(tmp_path)
    registre = registry.SkillsRegistry()
    registre.register(skill)
    monkeypatch.setattr(registry, "_registry", registre)
    titre = "Ateliers"
    tableau = '{"headers":["Salle","Atelier"],"rows":[["Sud","Dessin"],["Nord","Photo"]]}'
    assert refus_du_clic({"format": "xlsx", "title": titre, "content": tableau}) is None
    resultat = await skill.execute(SkillParams(title=titre, content=tableau))
    classeur = load_workbook(resultat.file_path)
    try:
        assert [c.value for c in classeur.active["B"] if c.value] == ["Atelier", "Dessin", "Photo"]
    finally:
        classeur.close()
    for vide in ('{"headers":["Salle","Atelier"],"rows":[]}', tableau[:-1], "Voici le tableau."):
        assert refus_du_clic({"format": "xlsx", "title": titre, "content": vide})
