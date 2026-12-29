"""Le bandeau d'un avoir reprend le logo, sans emprunter les coordonnées de règlement."""
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from app.routers import invoices
from pypdf import PdfReader

from tests.test_094_iban import FR, enregistrer
from tests.test_094_logo_pdf import _image
from tests.test_094_pdf_au_mail import creer, emettre


@pytest.mark.parametrize("couleur", ["red", "navy", None])
async def test_logo_de_l_avoir_sans_appel_de_paiement(client, monkeypatch, tmp_path, couleur):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    await enregistrer(client, iban=FR, logo=_image(couleur) if couleur else "")
    facture = await emettre(await creer())
    conversion = await client.post(f"/api/invoices/{facture.id}/convert", json={"target_type": "avoir"})
    assert conversion.status_code == 200
    rendu = await client.get(f"/api/invoices/{conversion.json()['id']}/pdf")
    assert rendu.status_code == 200
    page = PdfReader(Path(rendu.json()["pdf_path"])).pages[0]
    texte = page.extract_text()
    assert "AVOIR" in texte and facture.invoice_number in texte and "IBAN" not in texte
    assert len(page.images) == (1 if couleur else 0)
    if couleur:
        assert page.images[0].image.convert("RGB").getpixel((0, 0)) == {"red": (255, 0, 0), "navy": (0, 0, 128)}[couleur]
