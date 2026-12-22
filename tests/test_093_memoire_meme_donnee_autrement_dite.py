"""0.93, réunion des trois chasses : ce que protège une fiche corrigée, une fois la règle assouplie.

La correction refusait d'abord tout ; elle ne vise plus que ce qui parle de la même chose. Reste à le
reconnaître quand le mot change (« mail » et « email »), et à ne pas confondre le numéro de l'un avec
celui de l'autre. Données inventées."""
import pytest
from app.models.entities import Contact
from app.services import memory_cards as service

from tests.test_093_memoire_apres_une_correction import dire


async def contact(db_session):
    fiche = Contact(first_name="Martine", last_name="Delorme")
    db_session.add(fiche)
    await db_session.commit()
    return fiche.id


@pytest.mark.parametrize("corrigee,contraire", [
    (("Son mail a changé : martine@neuf.test", "Nouveau mail", "Son mail est martine@neuf.test"),
     ("Email de Mme Delorme : martine@vieux.test", "Email", "Email : martine@vieux.test")),
    (("Le numéro de Mme Delorme a changé : 06 99 88 77 66", "Numéro", "Le numéro de Mme Delorme : 06 99 88 77 66"),
     ("Le portable de Mme Delorme est le 07 00 22 33 44", "Portable", "Portable : 07 00 22 33 44")),
])
async def test_la_meme_donnee_sous_un_autre_mot_reste_protegee(db_session, corrigee, contraire):
    lien = {"subject": "Martine Delorme", "contact_id": await contact(db_session)}
    message, titre, contenu = corrigee
    assert (await dire(db_session, message, kind="correction", title=titre, content=contenu, **lien))["protected"]
    message, titre, contenu = contraire
    with pytest.raises(service.RefusMemoire, match="protégée par ta correction"):
        await dire(db_session, message, title=titre, content=contenu, **lien)


async def test_mes_prix_contredisent_mon_tarif(db_session):
    await dire(db_session, "En fait mon tarif est de 52 € HT", kind="correction", subject="tarif", title="Tarif", content="Mon tarif est de 52 € HT")
    with pytest.raises(service.RefusMemoire, match="protégée"):
        await dire(db_session, "Mes prix sont de 48 € HT", subject="prix", title="Prix", content="Mes prix sont de 48 € HT")


async def test_le_numero_de_l_un_ne_protege_pas_celui_de_l_autre(db_session):
    """Deux numéros français partagent toujours leur « 06 », et le mot « numéro »."""
    await dire(db_session, "Le numéro de l'assurance a changé : 06 99 88 77 66", kind="correction", subject="assurance", title="Numéro de l'assurance",
               content="Le numéro de l'assurance est le 06 99 88 77 66")
    fiche = await dire(db_session, "Retiens le numéro du dépôt : 06 11 22 33 44", subject="dépôt", title="Numéro du dépôt",
                       content="Le numéro du dépôt : 06 11 22 33 44")
    assert fiche["receipt"]["operation"] == "creation"
