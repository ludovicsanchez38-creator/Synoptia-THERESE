"""Une adresse venue de la boîte ne suffit pas à reconnaître un invité du carnet."""

from tests.test_094_a_verifier_sur_la_carte import AILLEURS, JOUR, cadre


async def test_invite_inattendu_connu_seulement_par_un_mail(client):
    avis = await cadre("Note le rendez-vous avec Zoé", ("create_calendar_event", {
        "summary": "Zoé", "start": JOUR, "attendees": AILLEURS,
    }))
    phrase = " ".join(avis)
    assert AILLEURS in phrase and "Facture impayée" in phrase
    assert "ton carnet ne l’a pas" in phrase
