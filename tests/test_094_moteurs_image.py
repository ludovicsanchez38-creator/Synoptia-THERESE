"""Changer un moteur d’image sans changer le destinataire de l’accord ni le marquage."""

import base64
import sys
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import AIGeneration
from app.services import image_generator as images
from app.services.consentements import enregistrer_accord
from app.services.image_generator import ImageGeneratorService, ImageProvider
from PIL import Image

OPENAI, GEMINI, FAL = ImageProvider.OPENAI, ImageProvider.GEMINI, ImageProvider.FAL
FICTIVE = "valeur-factice-du-double"


@pytest.fixture
def moteurs(client, monkeypatch, tmp_path):
    import google

    for moteur in ImageProvider:
        enregistrer_accord("images", moteur.value, True, "3", [])
    monkeypatch.setattr(images, "_get_api_key_from_db", lambda _: FICTIVE)
    flux = BytesIO()
    Image.new("RGB", (4, 4), "red").save(flux, format="PNG")
    png = flux.getvalue()
    (tmp_path / "modele.png").write_bytes(png)
    retour = SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(png))])
    creer, retoucher = Mock(return_value=retour), Mock(return_value=retour)
    openai = SimpleNamespace(images=SimpleNamespace(generate=creer, edit=retoucher))
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=lambda **kw: openai))
    donnees = SimpleNamespace(parts=[SimpleNamespace(data=png)])
    gemini = Mock(return_value=SimpleNamespace(candidates=[SimpleNamespace(content=donnees)]))
    genai = SimpleNamespace(
        Client=lambda **kw: SimpleNamespace(models=SimpleNamespace(generate_content=gemini)),
        types=SimpleNamespace(GenerateContentConfig=lambda **kw: kw, ImageConfig=lambda **kw: kw, HttpOptions=lambda **kw: kw),
    )
    monkeypatch.setattr(google, "genai", genai, raising=False)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    requete = httpx.Request("POST", "https://exemple.invalid")
    fal = AsyncMock(return_value=httpx.Response(200, json={"images": [{"url": "https://exemple.invalid/image"}]}, request=requete))
    lire = AsyncMock(return_value=httpx.Response(200, content=png, request=requete))
    monkeypatch.setattr("app.services.http_client.get_http_client", AsyncMock(return_value=SimpleNamespace(post=fal, get=lire)))
    return {OPENAI: creer, GEMINI: gemini, FAL: fal}, retoucher


@pytest.mark.parametrize(("moteur", "nom", "fournisseur"), [
    (OPENAI, "gpt-image-2", "openai"), (GEMINI, "gemini-3.1-flash-image-preview", "gemini"), (FAL, "fal-ai/flux-pro/v1.1", "fal"),
])
@pytest.mark.parametrize("nouveau", [False, True])
async def test_un_seul_choix_pour_l_appel_et_la_provenance(tmp_path, monkeypatch, moteurs, moteur, nom, fournisseur, nouveau):
    appels, _ = moteurs
    if nouveau:
        nom = "essai-image-094"
        monkeypatch.setitem(images.MOTEURS_IMAGE[moteur.value], "modele", nom)
    resultat = await ImageGeneratorService(tmp_path).generate("Un atelier", moteur)
    assert resultat.provider == moteur.value
    if moteur == FAL:
        assert appels[FAL].call_args.args[0] == "https://fal.run/" + nom
    else:
        assert appels[moteur].call_args.kwargs["model"] == nom
    with get_sync_session() as session:
        trace = session.get(AIGeneration, resultat.id)
        assert (trace.provider, trace.model) == (fournisseur, nom)
    assert sum(a.call_count for a in appels.values()) == 1


@pytest.mark.parametrize("nouveau", [False, True])
async def test_la_retouche_omet_le_parametre_incompatible(tmp_path, monkeypatch, moteurs, nouveau):
    appels, retoucher = moteurs
    if nouveau:
        monkeypatch.setitem(images.MOTEURS_IMAGE[OPENAI.value], "modele", "essai-photo")
    resultat = await ImageGeneratorService(tmp_path).generate("Un toit vert", OPENAI, reference_image_path=str(tmp_path / "modele.png"))
    params = retoucher.call_args.kwargs
    if nouveau:
        assert "input_fidelity" not in params
    else:
        assert params["input_fidelity"] == "high"
    assert params["model"] == ("essai-photo" if nouveau else "gpt-image-2")
    with get_sync_session() as session:
        assert session.get(AIGeneration, resultat.id).model == params["model"]
    assert retoucher.call_count == 1 and not any(a.called for a in appels.values())


