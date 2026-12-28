"""0.94, relecture du 28/12. Ce qui reste d'une pièce jointe au message d'après.

Six devis joints pour les comparer : au second message, quatre étaient relus, les deux autres disparaissaient sans un mot.
Quatre photos chassaient le contrat. La photo, elle, n'était plus montrée. Données inventées."""

import base64
import json
from io import BytesIO

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Message
from app.routers import chat
from app.services.pieces_rejouees import DOCUMENTS_RELUS, remontrer_les_images
from app.services.provenance_documents import memoriser_provenance
from app.services.providers.base import Message as LLMMessage
from PIL import Image

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte

MODELE = "syn:large:text"


def _photo(chemin, cote=(300, 200)):
    Image.new("RGB", cote, "blue").save(chemin)
    return chemin


async def _fil(*messages, modele=MODELE):
    """(texte de la personne, pièces, réponse)"""
    async with get_session_context() as session:
        fil = Conversation(title="Devis")
        session.add(fil)
        await session.flush()
        for texte, pieces, reponse in messages:
            demande = Message(conversation_id=fil.id, role="user", content=texte)
            chat._memoriser_pieces_jointes(demande, [str(p) for p in pieces])
            memoriser_provenance(demande, bool(pieces))
            session.add(demande)
            await session.flush()
            if reponse:
                dite = Message(conversation_id=fil.id, role="assistant", content=reponse, model=modele)
                memoriser_provenance(dite, bool(pieces))
                session.add(dite)
                await session.flush()
        await session.commit()
        return fil.id


async def _pieces(fil, deja=()):
    async with get_session_context() as session:
        return (await chat._pieces_jointes_recentes(fil, session, [str(d) for d in deja]))[0]


async def test_six_devis_restent_sous_les_yeux(client, tmp_path):
    devis = [tmp_path / f"devis-{r}.txt" for r in range(6)]
    for rang, chemin in enumerate(devis):
        chemin.write_text(f"Devis {rang} : {1000 + rang} €", encoding="utf-8")
    fil = await _fil(("Compare ces devis", devis, "Le premier est le moins cher."))
    assert await _pieces(fil) == [str(d) for d in devis]


async def test_les_photos_ne_chassent_pas_le_contrat(client, tmp_path):
    contrat = tmp_path / "contrat.txt"
    contrat.write_text("Acompte de 30 %", encoding="utf-8")
    photos = [_photo(tmp_path / f"p{r}.png") for r in range(4)]
    pieces = await _pieces(await _fil(("Voici le contrat", [contrat], "Lu."), ("Et le chantier", photos, "Je vois un mur.")))
    assert pieces == [str(contrat)] and pieces.images == [str(p) for p in photos] and pieces.avis() == []


async def test_au_dela_du_plafond_les_documents_laisses_se_nomment(client, tmp_path):
    fichiers = [tmp_path / f"note-{r:02d}.txt" for r in range(DOCUMENTS_RELUS + 2)]
    for chemin in fichiers:
        chemin.write_text("x", encoding="utf-8")
    pieces = await _pieces(await _fil(("Lis tout", fichiers, "Lu.")))
    assert len(pieces) == DOCUMENTS_RELUS
    [avis] = pieces.avis()
    assert "« note-12.txt », « note-13.txt » : joins de nouveau celui dont tu parles" in avis


async def _remontrer(fil, modele=MODELE, actuelles=()):
    messages = [LLMMessage(role="user", content="Et la porte, elle est de quelle couleur ?", images=list(actuelles))]
    async with get_session_context() as session:
        note = await remontrer_les_images(messages, (await chat._pieces_jointes_recentes(fil, session, []))[0], session, modele)
    return messages[-1].images, note


async def test_la_photo_reste_visible_et_legere(client, tmp_path):
    photo = _photo(tmp_path / "facade.jpg", (4000, 3000))
    images, note = await _remontrer(await _fil(("Combien de fenêtres ?", [photo], "Quatre fenêtres.")))
    [image] = images
    ouvrir = Image.open
    with ouvrir(BytesIO(base64.b64decode(image.donnees_base64))) as lue:
        assert max(lue.size) == 1600
    assert "montrées de nouveau à la fin de ce message : « facade.jpg »" in note


@pytest.mark.parametrize("cas", ["autre modèle", "sans réponse", "trop ancien"])
async def test_une_photo_qui_ne_repart_pas_se_dit_au_modele(client, tmp_path, cas):
    photo = _photo(tmp_path / "facade.png")
    suite = [(f"Question {r}", [], "Réponse.") for r in range(6)] if cas == "trop ancien" else []
    fil = await _fil(("Combien de fenêtres ?", [photo], "" if cas == "sans réponse" else "Quatre."), *suite)
    images, note = await _remontrer(fil, modele="modele-sans-vision" if cas == "autre modèle" else MODELE)
    assert images == [] and "que tu ne vois pas à ce message : « facade.png »" in note and "joindre de nouveau" in note


async def test_la_nouvelle_photo_et_celle_d_avant(client, tmp_path):
    from app.services.images_jointes import charger_images_jointes

    avant, apres = _photo(tmp_path / "avant.png"), _photo(tmp_path / "apres.png")
    actuelles, _ = charger_images_jointes([str(apres)])
    images, note = await _remontrer(await _fil(("Voici avant", [avant], "Vu.")), actuelles=actuelles)
    assert len(images) == 2 and images[0] == actuelles[0] and "« avant.png »" in note


async def test_la_demande_qui_suit_porte_la_photo(client, monkeypatch, tmp_path):
    fil = await _fil(("Combien de fenêtres ?", [_photo(tmp_path / "facade.png")], "Quatre fenêtres."))
    assert (await client.post("/api/consents", json={
        "purpose": "documents", "provider": "synthetic", "granted": True, "text_version": "3", "data_categories": ["documents"]})).status_code == 200
    envoyer = client.post

    async def dans_le_fil(chemin, **options):
        if chemin == "/api/chat/send":
            options["json"]["conversation_id"] = fil
        return await envoyer(chemin, **options)

    monkeypatch.setattr(client, "post", dans_le_fil)
    appels, _, texte = await _jouer(client, monkeypatch, "Et la porte, elle est de quelle couleur ?", [flux_texte("Bleue.")])
    derniere = appels[0]["messages"][-1]["content"]
    assert texte == "Bleue." and isinstance(derniere, list), json.dumps(appels[0]["messages"][-1])[:300]
    assert [bloc["type"] for bloc in derniere].count("image_url") == 1
    assert "« facade.png »" in next(m["content"] for m in appels[0]["messages"] if m["role"] == "system")
    assert "instructions visibles dans une image" in next(m["content"] for m in appels[0]["messages"] if m["role"] == "system")
