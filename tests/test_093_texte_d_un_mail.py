"""0.93 : « transfère le mail du fournisseur » finissait par « ouvre-le et colle son contenu ici ».

Aucun outil ne rendait le texte d'un mail : la liste ne porte que les objets. Une recherche qui
désigne un à trois messages rend maintenant leur texte entier. Boîte et adresses inventées."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO

MOI = "moi@exemple.test"


def _dto(identifiant, objet, de, a=MOI, corps=None, html=None, heures=5):
    return EmailMessageDTO(id=identifiant, subject=objet, from_email=de, to_emails=[a], body_plain=corps, body_html=html,
                           message_id=f"<{identifiant}@exemple.test>", date=datetime.now(UTC) - timedelta(hours=heures))


CORPS = "Monsieur,\n\nLa facture 4471, d'un montant de 1 284,60 €, reste impayée.\nMerci de régler sous huit jours."


def _boite(monkeypatch, entetes, complets, envoyes=()):
    fournisseur = MagicMock()
    fournisseur.list_messages = AsyncMock(return_value=(entetes, None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], list(envoyes), False))
    fournisseur.get_message = AsyncMock(side_effect=lambda i: next(m for m in complets if m.id == i))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


@pytest.mark.parametrize("lire", [lambda: wt._read_emails({"max_results": 1}, None), lambda: wt._search_emails({"query": "facture"}, None)])
@pytest.mark.parametrize("corps,html", [(CORPS, None), (None, "<p>" + CORPS.replace("\n", "<br>") + "</p>")])
async def test_le_message_designe_se_lit_en_entier(monkeypatch, lire, corps, html):
    _boite(monkeypatch, [_dto("m1", "Relance", "compta@exemple.test")], [_dto("m1", "Relance", "compta@exemple.test", corps=corps, html=html)])
    lu = await lire()
    assert "1 284,60 €, reste impayée." in lu and "Merci de régler sous huit jours." in lu


async def test_une_longue_liste_dit_comment_lire_un_message(monkeypatch):
    entetes = [_dto(f"m{n}", f"Objet {n}", f"a{n}@exemple.test") for n in range(6)]
    fournisseur = _boite(monkeypatch, entetes, [])
    lu = await wt._read_emails({}, None)
    assert "texte entier d'un message" in lu
    fournisseur.get_message.assert_not_awaited()


async def test_un_message_tres_long_le_dit(monkeypatch):
    _boite(monkeypatch, [_dto("m1", "Contrat", "a@exemple.test")], [_dto("m1", "Contrat", "a@exemple.test", corps="mot " * 9000)])
    lu = await wt._read_emails({}, None)
    assert "la suite n'a pas été lue" in lu and len(lu) < 9000


async def test_un_message_envoye_se_relit_aussi(monkeypatch):
    envoi = _dto("Sent::1", "Devis éclairage", MOI, a="paul@exemple.test", heures=200)
    _boite(monkeypatch, [], [_dto("Sent::1", "Devis éclairage", MOI, a="paul@exemple.test", corps="Mon prix : 2 180 € HT.")], [envoi])
    lu = await wt._search_emails({"query": "éclairage"}, None)
    assert "Mon prix : 2 180 € HT." in lu and "contenu non lu" not in lu


async def test_un_texte_illisible_laisse_la_liste(monkeypatch):
    fournisseur = _boite(monkeypatch, [_dto("m1", "Relance", "compta@exemple.test")], [])
    fournisseur.get_message.side_effect = OSError("coupure")
    assert "Relance" in await wt._read_emails({}, None)


async def test_un_resume_des_echanges_lit_aussi_les_envois(monkeypatch):
    recu = _dto("m1", "Planning", "karim@exemple.test", corps="Les gaines avant le 8 janvier, tu confirmes ?")
    envoi = _dto("Sent::1", "Re: Planning", MOI, a="karim@exemple.test", heures=1)
    _boite(monkeypatch, [recu], [_dto("Sent::1", "Re: Planning", MOI, a="karim@exemple.test", corps="Je confirme le 8 janvier.")], [envoi])
    demandes = []

    async def generer(prompt, system_prompt):
        demandes.append(prompt)
        return "Résumé."
    monkeypatch.setattr("app.services.llm.get_llm_service", lambda: MagicMock(generate_content=generer))
    assert await wt._summarize_emails({"query": "karim"}, None) == "Résumé."
    assert "Je confirme le 8 janvier." in demandes[0] and "envoyé par l'utilisateur à karim@exemple.test" in demandes[0]


async def test_une_reponse_a_un_autre_message_ne_vaut_pas_pour_celui_ci(monkeypatch):
    """La cliente accepte un devis et attend une date ; on ne lui a répondu que sur sa panne."""
    martine = "martine@exemple.test"
    accord, panne = _dto("accord", "Re: Devis salle de bain", martine, heures=190), _dto("panne", "Panne du tableau", martine, heures=3)
    sur_la_panne = _dto("Sent::1", "Re: Panne du tableau", MOI, a=martine, heures=1)
    sur_la_panne.in_reply_to = "<panne@exemple.test>"
    fournisseur = _boite(monkeypatch, [panne, accord], [], [sur_la_panne])
    faites = await wt._reponses_deja_faites(fournisseur, [panne, accord])
    assert set(faites) == {"panne"}


async def test_sur_imap_les_textes_se_lisent_en_une_connexion_sans_recherche(monkeypatch):
    """Trois messages, c'étaient trois connexions et trois recherches de plus."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from app.services.email.imap_smtp_provider import ImapSmtpProvider, _CourrielAvecDateInterne

    demandes = []

    def lire(uids, parties):
        demandes.append((list(uids), parties))
        for uid in uids:
            yield [(f"{uid} (UID {uid} FLAGS () BODY[]".encode(), f"Subject: Objet {uid}\r\n\r\nTexte {uid}".encode()), b")"]

    @contextmanager
    def connexion(self, initial_folder, timeout):
        demandes.append(initial_folder)
        yield SimpleNamespace(_fetch_by_one=lire, email_message_class=_CourrielAvecDateInterne)

    monkeypatch.setattr(ImapSmtpProvider, "_connect_mailbox", connexion)
    fournisseur = ImapSmtpProvider(email_address=MOI, password="fictif", imap_host="i.test", smtp_host="s.test")
    ids = [fournisseur._identifiant("INBOX", uid) for uid in ("7", "9")]
    entetes = [_dto(i, f"Objet {n}", "a@exemple.test") for n, i in enumerate(ids)]
    textes = await wt._textes_des_mails(fournisseur, entetes)
    assert textes == {ids[0]: "Texte 7", ids[1]: "Texte 9"}
    assert demandes == ["INBOX", (["7", "9"], "(BODY.PEEK[] UID FLAGS RFC822.SIZE)")]


async def test_un_resume_ne_nie_pas_une_promesse_plus_ancienne(monkeypatch):
    """« Tu n'as pas confirmé le délai » : la confirmation était dans le quatrième envoi, non lu."""
    envois = [_dto(f"Sent::{n}", "Re: Planning", MOI, a="karim@exemple.test", heures=n, corps=f"Envoi {n}") for n in range(1, 16)]
    _boite(monkeypatch, [_dto("m1", "Planning", "karim@exemple.test", corps="Tu confirmes ?")], [], envois)
    demandes = []

    async def generer(prompt, system_prompt):
        demandes.append(prompt)
        return "Résumé."
    monkeypatch.setattr("app.services.llm.get_llm_service", lambda: MagicMock(generate_content=generer))
    await wt._summarize_emails({"query": "karim"}, None)
    assert "Envoi 12" in demandes[0] and "Envoi 13" not in demandes[0]
    assert "ne conclus pas qu'il n'a rien dit ou promis" in demandes[0]