@pytest.mark.parametrize(("moteur", "statut"), [(OPENAI, 404), (GEMINI, 404), (FAL, 410), (OPENAI, 400)])
async def test_le_refus_indique_le_geste_sans_changer_de_service(client, moteurs, moteur, statut, caplog):
    appels, _ = moteurs
    if moteur == FAL:
        requete = httpx.Request("POST", "https://exemple.invalid")
        refus = httpx.HTTPStatusError(FICTIVE, request=requete, response=httpx.Response(statut, request=requete))
    else:
        refus = RuntimeError(FICTIVE)
        if moteur == GEMINI:
            refus.code = statut
        else:
            refus.status_code = statut
            refus.code = "model_not_found" if statut == 404 else "unsupported_parameter"
            refus.param = "input_fidelity" if statut == 400 else "model"
    appels[moteur].side_effect = refus
    reponse = await client.post("/api/images/generate", json={"prompt": "Un atelier", "provider": moteur.value})
    assert FICTIVE not in reponse.text + caplog.text
    assert reponse.status_code == 400
    message = reponse.json()["message"]
    assert "autre moteur" in message and "THÉRÈSE" in message
    assert sum(a.call_count for a in appels.values()) == 1


@pytest.mark.parametrize("moteur", [FAL, OPENAI])
async def test_image_expiree_apres_creation_ne_declenche_pas_de_nouvelle_demande(client, moteurs, monkeypatch, moteur):
    appels, _ = moteurs
    url = "https://exemple.invalid/image"
    if moteur == OPENAI:
        appels[OPENAI].return_value = SimpleNamespace(data=[SimpleNamespace(url=url)])
    lire = AsyncMock(return_value=httpx.Response(404, request=httpx.Request("GET", url), content=b"expire"))
    transport = SimpleNamespace(post=appels[FAL], get=lire)
    monkeypatch.setattr("app.services.http_client.get_http_client", AsyncMock(return_value=transport))
    reponse = await client.post("/api/images/generate", json={"prompt": "Un atelier", "provider": moteur.value})
    assert reponse.status_code == 400
    assert "télécharg" in reponse.json()["message"] and "autre moteur" not in reponse.text
    assert sum(a.call_count for a in appels.values()) == lire.await_count == 1


@pytest.mark.parametrize("statut", [401, 429])
async def test_les_autres_refus_ne_signalent_pas_un_retrait(client, moteurs, statut, caplog):
    appels, _ = moteurs
    refus = RuntimeError(FICTIVE)
    refus.status_code = statut
    appels[OPENAI].side_effect = refus
    reponse = await client.post("/api/images/generate", json={"prompt": "Un atelier", "provider": OPENAI.value})
    assert reponse.status_code == 500
    assert "autre moteur" not in reponse.text
    assert FICTIVE not in reponse.text + caplog.text
    assert sum(a.call_count for a in appels.values()) == 1


async def test_corps_de_la_retouche_avec_le_sdk_sans_reseau(client, monkeypatch, tmp_path):
    enregistrer_accord("images", OPENAI.value, True, "3", [])
    monkeypatch.setattr(images, "_get_api_key_from_db", lambda _: FICTIVE)
    monkeypatch.setitem(images.MOTEURS_IMAGE[OPENAI.value], "modele", "essai-photo")
    reference = tmp_path / "toit.png"
    Image.new("RGB", (4, 4), "red").save(reference)
    corps = []

    def repondre(requete):
        corps.append(requete.content)
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(reference.read_bytes()).decode()}]})

    transport = httpx.MockTransport(repondre)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, request: transport.handle_request(request))
    await ImageGeneratorService(tmp_path).generate("Un toit vert", OPENAI, reference_image_path=str(reference))
    assert len(corps) == 1
    assert b"essai-photo" in corps[0] and b"input_fidelity" not in corps[0]


def test_la_commande_fal_affiche_le_modele_choisi(monkeypatch):
    from app.services.command_registry import CommandRegistry

    monkeypatch.setitem(images.MOTEURS_IMAGE[FAL.value], "nom", "Croquis C")
    registre = CommandRegistry()
    registre._register_builtin_commands()
    commande = registre._commands["image-fal"]
    assert commande.description == "Générer une image avec Croquis C"
    assert commande.image_config["provider"] == FAL.value
