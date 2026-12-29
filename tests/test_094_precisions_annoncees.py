"""Avant l'accord, les ajouts que la réponse cite se retrouvent dans le fichier."""
from unittest.mock import AsyncMock

import pytest
from app.services.retouche import geste
from docx import Document

CAS = [
    ("Lutherie", "J’ajoute la précision de l’heure.", "par heure"),
    ("Équitation", "Je précise « sur réservation » dans le document.", "sur réservation"),
    ("Rénovation", 'J’inscris la mention "transport inclus".', "transport inclus"),
]


@pytest.mark.parametrize(("metier", "annonce", "unite"), CAS)
@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize("presente", [False, True])
async def test_ajout_cite_dans_la_reponse(db_session, monkeypatch, fmt, metier, annonce, unite, presente):
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=[]))
    contenu = f"# {metier}\n\nTarif normal de la prestation : 65 €" + (f" {unite}" if presente else "")
    a = {"format": fmt, "title": metier, "content": contenu}
    await geste.poser_la_retouche(a, db_session, "fil", "Mets mes tarifs au propre", annonce)
    assert a["content"] == contenu
    if presente:
        assert "a_savoir" not in a and geste.CLE_A_REVOIR not in a
    else:
        assert ("heure" if "heure" in unite else unite) in a["a_savoir"]
        assert "DOCUMENT À REVOIR" in a[geste.CLE_A_REVOIR]


@pytest.mark.parametrize(("metier", "annonce", "unite"), CAS)
async def test_copie_word_et_suppression(db_session, tmp_path, monkeypatch, metier, annonce, unite):
    p = tmp_path / "source.docx"
    doc = Document()
    doc.add_heading(metier, 1)
    doc.add_paragraph("La prestation de base coûte 70 €.")
    doc.save(p)
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=[geste._Source(p, p.name)]))
    for promesse, alerte in [(annonce, True), (f"Je retire « {unite} ».", False), ("Je passe le prix à 80 €.", False)]:
        a = {"format": "docx", "title": metier, "content": f"# {metier}\n\nLa prestation de base coûte 80 €."}
        await geste.poser_la_retouche(a, db_session, "fil", "Corrige le prix", promesse)
        assert geste.CLE_RETOUCHE in a and bool(a.get("a_savoir")) == alerte


async def test_le_nombre_de_remplacements_se_verifie(db_session, tmp_path, monkeypatch):
    doc = Document()
    p = tmp_path / "location.docx"
    for lieu in ("hangar", "garage", "dépôt"):
        doc.add_paragraph(f"Le loyer du {lieu} est de 115 €.")
    doc.save(p)
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=[geste._Source(p, p.name)]))
    for nombre in ("deux", "trois"):
        a = {"format": "docx", "content": "\n".join(x.text.replace("115", "135") for x in doc.paragraphs)}
        await geste.poser_la_retouche(a, db_session, "fil", "Passe le loyer à 135 €", f"Je remplace le loyer aux {nombre} endroits concernés.")
        if nombre == "deux":
            assert "3" in a["a_savoir"]
        else:
            assert "a_savoir" not in a
