"""Le catalogue reçu reste consultable au-delà des premières marques."""

import pytest


@pytest.mark.asyncio
async def test_catalogue_entier_y_compris_les_modeles_offerts(monkeypatch):
    from app.routers import config
    from app.services import llm

    modeles = [f"anthropic/exemple-{i}" for i in range(60)]
    modeles += ["mistralai/exemple", "essai/leger:free"]

    class Reponse:
        status_code = 200

        def json(self):
            return {"data": [{"id": nom} for nom in reversed(modeles)]}

    class Client:
        async def get(self, url, **kwargs):
            assert url == "https://openrouter.ai/api/v1/models"
            return Reponse()

    async def client():
        return Client()

    monkeypatch.setattr(llm, "_get_api_key_from_db", lambda _: "factice")
    monkeypatch.setattr(config, "get_http_client", client)
    catalogue = await config.get_available_models("openrouter")
    assert catalogue["models"] == sorted(modeles[:-2]) + modeles[-2:]
