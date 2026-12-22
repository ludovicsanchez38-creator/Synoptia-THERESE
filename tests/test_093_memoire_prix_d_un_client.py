"""0.93 (Plateau, passe 6) : « Note que Franck Nicolas a dit oui, à 21 € le kilo » était refusé, « protégée par ta correction ».

La fiche corrigée disait le prix habituel de la dirigeante : même mot, « kilo », même donnée, un prix. L'accord d'un client ne la contredit pas.
Données inventées."""
import pytest
from app.models.entities import Contact
from app.services import memory_cards as service

from tests.test_093_memoire_apres_une_correction import dire


async def _franck(db_session):
    fiche = Contact(first_name="Franck", last_name="Nicolas", company="Camping du Lac")
    db_session.add(fiche)
    await db_session.commit()
    return fiche.id


@pytest.mark.parametrize("lie", [True, False])
async def test_le_prix_accorde_a_un_client_s_enregistre(db_session, lie):
    lien = {"contact_id": await _franck(db_session)}
    await dire(db_session, "En fait mon prix est de 24,90 € HT le kilo", kind="correction", subject="prix", title="Prix du kilo", content="Mon prix est de 24,90 € HT le kilo")
    fiche = await dire(db_session, "Note que Franck Nicolas a dit oui à 21 € le kilo", subject="franck nicolas", title="Prix accordé",
                       content="Franck Nicolas a dit oui à 21 € le kilo", **(lien if lie else {}))
    assert fiche["receipt"]["operation"] == "creation"


async def test_le_prix_corrige_du_meme_client_reste_protege(db_session):
    """« Franck Nicolas » nommé sans lien d'un côté, lié à sa fiche de l'autre : c'est la même personne."""
    lien = {"contact_id": await _franck(db_session)}
    await dire(db_session, "En fait Franck Nicolas paie 21 € le kilo", kind="correction", subject="franck nicolas", title="Prix de Franck", content="Franck Nicolas paie 21 € le kilo")
    with pytest.raises(service.RefusMemoire, match="protégée"):
        await dire(db_session, "Le kilo est à 23 € pour Franck Nicolas", subject="prix", title="Prix", content="Le kilo est à 23 € pour Franck Nicolas", **lien)
