"""0.93, Plateau (passe 3) : « Qui attend une réponse de ma part ? » citait des personnes à qui
la personne avait répondu le matin même, et « Réponds à Yvan » partait hors de son fil, sous un
objet inventé. Boîte et adresses inventées."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO

MOI, YVAN, CLAIRE, FATIMA = "moi@exemple.test", "contact@camping.test", "claire@hotel.test", "fatima@gite.test"


def _dto(identifiant, objet, de, a, heures, nom=None, parent=None):
    return EmailMessageDTO(id=identifiant, subject=objet, from_email=de, from_name=nom, to_emails=[a], snippet="…",
                           message_id=f"<{identifiant}@exemple.test>", in_reply_to=parent, date=datetime.now(UTC) - timedelta(hours=heures))


RECUS = [_dto("yvan", "Problème sur un vélo loué", YVAN, MOI, 44, "Yvan Pradal"), _dto("claire", "Devis pour avril", CLAIRE, MOI, 20, "Claire Bonnet"),
         _dto("fatima", "Re: Location de juin", FATIMA, MOI, 2, "Fatima Haddad"), _dto("yvan-0", "Tarifs de groupe", YVAN, MOI, 300, "Yvan Pradal")]
ENVOYES = [_dto("e1", "Échange du vélo demain", MOI, YVAN, 1), _dto("e2", "Re: Location de juin", MOI, FATIMA, 1, parent="<fatima@exemple.test>"),
           _dto("e3", "Nos tarifs d'hiver", MOI, CLAIRE, 60)]


@pytest.fixture
def boite(monkeypatch):
    fournisseur = MagicMock()
    fournisseur.list_messages = AsyncMock(return_value=(RECUS[:3], None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=(RECUS, ENVOYES, False))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


@pytest.mark.parametrize("lire", [lambda: wt._read_emails({}, None), lambda: wt._search_emails({"query": "vélo"}, None)])
async def test_ce_qui_a_recu_reponse_se_dit(boite, lire):
    lignes = {nom: next(x for x in (await lire()).split("\n") if nom in x and "de " in x) for nom in ("Yvan", "Claire", "Fatima")}
    assert "déjà répondu par l'utilisateur" in lignes["Yvan"] and "Échange du vélo demain" in lignes["Yvan"]
    assert "déjà répondu par l'utilisateur" in lignes["Fatima"]
    assert "déjà répondu" not in lignes["Claire"], "un mail plus ancien que sa demande n'y répond pas"


async def test_sans_les_envoyes_la_lecture_tient(boite):
    boite.lire_en_tetes_suivi.side_effect = OSError("coupure")
    lu = await wt._read_emails({}, None)
    assert "Problème sur un vélo loué" in lu and "déjà répondu" not in lu


@pytest.mark.parametrize("demande,destinataire,objet,attendu", [
    ("Réponds à Yvan que je lui échange le vélo demain", YVAN, "Échange du vélo demain", "Re: Problème sur un vélo loué"),
    ("Réponds-lui que c'est d'accord", FATIMA, "Dépôt confirmé", "Re: Location de juin"),
    ("Réponds à Yvan pour les tarifs", YVAN, "Tarifs de groupe, saison 2027", "Re: Tarifs de groupe"),
    # Ni une réponse, ni la même personne, ou un objet dicté : l'objet reste.
    ("Écris à Yvan que je passe demain", YVAN, "Passage demain", "Passage demain"),
    ("Réponds à Yvan et préviens Fatima", FATIMA, "Information", "Information"),
    ("Réponds à Yvan avec l'objet Échange", YVAN, "Échange", "Échange"),
    ("Réponds à Yvan", YVAN, "Re: Tarifs", "Re: Tarifs"),
    ("Réponds à Paul", "paul@ailleurs.test", "Bonjour", "Bonjour")])
async def test_une_reponse_reprend_l_objet_recu(boite, demande, destinataire, objet, attendu):
    arguments = {"to": destinataire, "subject": objet, "body": "Bonjour"}
    assert (await wt.reprendre_l_objet(arguments, demande, None))["subject"] == attendu
    assert arguments["subject"] == objet, "la proposition du modèle n'est pas modifiée sur place"


async def test_une_boite_muette_laisse_la_carte_telle_quelle(boite):
    boite.lire_en_tetes_suivi.side_effect = TimeoutError()
    arguments = {"to": YVAN, "subject": "Échange", "body": "Bonjour"}
    assert await wt.reprendre_l_objet(arguments, "Réponds à Yvan", None) == arguments
