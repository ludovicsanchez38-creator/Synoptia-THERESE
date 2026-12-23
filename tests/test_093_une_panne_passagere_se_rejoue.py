"""0.93 (Plateau, passe 11) : trois demandes de suite perdues sur « service indisponible (erreur 503) », alors que la même, une seconde plus tard, passait."""
import httpx
import pytest
from app.services.providers import mistral
from app.services.providers.base import LLMConfig, LLMProvider

JUSTE = 'data: {"choices":[{"delta":{"content":"Bonjour"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'


OUTIL = [{"type": "function", "function": {"name": "read_emails", "description": "", "parameters": {"type": "object", "properties": {}}}}]


async def _jouer(monkeypatch, codes, outils=OUTIL):
    appels = []

    def repondre(requete):
        code = codes[min(len(appels), len(codes) - 1)]
        appels.append(code)
        return httpx.Response(code, text=JUSTE if code == 200 else "{}", headers={"content-type": "text/event-stream"})

    async def dormir(duree):
        appels.append(duree)

    monkeypatch.setattr(mistral.asyncio, "sleep", dormir)
    async with httpx.AsyncClient(transport=httpx.MockTransport(repondre)) as client:
        fournisseur = mistral.MistralProvider(LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-5-0-flash", api_key="x"), client)
        recus = [e async for e in fournisseur.stream(None, [{"role": "user", "content": "Bonjour"}], outils)]
    return appels, recus


async def test_une_panne_d_une_seconde_ne_se_voit_pas(monkeypatch):
    appels, recus = await _jouer(monkeypatch, [503, 200])
    assert appels == [503, 1.0, 200] and [e.content for e in recus if e.type == "text"] == ["Bonjour"] and not any(e.type == "error" for e in recus)


async def test_une_vraie_panne_se_dit_apres_deux_nouveaux_essais(monkeypatch):
    appels, recus = await _jouer(monkeypatch, [503])
    assert appels == [503, 1.0, 503, 3.0, 503] and [e.type for e in recus] == ["error"]


@pytest.mark.parametrize("code", [400, 401, 402, 429])
async def test_une_cle_un_credit_ou_une_limite_ne_se_rejoue_pas(monkeypatch, code):
    appels, recus = await _jouer(monkeypatch, [code])
    assert appels == [code] and [e.type for e in recus] == ["error"]


async def test_sans_outils_rien_ne_change(monkeypatch):
    appels, recus = await _jouer(monkeypatch, [503], None)
    assert appels == [503] and [e.type for e in recus] == ["error"]
