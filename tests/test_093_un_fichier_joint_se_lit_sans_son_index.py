"""0.93 (Plateau, passe 9) : deux fichiers joints à l'ouverture, et THÉRÈSE répond « je n'arrive pas à lire bon-livraison.docx ».

Elle l'avait lu. Le calcul des empreintes, fait dans deux fils à la fois, tombait, et emportait le texte."""
import threading
import time

import numpy as np
from app.routers import chat
from app.services import indexation
from app.services.embeddings import EmbeddingsService
from docx import Document


async def test_un_index_en_echec_ne_cache_pas_le_texte(db_session, tmp_path, monkeypatch):
    chemin = tmp_path / "bon.docx"
    d = Document()
    d.add_paragraph("Bon de livraison de 120 bouteilles")
    d.save(chemin)
    monkeypatch.setattr(chat, "validate_file_path", lambda x: chemin)

    async def tombe(*a, **k):
        raise RuntimeError("The size of tensor a (189) must match the size of tensor b (105)")

    monkeypatch.setattr(indexation, "index_payload", tombe)
    contexte, erreur = await chat._get_file_context(str(chemin), db_session)
    assert erreur is None and "120 bouteilles" in str(contexte)


def test_deux_fils_n_encodent_jamais_ensemble(monkeypatch):
    dedans, ensemble = [], []

    class Modele:
        def encode(self, textes, convert_to_numpy=True):
            dedans.append(1)
            ensemble.append(len(dedans))
            time.sleep(0.02)
            dedans.pop()
            return np.zeros((len(textes), 3)) if isinstance(textes, list) else np.zeros(3)

    service = EmbeddingsService()
    monkeypatch.setattr(service, "_model", Modele(), raising=False)
    monkeypatch.setattr(EmbeddingsService, "_model", Modele(), raising=False)
    fils = [threading.Thread(target=service.embed_texts, args=(["a"] * 40,)) for _ in range(3)] + [threading.Thread(target=service.embed_text, args=("b",))]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert max(ensemble) == 1 and len(ensemble) == 7
    assert len(service.embed_texts(["a"] * 70)) == 70
