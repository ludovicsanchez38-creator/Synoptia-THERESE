"""0.93 : sous Windows, un seul mail sans date faisait échouer la lecture de toute la boîte.

Une boîte IMAP rend le 1er janvier 1900 pour un message sans date. Windows refuse l'heure
locale d'une date d'avant 1970 (« [Errno 22] Invalid argument »), Linux et macOS répondent :
nos essais restaient verts. `CommeWindows` refuse sur les trois systèmes."""

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools
from app.services.civil_time import a_l_heure_du_poste, heure_locale
from app.services.email.base_provider import EmailMessageDTO

MOTEUR = Path(__file__).resolve().parents[1] / "src/backend/app"


class CommeWindows(datetime):
    """Une date dont l'heure locale se demande à Windows."""

    def astimezone(self, tz=None):
        if (tz is None or self.tzinfo is None) and self.year < 1970:
            raise OSError(22, "Invalid argument")
        return super().astimezone(tz)

    def timestamp(self):
        if self.tzinfo is None and self.year < 1970:
            raise OSError(22, "Invalid argument")
        return super().timestamp()


SANS_DATE = CommeWindows(1900, 1, 1)


def _mail(identifiant, objet, quand, *, de="claire@clients.test", a="moi@exemple.test"):
    return EmailMessageDTO(id=identifiant, subject=objet, from_email=de, to_emails=[a],
                           message_id=f"<{identifiant}@exemple.test>", date=quand)


@pytest.fixture
def boite(monkeypatch):
    hier = datetime.now(UTC) - timedelta(days=1)
    fournisseur = MagicMock()
    fournisseur.list_messages = AsyncMock(return_value=(
        [_mail("a", "Devis escalier", hier), _mail("b", "Sans date", SANS_DATE)], None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [
        _mail("vieux", "Escalier, envoi sans date", SANS_DATE, de="moi@exemple.test", a="claire@clients.test"),
        _mail("neuf", "Escalier, envoi d'hier", hier, de="moi@exemple.test", a="claire@clients.test")], False))
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


def test_le_double_refuse_bien_comme_windows():
    with pytest.raises(OSError):
        SANS_DATE.timestamp()
    with pytest.raises(OSError):
        SANS_DATE.replace(tzinfo=UTC).astimezone()


async def test_la_boite_se_lit_malgre_un_mail_sans_date(boite):
    lu = await workspace_tools._read_emails({}, None)
    assert "Devis escalier" in lu and "Sans date" in lu and "date inconnue" in lu
    assert "Errno" not in lu and "1900" not in lu


async def test_une_recherche_aussi_et_l_envoi_date_passe_devant(boite):
    boite.list_messages.return_value = ([], None)
    lu = await workspace_tools._search_emails({"query": "escalier"}, None)
    assert lu.index("envoi d'hier") < lu.index("envoi sans date")


async def test_une_reponse_suit_le_message_date(boite):
    recus = [_mail("r0", "Escalier", SANS_DATE), _mail("r1", "Escalier", datetime.now(UTC) - timedelta(days=3))]
    boite.lire_en_tetes_suivi.return_value = (recus, [], False)
    origine = await workspace_tools._message_auquel_repondre(boite, "claire@clients.test", "Re: Escalier")
    assert origine is not None and origine[0] == "<r1@exemple.test>"


def test_une_date_inconnue_n_a_pas_d_heure_et_une_vieille_date_reste_lisible():
    assert heure_locale(SANS_DATE) is None and heure_locale(None) is None
    # « Né le 4 mai 1958 », écrit par le modèle dans une période d'agenda.
    naissance = a_l_heure_du_poste(CommeWindows(1958, 5, 4))
    assert naissance.tzinfo is not None and naissance.date().isoformat() == "1958-05-04"


#: Seules conversions vers l'heure du poste, ou vers un nombre, qui ne passent pas par `civil_time`.
#: Aucune ne reçoit une date écrite par quelqu'un d'autre.
PERMISES = {
    ("services/civil_time.py", "instant.astimezone()"),
    ("services/email/gmail_provider.py", "depuis.timestamp()"),
    ("services/memory_cards.py", "date_utc(f.updated_at).timestamp()"),
    ("services/memory_tools.py", "f.indexed_at.timestamp()"),
    ("services/point_du_jour.py", "datetime.combine(jour, time.min).astimezone()"),
    ("services/point_du_jour.py", "datetime.combine(jour + timedelta(days=1), time.min).astimezone()"),
    ("services/workspace_tools.py", "(quand if quand.tzinfo else quand.replace(tzinfo=UTC)).timestamp()"),
}


def test_aucune_date_venue_d_ailleurs_ne_se_convertit_sans_filet():
    trouvees = set()
    for fichier in MOTEUR.rglob("*.py"):
        source = fichier.read_text(encoding="utf-8")
        for noeud in ast.walk(ast.parse(source)):
            if (isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute) and not noeud.args and not noeud.keywords
                    and noeud.func.attr in ("astimezone", "timestamp")):
                ecrit = ast.get_source_segment(source, noeud)
                if ecrit != "datetime.now().astimezone()":
                    trouvees.add((fichier.relative_to(MOTEUR).as_posix(), ecrit))
    assert trouvees - PERMISES == set(), (
        "Sous Windows, ces lignes échouent sur une date d'avant 1970 : passer par "
        "civil_time.a_l_heure_du_poste, ou par workspace_tools._instant pour trier des mails.")
    assert PERMISES - trouvees == set(), "À retirer de la liste : ces lignes n'existent plus."
