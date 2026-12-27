"""j-documents-001. Le logo suit le brouillon, puis l'archive de la pièce émise."""

from base64 import b64encode
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from app.routers import invoices
from app.services.user_profile import set_cached_profile
from PIL import Image
from pypdf import PdfReader


def _image(couleur):
    sortie = BytesIO()
    Image.new("RGBA", (160, 60), couleur).save(sortie, format="PNG")
    return b64encode(sortie.getvalue()).decode("ascii")


@pytest.mark.asyncio
@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_le_bandeau_est_seul_a_changer_sur_toutes_les_pages(client, monkeypatch, tmp_path, genre):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    profil = {"name": "Inès Exemple", "address": "Lyon", "siret": "99988877900009", "legal_form": "EI"}
    assert (await client.post("/api/config/profile", json=profil)).status_code == 200
    contact = (await client.post("/api/memory/contacts", json={"first_name": "Ariane", "address": "Paris"})).json()
    piece = await client.post("/api/invoices/", json={
        "contact_id": contact["id"], "document_type": genre,
        "lines": [{"description": f"Reliure {n}", "quantity": 1, "unit_price_ht": 10, "tva_rate": 20} for n in range(35)],
    })
    chemin = f"/api/invoices/{piece.json()['id']}"

    async def pdf():
        reponse = await client.get(f"{chemin}/pdf")
        assert reponse.status_code == 200, reponse.text
        return Path(reponse.json()["pdf_path"])

    sans = PdfReader(await pdf())
    assert len(sans.pages) > 1 and not any(page.images for page in sans.pages)
    assert (await client.post("/api/config/profile", json={**profil, "logo": _image("red")})).status_code == 200
    set_cached_profile(None)
    avec = PdfReader(await pdf())
    assert [p.extract_text() for p in sans.pages] == [p.extract_text() for p in avec.pages]
    assert "420,00" in "".join(p.extract_text() for p in avec.pages)
    for page in avec.pages:
        assert len(page.images) == 1
        assert page.images[0].image.size == (160, 60)
        assert page.images[0].image.convert("RGB").getpixel((0, 0)) == (255, 0, 0)

    if genre == "facture":
        assert (await client.put(chemin, json={"status": "sent"})).status_code == 200
        original = await pdf()
        empreinte = original.read_bytes()
        assert len(PdfReader(original).pages[0].images) == 1
        assert (await client.post("/api/config/profile", json={**profil, "logo": _image("blue")})).status_code == 200
        assert (await client.patch(f"{chemin}/mark-paid", json={})).status_code == 200
        copie = await pdf()
        assert original != copie and original.read_bytes() == empreinte
        page = PdfReader(copie).pages[0]
        assert "Payée" in page.extract_text()
        assert page.images[0].image.convert("RGB").getpixel((0, 0)) == (255, 0, 0)
