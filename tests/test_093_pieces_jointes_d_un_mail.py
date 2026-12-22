"""0.93, Plateau (passe 4) : la pièce jointe d'un mail a un chemin, et une fiche mémoire se dit simplement."""
from datetime import UTC, datetime
from types import SimpleNamespace

from app.services import workspace_tools
from app.services.memory_card_tools import CONDITIONS_RELECTURE_FICHE
from app.services.tool_capabilities import capacites_outils


def test_le_modele_sait_ou_est_la_piece_jointe():
    dit = capacites_outils(["read_emails"])
    assert "« Enregistrer »" in dit and "trombone" in dit and "mot pour mot" in dit
    assert "trombone" not in capacites_outils(["send_email"])


async def test_le_nom_de_la_piece_accompagne_le_mail(db_session, monkeypatch):
    mail = SimpleNamespace(id="1", subject="Votre facture", from_name="Pépinière Inventée", from_email="f@pepiniere.test", date=datetime(2026, 12, 21, 9, tzinfo=UTC),
                           is_read=True, is_starred=False, snippet="Ci-joint", attachments=[SimpleNamespace(filename="facture-12.pdf")])

    async def lister(**_):
        return [mail], None

    async def boite(_session):
        return SimpleNamespace(list_messages=lister), None

    async def reponses(*_):
        return {}

    monkeypatch.setattr(workspace_tools, "_get_email_provider", boite)
    monkeypatch.setattr(workspace_tools, "_reponses_deja_faites", reponses)
    assert "Pièces jointes : facture-12.pdf" in await workspace_tools._read_emails({}, db_session)


def test_la_fiche_memoire_se_dit_sans_jargon():
    assert "Utiliser les fiches mémoire" in CONDITIONS_RELECTURE_FICHE
    assert all(mot not in CONDITIONS_RELECTURE_FICHE for mot in ("périmètre", "accords", "Analyser le dossier"))
