"""0.93 (Plateau, passe 11) : « la quatrième ne sert à rien, retire-la » retirait la troisième. Quatre diapositives annoncées, quatre rendues, la mauvaise en moins."""
import pytest
from app.services.retouche.rang import mauvaise_diapositive, rang_dit

AVANT = [["Mireille Astruc", "Consultante"], ["Trois visites", "Visite 1 : repérage"], ["Le bruit", "fatigue et gêne"], ["Deux mois", "Mois 1 : visites"], ["Mon prix", "1 900 € HT"]]


def _sans(*rangs):
    return "\n---\n".join(f"## {t}\n- {x}" for i, (t, x) in enumerate(AVANT) if i not in rangs)


@pytest.mark.parametrize("dit", ["J'ai répété et la quatrième ne sert à rien, retire-la", "la 4 el ser a rien", "la 4 on la vire", "sans la 4", "vire la diapo 4", "la katrième est de trop",
                                 "enlève l'avant-dernière", "la 4e est inutile"])
def test_la_mauvaise_diapositive_revient_au_modele(dit):
    refus = mauvaise_diapositive(AVANT, _sans(2), dit)
    assert refus and "« Deux mois »" in refus and "« Le bruit »" in refus
    assert mauvaise_diapositive(AVANT, _sans(3), dit) is None


@pytest.mark.parametrize(("dit", "contenu"), [
    ("enlève la 3 et la 4", _sans(2, 3)), ("enlève celle du bruit", _sans(2)), ("change le prix de la 5 : 2 000 €", _sans()), ("la 9 est de trop", _sans(2)),
    ("passe la formule à 4 €", _sans(2)), ("ajoute une diapo", _sans() + "\n---\n## Nos clients\n- La mairie"),
])
def test_le_doute_laisse_passer(dit, contenu):
    assert mauvaise_diapositive(AVANT, contenu, dit) is None


def test_les_rangs():
    assert [rang_dit(x, 5) for x in ("la dernière", "la première", "la deuxième", "page 2", "la 2 et la 3", "rien")] == [4, 0, 1, 1, None, None]
