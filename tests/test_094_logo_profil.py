"""j-documents-001. Le logo reste dans le profil local, hors des consignes du modèle."""

from base64 import b64decode, b64encode
from io import BytesIO

import pytest
from app.services.user_profile import get_cached_profile, set_cached_profile
from PIL import Image, ImageFile, PngImagePlugin

PROFIL = "/api/config/profile"


def _logo(fmt="PNG", taille=(960, 320)):
    sortie = BytesIO()
    infos = PngImagePlugin.PngInfo()
    infos.add_text("Comment", "à ne pas imprimer")
    image = Image.new("RGBA", taille, (10, 80, 140, 180))
    if fmt == "JPEG":
        image = image.convert("RGB")
    image.save(sortie, format=fmt, pnginfo=infos)
    return b64encode(sortie.getvalue()).decode("ascii")


@pytest.mark.asyncio
@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
async def test_logo_relu_apres_redemarrage_hors_contexte_et_retrait_explicite(client, fmt):
    profil = {"name": "Inès", "company": "Relieur du port"}
    enregistre = await client.post(PROFIL, json={**profil, "logo": _logo(fmt)})
    assert enregistre.status_code == 200
    logo = enregistre.json().get("logo_png")
    assert logo
    lecteur = ImageFile.Parser()
    lecteur.feed(b64decode(logo))
    with lecteur.close() as image:
        assert image.format == "PNG" and image.size == (720, 240)
        assert "Comment" not in image.info
        if fmt == "PNG":
            assert image.convert("RGBA").getpixel((0, 0))[3] == 180
    set_cached_profile(None)
    assert (await client.get(PROFIL)).json()["logo_png"] == logo
    lu = get_cached_profile()
    assert logo not in lu.format_for_llm() + lu.format_brief() + repr(lu)
    # La mise en route et les anciennes interfaces ne connaissent pas ce champ.
    assert (await client.post(PROFIL, json=profil)).json()["logo_png"] == logo
    assert (await client.post(PROFIL, json={**profil, "logo": ""})).status_code == 200
    set_cached_profile(None)
    assert not (await client.get(PROFIL)).json()["logo_png"]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["chemin/vers/image.png", "bm9u", "PHN2Zy8+", _logo("GIF"), _logo(taille=(4200, 3000))],
                         ids=["chemin", "illisible", "svg", "gif", "trop-de-pixels"])
async def test_le_refus_du_logo_preserve_tout_le_profil(client, source):
    avant = (await client.post(PROFIL, json={"name": "Inès", "logo": _logo()})).json()
    refuse = await client.post(PROFIL, json={"name": "Autre", "logo": source})
    assert refuse.status_code == 400
    assert "logo" in refuse.json()["message"].lower() and source not in refuse.text
    assert (await client.get(PROFIL)).json() == avant
