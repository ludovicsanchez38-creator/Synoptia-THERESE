"""0.94, relecture du 28/12. La requête entière, telle que le fournisseur la reçoit : la bonne personne, et personne d'autre.

Les essais voisins jugent chaque morceau. Celui-ci lit ce qui part vraiment : consigne, fiches du carnet, fiches mémoire, messages.
Personnes, numéros et adresses inventés."""

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from app.routers import chat
from app.services import memory_cards as service

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte

GENS = [("Paul", "Martin", "06 11 11 11 11", "12 rue des Lilas"), ("Anne", "Martin", "06 22 22 22 22", "12 rue des Lilas"), ("Sophie", "Martineau", "06 33 33 33 33", "14 rue des Lilas"),
        ("Claire", "Roy", "06 44 44 44 44", "6 avenue du Verdon"), ("Claire", "Leroy", "06 55 55 55 55", "16 avenue du Verdon"), ("Zoé", "Le Goff", "06 66 66 66 66", "7 chemin des Oliviers"),
        ("Marie", "d’Hauteville", "06 77 77 77 77", "1 montée des Vraies-Richesses")]
NUMEROS = {f"{p} {n}": tel for p, n, tel, _ in GENS}


@pytest.fixture
async def carnet(client, monkeypatch):
    lignes = [Contact(first_name=p, last_name=n, phone=t, address=a, scope="global") for p, n, t, a in GENS]
    async with get_session_context() as session:
        session.add_all(lignes)
        await session.commit()
        for ligne in lignes:
            await session.refresh(ligne)

    class Index:
        """Il rapproche tout le monde, avec d'anciens numéros."""

        async def async_search(self, **_):
            return [{"type": "contact", "entity_id": c.id, "text": f"Contact: {c.display_name}\nTéléphone: 09 99 99 99 99", "score": 0.6, "metadata": {"name": c.display_name}} for c in lignes]

    monkeypatch.setattr(chat, "get_qdrant_service", Index)
    par_nom = {c.display_name: c.id for c in lignes}
    for nom, note in (("Paul Martin", "Paie toujours en trois fois"), ("Anne Martin", "Préfère le chêne clair")):
        await service.ecrire({"kind": "preference", "subject": nom, "title": "Habitude", "content": note, "contact_id": par_nom[nom]})
    assert (await client.post("/api/consents", json={
        "purpose": "llm", "provider": "synthetic", "granted": True, "text_version": "3", "data_categories": ["messages", "contexte utile", "memory_cards_r2_v1"]})).status_code == 200
    return lignes


async def _requete(client, monkeypatch, phrase):
    envoyer = client.post

    async def avec_la_memoire(chemin, **options):
        if chemin == "/api/consents":  # `_jouer` redonne un accord plus étroit.
            options["json"]["data_categories"] = ["messages", "contexte utile", "memory_cards_r2_v1"]
        if chemin == "/api/chat/send":
            options["json"]["include_memory"] = True
        return await envoyer(chemin, **options)

    with monkeypatch.context() as m:
        m.setattr(client, "post", avec_la_memoire)
        appels, _, _ = await _jouer(client, m, phrase, [flux_texte("Voici.")])
    return "\n".join(m["content"] if isinstance(m["content"], str) else str(m["content"]) for m in appels[0]["messages"])


@pytest.mark.parametrize(("phrase", "attendus", "notes"), [
    ("Le numéro d'Anne Martin ?", {"Anne Martin"}, {"Préfère le chêne clair"}),
    ("Prépare un mot pour Mme Roy", {"Claire Roy"}, set()),
    ("Envoie un message à mme d'hauteville", {"Marie d’Hauteville"}, set()),
    ("tu as le tel de zoe le goff", {"Zoé Le Goff"}, set()),
    ("M. Martin a appelé, son numéro ?", {"Paul Martin", "Anne Martin"}, {"Préfère le chêne clair", "Paie toujours en trois fois"}),
    ("C'est quoi un DTU ?", set(), set()),
    ("Rédige une affiche pour mes portes ouvertes", set(), set()),
])
async def test_ce_que_le_fournisseur_recoit(client, monkeypatch, carnet, phrase, attendus, notes):
    texte = await _requete(client, monkeypatch, phrase)
    assert {nom for nom, numero in NUMEROS.items() if numero in texte} == attendus
    assert {n for n in ("Paie toujours en trois fois", "Préfère le chêne clair") if n in texte} == notes
    assert "09 99 99 99 99" not in texte, "l'ancien numéro gardé par l'index ne part plus"
    assert ("Plusieurs personnes du carnet portent ce nom" in texte) is (len(attendus) > 1)
    assert not notes or '"personne":"' in texte
