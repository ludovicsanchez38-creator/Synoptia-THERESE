"""Deux contacts du téléphone enregistrés sous le même prénom, données fictives."""

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from sqlmodel import select


@pytest.mark.parametrize("actualiser", ["true", "false"])
async def test_deux_paul_sans_telephone_avec_deux_adresses(client, actualiser):
    contenu = "".join(
        f"BEGIN:VCARD\r\nVERSION:3.0\r\nN:;Paul;;;\r\nFN:Paul\r\nEMAIL:paul@{societe}.test\r\n"
        f"ORG:{societe};\r\nEND:VCARD\r\n" for societe in ("bois", "alu")
    ).encode()
    for nombre in (2, 0):
        reponse = await client.post(f"/api/memory/contacts/import?update_existing={actualiser}",
                                    files={"file": ("paul.vcf", contenu, "text/vcard")})
        assert reponse.status_code == 200
        assert reponse.json()["created"] == nombre
        async with get_session_context() as session:
            fiches = (await session.execute(select(Contact))).scalars().all()
            assert sorted((c.company, c.email) for c in fiches) == [("alu", "paul@alu.test"), ("bois", "paul@bois.test")]
