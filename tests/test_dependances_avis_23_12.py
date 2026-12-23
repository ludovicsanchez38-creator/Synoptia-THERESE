"""Avis du 22/12/2026 sur pypdf, corrigé par montée de version (règle B-256).

CVE-2026-150312 (GHSA-vxwm-8m4v-3m2w) : la table de caractères d'une police
était découpée en entier avant que sa taille soit refusée. Un PDF de quelques
kilooctets, reçu par mail et lu par THÉRÈSE, prenait des centaines de mégaoctets.
Corrigé en 7.2.0.
"""
import tomllib
import tracemalloc
import zlib
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, StreamObject

RACINE = Path(__file__).resolve().parents[1]
AVIS = "CVE-2026-150312"
ENTREES = 1_000_000  # dix fois la limite que pypdf accepte


def test_le_verrou_corrige_l_avis_sans_l_ignorer():
    verrou = tomllib.loads((RACINE / "uv.lock").read_text(encoding="utf-8"))
    versions = [p["version"] for p in verrou["package"] if p["name"] == "pypdf"]
    assert versions and all(tuple(int(x) for x in v.split(".")[:3]) >= (7, 2, 0) for v in versions), versions
    assert AVIS not in (RACINE / ".github/workflows/ci.yml").read_text(encoding="utf-8")


def _pdf_a_table_demesuree(chemin: Path, bloc: bytes) -> None:
    table = StreamObject()
    table._data = zlib.compress(
        b"begincmap\n1 begincodespacerange\n<00> <FF>\nendcodespacerange\n1 begin" + bloc + b"\n"
        + b"<00> " * ENTREES + b"\nend" + bloc + b"\nendcmap",
        9,
    )
    table[NameObject("/Filter")] = NameObject("/FlateDecode")
    ecrivain = PdfWriter()
    page = ecrivain.add_blank_page(200, 200)
    police = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/TrueType"),
        NameObject("/BaseFont"): NameObject("/Essai"),
        NameObject("/ToUnicode"): ecrivain._add_object(table),
    })
    contenu = DecodedStreamObject()
    contenu.set_data(b"BT /F1 12 Tf 20 20 Td (A) Tj ET")
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): ecrivain._add_object(police)})}
    )
    page[NameObject("/Contents")] = ecrivain._add_object(contenu)
    with chemin.open("wb") as sortie:
        ecrivain.write(sortie)


@pytest.mark.parametrize("bloc", [b"bfchar", b"bfrange"], ids=["caracteres", "plages"])
def test_un_petit_pdf_piege_ne_prend_pas_la_memoire(tmp_path, bloc):
    chemin = tmp_path / "piege.pdf"
    _pdf_a_table_demesuree(chemin, bloc)
    assert chemin.stat().st_size < 100_000
    tracemalloc.start()
    try:
        extract_text(chemin)
        pic = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    # Mesuré le 23/12/2026 : environ 140 Mo avec pypdf 6.21.4, 11 Mo avec 7.4.2.
    assert pic < 60_000_000, f"{pic / 1e6:.0f} Mo pour lire un PDF de {chemin.stat().st_size} octets"
