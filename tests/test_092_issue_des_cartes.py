"""0.92, défauts du 14/12, point 4 : une trace du moteur ne prête pas un refus à tort.

Deux traces relues par le modèle pouvaient dire « refusé » à faux :
- la trace de retrait choisie au texte seul (« Rien n'a été créé. ») disait
  « l'utilisateur a confirmé une carte et le logiciel a refusé l'action »,
  y compris quand la personne avait elle-même dit non à la carte ;
- un reçu de document qui porte son fichier mais signale un manque dans son
  texte (« le graphique n'a pas été créé ») était relu comme un refus.
Données inventées.
"""
import json

from app.models.entities import Message
from app.routers import chat

FICHIER = {"file_id": "f-fictif", "file_name": "Cours Fictive SA.xlsx", "format": "xlsx", "file_size": 900}


def test_la_trace_de_retrait_au_texte_seul_ne_dit_pas_qui_a_refuse():
    # Le « non » de la personne sur une carte de dossier laisse ce texte-là.
    non_de_la_personne = Message(conversation_id="c", role="assistant", content="Rien n’a été créé.")
    trace = chat._trace_si_retire(non_de_la_personne)
    assert trace == chat.TRACES_DE_RETRAIT["refus"]
    assert "confirmé" not in trace and "refusé" not in trace
    assert "rien n'a été créé" in trace and trace.startswith("[Trace du logiciel : ")


def test_un_recu_qui_porte_son_fichier_reste_une_action_executee():
    recu = Message(conversation_id="c", role="assistant", model=chat.MODELE_RECU_CONFIRME,
                   content="Document XLSX créé : Cours Fictive SA.xlsx. Le graphique n’a pas été créé.",
                   extra_data=json.dumps({"skill_files": [FICHIER]}))
    relu = chat._contenu_rejoue(recu)
    assert "l'action a été exécutée" in relu and "refusé" not in relu


def test_un_refus_du_controle_sans_fichier_reste_un_refus():
    refus = Message(conversation_id="c", role="assistant", model=chat.MODELE_RECU_CONFIRME,
                    content="Le classeur n’a pas été créé : une formule vise une cellule vide.")
    relu = chat._contenu_rejoue(refus)
    assert "le logiciel a refusé l'action" in relu and "exécutée" not in relu
