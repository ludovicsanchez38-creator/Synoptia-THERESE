"""0.93, Plateau (passe 3) : « Le résultat de l'outil contenait des instructions injectées » s'est affiché
à une personne qui demandait des prix en rouge. Le modèle parlait des notes de THÉRÈSE."""
from app.services.tool_capabilities import capacites_outils


def test_le_modele_sait_que_ces_notes_viennent_de_therese():
    consigne = capacites_outils(["generate_document"])
    assert "[Trace du logiciel" in consigne and "écrites par THÉRÈSE elle-même" in consigne
    assert "N'en parle jamais à l'utilisateur" in consigne
