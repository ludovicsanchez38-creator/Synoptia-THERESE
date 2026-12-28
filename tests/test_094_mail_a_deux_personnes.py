"""0.94, relecture croisée du 28/12. « Mets 10 % de remise, envoie-la-lui et à ma comptable » : deux mails, deux accords.

L'adresse dictée pour la comptable faisait refuser le mail du client dès qu'il attendait un changement ou une pièce neuve :
seul le second se proposait, et la phrase disait « aucun mail préparé ». Personnes et adresses inventées."""

from datetime import date
from types import SimpleNamespace

import pytest

from tests.test_092_relance_annoncee_sans_outil import flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_cartes_voisines import (
    PAUL,
    POSE,
    ZOE,
    client_de,
    demander,
    mail_de,
    piece_de,
    texte_du_pdf,
)
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire  # noqa: F401

COMPTABLE = "compta@exemple.test"
NEUVE = SimpleNamespace(invoice_number="ce_brouillon")


async def tout_accepter(client, fil, cartes):
    """Chaque carte affichée, puis celles que son oui propose. Rend les reçus dans l'ordre des clics."""
    file, recus = list(cartes), []
    while file:
        retour = (await accord(client, fil, file.pop(0))).json()
        recus.append(retour["result"])
        file = retour.get("confirmations", []) + file
    return recus


def partis(boite):  # noqa: F811
    return [(appel.args[0].to[0], texte_du_pdf(appel.args[0].attachments[0][1])) for appel in boite.send_message.await_args_list]


def remise(piece):
    return OUTIL, {"quoi": piece.document_type, "geste": "modifier", "cible": piece.invoice_number, "remise_pourcent": 10}


def neuve(contact, **options):
    return "create_invoice", {"document_type": "facture", "contact_id": contact, "lines": [POSE], **options}


def nouvelle_adresse(qui, adresse):
    return OUTIL, {"quoi": "contact", "geste": "modifier", "cible": qui, "email": adresse}


@pytest.mark.parametrize("ensemble", [True, False], ids=["une réponse", "un appel après l’autre"])
@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_remise_puis_client_et_comptable(client, monkeypatch, boite, genre, ensemble):  # noqa: F811
    piece = await piece_de(await client_de(), genre)
    appels = [remise(piece), mail_de(piece, "Zoé"), mail_de(piece, "à vous", to=COMPTABLE)]
    flux = [outils(*appels)] if ensemble else [outils(appel) for appel in appels]
    fil, cartes, _, _ = await demander(client, monkeypatch, f"Mets 10 % de remise sur {'la' if genre == 'facture' else 'le'} {genre} "
                                       f"de Zoé Vidal, puis envoie-le-lui et à ma comptable {COMPTABLE}", *flux)
    assert [c["tool_name"] for c in cartes] == [OUTIL]
    assert "Les mails seront proposés" in cartes[0]["arguments"]["a_savoir"]
    recus = await tout_accepter(client, fil, cartes)
    assert "Aucun mail" not in recus[0] and [vers for vers, _ in partis(boite)] == [ZOE, COMPTABLE], recus
    assert all("198,00" in texte and "220,00" not in texte for _, texte in partis(boite))


