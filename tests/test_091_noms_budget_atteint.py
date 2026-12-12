"""Cesser de compter les noms quand plus aucun jeton ne reste."""

from datetime import UTC, datetime, timedelta

import pytest
from app.models.entities import Contact
from app.services import voice_contacts


@pytest.mark.parametrize("effectif", [100, 1000])
async def test_budget_des_noms(db_session, tmp_path, monkeypatch, effectif):
    instant = datetime.now(UTC)
    db_session.add_all(
        [
            Contact(first_name=f"Lina Test {i:02}", updated_at=instant + timedelta(seconds=i + 1))
            for i in range(16)
        ]
        + [
            Contact(first_name=f"Essai {i}", updated_at=instant - timedelta(seconds=i + 1))
            for i in range(effectif)
        ]
    )
    await db_session.commit()
    tailles = []

    def compter(texte):
        tailles.append(len(texte))
        return len(texte)

    monkeypatch.setattr(voice_contacts, "_compter_jetons", lambda _: compter)
    noms = await voice_contacts.noms_recents(db_session, tmp_path)
    assert len(noms) == 16 and tailles[15] == voice_contacts.JETONS_MAX_NOMS
    assert len(tailles) == 16, (effectif + 16, len(tailles), len(noms))
