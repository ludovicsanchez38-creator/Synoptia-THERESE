"""Le petit modèle doit recevoir une distinction explicite utilisateur/assistante."""
import pytest

from tests.test_r2_3_outil import fournisseur  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.parametrize('nom', ['Élise Maquette', 'Noé Atelier'])
async def test_identite_et_regles_du_profil_desambiguees_dans_le_payload(client, db_session, fournisseur, nom):  # noqa: F811
    rep = await client.post('/api/config/profile', json={'name': nom,
        'context': 'Règle 3 : préfixe LOUTRE-VIOLETTE.'})
    assert rep.status_code == 200
    await client.post('/api/chat/send', json={'message': 'Qui suis-je ?', 'stream': True})
    systeme = fournisseur[2][-1]['system']
    assert f'Tu es {nom}' in systeme
    assert systeme.rfind(nom) > systeme.index('Honnêteté sur les données')
    assert 'règles numérotées de son profil' in systeme
    assert 'LOUTRE-VIOLETTE' in systeme


@pytest.mark.asyncio
@pytest.mark.parametrize("ancien", [True, False], ids=["profil-deja-indexe", "nouveau-profil"])
async def test_le_profil_ne_donne_pas_la_propriete_de_l_application(client, fournisseur, monkeypatch, ancien):  # noqa: F811
    """j-parite-040. Garder les faits saisis et le texte du contact voisin."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from app.routers import chat
    from app.services import user_profile

    profil = user_profile.UserProfile(name="Éric Morel", role="Ingénieur", company="Bureau d’études")
    index = SimpleNamespace(delete_by_entity=Mock(), async_add_memory=AsyncMock(), async_search=AsyncMock())
    monkeypatch.setattr(user_profile, "get_qdrant_service", lambda: index)
    monkeypatch.setattr(chat, "get_qdrant_service", lambda: index)
    if ancien:
        texte = (
            "Propriétaire de THÉRÈSE: Éric Morel\nEntreprise: Bureau d’études\nRôle: Ingénieur\n"
            "L'utilisateur principal de cette application.\nLa personne qui utilise THÉRÈSE.\nLe propriétaire du compte."
        )
    else:
        await user_profile._embed_profile(profil)
        ajoute = index.async_add_memory.await_args.kwargs
        assert ajoute["entity_id"] == "owner_profile" and ajoute["memory_type"] == "owner"
        texte = ajoute["text"]
        assert "Propriétaire de THÉRÈSE" not in texte
    index.async_search.return_value = [
        {"type": "owner", "entity_id": "owner_profile", "text": texte, "score": 0.9},
        {"type": "contact", "text": "Propriétaire du gîte", "metadata": {"name": "Lou"}, "score": 0.8},
    ]
    reponse = await client.post("/api/chat/send", json={
        "message": "Qui suis-je ?", "stream": True, "include_memory": True,
    })
    assert reponse.status_code == 200
    systeme = fournisseur[2][-1]["system"]
    assert "Éric Morel" in systeme and "Ingénieur" in systeme and "Bureau d’études" in systeme
    assert "Propriétaire du gîte" in systeme and "[Source: memoire]" in systeme
    assert "Personne qui utilise THÉRÈSE" in systeme
    assert "Propriétaire de THÉRÈSE" not in systeme
    assert "utilisateur principal" not in systeme and "propriétaire du compte" not in systeme


def test_ne_pas_corriger_les_mots_saisis_par_la_personne():
    from app.services.user_profile import texte_du_profil_indexe

    texte = "Propriétaire de THÉRÈSE: Éric Morel\nRôle: Propriétaire du gîte"
    assert texte_du_profil_indexe(texte) == texte