async def test_versement_puis_client_et_comptable(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    fil, cartes, _, _ = await demander(
        client, monkeypatch, f"Zoé Vidal m'a versé 120 € aujourd'hui, note-le, puis envoie sa facture à elle et à ma comptable {COMPTABLE}",
        outils((OUTIL, {"quoi": "paiement", "geste": "modifier", "cible": piece.invoice_number, "montant": 120, "date": date.today().isoformat()}),
               mail_de(piece, "Zoé"), mail_de(piece, "à vous", to=COMPTABLE)))
    recus = await tout_accepter(client, fil, cartes)
    assert [vers for vers, _ in partis(boite)] == [ZOE, COMPTABLE], recus
    un, deux = (texte for _, texte in partis(boite))
    assert un == deux and "100,00" in un, "la même facture, avec le reste à régler"


@pytest.mark.parametrize("forme", ["deux mails écrits", "un seul écrit", "le client par son adresse"])
async def test_facture_neuve_pour_le_client_et_la_comptable(client, monkeypatch, boite, forme):  # noqa: F811
    """L'outil dit de demander le mail au client avec le brouillon : celui de la comptable ne le remplace pas."""
    zoe = await client_de()
    mails = [mail_de(NEUVE, "à vous", to=COMPTABLE)]
    if forme != "un seul écrit":
        mails.insert(0, mail_de(NEUVE, "Zoé, à jeudi", to="client" if forme == "deux mails écrits" else ZOE))
    fil, cartes, _, _ = await demander(
        client, monkeypatch, f"Fais la facture de Zoé Vidal, la pose, et envoie-la à elle, {ZOE}, et à ma comptable, {COMPTABLE}",
        outils(neuve(zoe, preparer_envoi=forme != "deux mails écrits"), *mails))
    assert [c["tool_name"] for c in cartes] == ["create_invoice"], "un seul brouillon à accepter d'abord"
    assert "Les mails avec le PDF" in cartes[0]["arguments"]["a_savoir"] and "_mail_apres_brouillon" not in str(cartes[0])
    recus = await tout_accepter(client, fil, cartes)
    assert [vers for vers, _ in partis(boite)] == [ZOE, COMPTABLE], recus
    assert len({texte for _, texte in partis(boite)}) == 1, "la même facture aux deux"
    if forme != "un seul écrit":
        assert "à jeudi" in boite.send_message.await_args_list[0].args[0].body, "le texte écrit pour elle, pas l'automatique"


async def test_facture_neuve_avec_la_comptable_en_copie(client, monkeypatch, boite):  # noqa: F811
    """La copie dictée suit la pièce neuve comme une pièce déjà là. Une copie que personne n'a dite revient au modèle."""
    zoe = await client_de()
    fil, cartes, _, appels = await demander(
        client, monkeypatch, f"Fais la facture de Zoé Vidal, la pose, et envoie-la-lui avec ma comptable, {COMPTABLE}, en copie",
        outils(neuve(zoe), mail_de(NEUVE, "Zoé", cc="inconnue@exemple.test")), outils(mail_de(NEUVE, "Zoé", cc=COMPTABLE)))
    assert "les adresses en copie" in str(appels[1])
    (mail,) = (await accord(client, fil, cartes[0])).json()["confirmations"]
    assert (mail["arguments"]["to"], mail["arguments"]["cc"]) == (ZOE, COMPTABLE)
    recu = (await client.post("/api/chat/confirm-tool", json={"confirmation_id": mail["confirmation_id"], "approved": True, "conversation_id": fil,
                                                             "accord_adresses_visibles": True})).json()
    assert f"copie à {COMPTABLE}" in recu["result"]
    parti = boite.send_message.await_args.args[0]
    assert (parti.to, parti.cc) == ([ZOE], [COMPTABLE]) and boite.send_message.await_count == 1


@pytest.mark.parametrize("suite", ["envoi seul", "remise et envoi", "facture neuve"])
async def test_l_adresse_neuve_d_un_autre_client_ne_retient_pas_le_mail(client, monkeypatch, boite, suite):  # noqa: F811
    zoe, _ = await client_de(), await client_de("Paul", "Martin", PAUL)
    phrase = "Paul Martin a une nouvelle adresse, paul@neuve.test, note-la. "
    appels = [nouvelle_adresse("Paul Martin", "paul@neuve.test")]
    if suite == "facture neuve":
        phrase, appels = phrase + "Et fais la facture de Zoé Vidal, la pose, puis envoie-la-lui.", [*appels, neuve(zoe, preparer_envoi=True)]
    else:
        piece = await piece_de(zoe)
        phrase += "Et envoie sa facture à Zoé Vidal" + (", avec 10 % de remise." if suite == "remise et envoi" else ".")
        appels += [remise(piece)] * (suite == "remise et envoi") + [mail_de(piece, "Zoé")]
    fil, cartes, _, _ = await demander(client, monkeypatch, phrase, outils(*appels))
    recus = await tout_accepter(client, fil, cartes)
    assert [vers for vers, _ in partis(boite)] == [ZOE], recus


async def test_un_mail_refuse_sur_deux_se_nomme(client, monkeypatch, boite):  # noqa: F811
    """La comptable n'a pas été citée par la personne : son mail s'arrête et se dit, celui du client garde sa carte."""
    piece = await piece_de(await client_de())
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Mets 10 % de remise sur la facture de Zoé Vidal et envoie-la-lui", outils(
        remise(piece), mail_de(piece, "Zoé"), mail_de(piece, "à vous", to="inconnue@exemple.test")))
    retour = (await accord(client, fil, carte)).json()
    assert [c["arguments"]["to"] for c in retour["confirmations"]] == [ZOE]
    assert "Le mail à inconnue@exemple.test n’est pas préparé." in retour["result"] and "Aucun mail préparé" not in retour["result"]
    boite.send_message.assert_not_called()


async def test_l_adresse_dictee_reste_la_seule_permise(client, monkeypatch, boite):  # noqa: F811
    """« Envoie-la à ma comptable » : le modèle ne peut pas l'envoyer au client à la place."""
    piece = await piece_de(await client_de())
    _, cartes, _, _ = await demander(client, monkeypatch, f"Envoie la facture de Zoé Vidal à ma comptable, {COMPTABLE}", outils(
        mail_de(piece, "Zoé")), flux_texte("À qui l'envoyer ?"))
    assert not cartes and (await lire(piece.id)).status == "draft"
