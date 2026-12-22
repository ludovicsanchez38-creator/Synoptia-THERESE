"""0.93 : « est-ce que j'ai des mails importants d'aujourd'hui auxquels je n'ai pas répondu ? » répondait
« je n'ai trouvé aucun e-mail », sur une boîte qui en avait deux.

Sur IMAP, les filtres que le modèle écrit, dont « is:unread » que l'outil lui donne en exemple, se
cherchaient comme des mots du message."""
from datetime import date

import pytest
from app.services.email import imap_smtp_provider as imap
from app.services.email.imap_smtp_provider import ImapSmtpProvider

MARDI = date(2026, 12, 22)


@pytest.fixture(autouse=True)
def aujourd_hui(monkeypatch):
    monkeypatch.setattr(imap, "date_civile_paris", lambda: MARDI)


@pytest.mark.parametrize("query,attendu", [
    ("is:unread", "(UNSEEN)"),
    ("is:important after:2026/12/22", "(SINCE 22-Dec-2026)"),
    ("newer_than:2d is:unread", "(SINCE 20-Dec-2026 UNSEEN)"),
    ("after:2026-12-21 before:2026-12-22", "(SINCE 21-Dec-2026 BEFORE 22-Dec-2026)"),
    ("aujourd'hui", "(SINCE 22-Dec-2026)"), ("mails importants d'aujourd’hui", "(SINCE 22-Dec-2026)"),
    ("hier", "(SINCE 21-Dec-2026 BEFORE 22-Dec-2026)"), ("mails non lus", "(UNSEEN)"),
    ("in:inbox", "ALL"), ("sujet formation", '(SUBJECT "formation")'),
    ("from:karim subject:planning", '((FROM "karim") (SUBJECT "planning"))'),
    ("facture after:01/12/2026", '((OR BODY "facture" SUBJECT "facture") SINCE 1-Dec-2026)'),
    # Un mot de tri qui accompagne un vrai mot reste un mot cherché.
    ("important chantier", '((OR BODY "important chantier" SUBJECT "important chantier"))'),
    ("subject:moulin à vent", '(SUBJECT "moulin à vent")'), ("message", '((OR BODY "message" SUBJECT "message"))'),
])
def test_un_filtre_ne_se_cherche_pas_comme_un_mot(query, attendu):
    assert str(ImapSmtpProvider._criteres(False, query, False)) == attendu


def test_une_date_illisible_se_retire_sans_vider_la_reponse():
    assert str(ImapSmtpProvider._criteres(True, "after:bientôt facture", False)) == '((OR BODY "facture" SUBJECT "facture") UNSEEN)'


def test_la_recherche_elargie_garde_la_periode():
    assert "SINCE 22-Dec-2026" in str(ImapSmtpProvider._criteres_elargis(False, "karim planning after:2026/12/22", False))
    assert ImapSmtpProvider._criteres_elargis(False, "is:unread", False) is None
