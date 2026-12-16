"""0.92, vague de personas du 16/12 (défaut D-06) : « Je n'ai pas réussi à
formuler de réponse… Reformule » affiché au-dessus de deux cartes justes.

Constat (Camille, DeepSeek) : le modèle n'écrit rien, deux cartes (contact,
projet) attendent, et une troisième étape a été refusée. Le repli ne
désignait les cartes que si TOUS les résultats étaient des mises en attente.
"""
from app.routers.chat import _ATTENTE_CONFIRMATION, _fallback_from_tool_outcomes


def _attente(nom: str) -> tuple[str, str, bool]:
    return (nom, f"Action {nom} : {_ATTENTE_CONFIRMATION}", False)


def test_deux_cartes_et_un_refus_designent_les_cartes():
    phrase = _fallback_from_tool_outcomes([
        _attente("create_contact"),
        _attente("create_project"),
        ("create_task", "Impossible de rattacher cette tâche.", True),
    ])
    assert phrase is not None
    assert phrase.startswith("Des actions attendent ta confirmation. Consulte les cartes pour décider.")
    assert "Une autre étape n'a pas abouti" in phrase
    assert "Reformule" not in phrase and "pas réussi" not in phrase


def test_que_des_cartes_garde_la_phrase_d_avant():
    assert _fallback_from_tool_outcomes([_attente("create_contact"), _attente("create_project")]) == (
        "Des actions attendent ta confirmation. Consulte les cartes pour décider."
    )


def test_sans_carte_un_echec_dit_toujours_reformule():
    phrase = _fallback_from_tool_outcomes([("create_task", "Erreur.", True)])
    assert phrase is not None and "Reformule" in phrase
