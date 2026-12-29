"""Le calendrier de chaque contrôle doit correspondre à ce qui se lit."""
import pytest
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn


@pytest.mark.parametrize(("demande", "valeur", "jour"), [
    ("Reporte le prêt du livre au mercredi 3 mars 2027.", "mercredi 3 mars 2027", "2027-03-03"),
    ("Change le retrait de la broche pour le 05/02/2027.", "05/02/2027", "2027-02-05"),
    ("Laisse en blanc le jour du tirage.", "........", None),
])
def test_seul_le_calendrier_modifie_suit_le_texte(tmp_path, poste_a_paris, demande, valeur, jour):
    doc = Document()
    doc.add_paragraph("Justificatif à présenter au comptoir le jour indiqué.")
    p = doc.add_paragraph()
    for nom, n in (("Retrait", 13), ("Limite", 27)):
        p.add_run(f" {nom} : ")
        p._p.append(parse_xml(f'<w:sdt {nsdecls("w")}><w:sdtPr><w:date w:fullDate="2027-01-{n}T00:00:00Z"/></w:sdtPr>'
                              f'<w:sdtContent><w:r><w:t>{n} janvier 2027</w:t></w:r></w:sdtContent></w:sdt>'))
    source, sortie = tmp_path / "retrait.docx", tmp_path / "copie.docx"
    doc.save(source)
    retoucher("docx", source, f"Justificatif à présenter au comptoir le jour indiqué.\n\nRetrait : {valeur} Limite : 27 janvier 2027",
              sortie, message=demande)
    un, deux = Document(sortie).element.body.iter(qn("w:sdt"))
    assert "".join(t.text or "" for t in un.iter(qn("w:t"))) == valeur
    assert next(un.iter(qn("w:date"))).get(qn("w:fullDate")) == (jour + "T00:00:00Z" if jour else None)
    assert next(deux.iter(qn("w:date"))).get(qn("w:fullDate")) == "2027-01-27T00:00:00Z"
