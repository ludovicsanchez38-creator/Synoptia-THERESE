"""Pose dans chaque classeur les résultats de ses formules, comme Excel les enregistre. Calculés une fois par LibreOffice, rangés dans `resultats.json`."""

import json
import re
import shutil
import zipfile
from pathlib import Path

from openpyxl import load_workbook

CONNUS = json.loads(Path(__file__).with_name("resultats.json").read_text(encoding="utf-8"))
_CASE = re.compile(r'<c r="([A-Z]+\d+)"([^>]*)>(<f>.*?</f>)<v ?/?>(?:</v>)?</c>')


def poser(dossier: Path) -> None:
    for fichier, feuilles in CONNUS.items():
        source = dossier / fichier
        noms, neuf = load_workbook(source).sheetnames, source.with_suffix(".tmp")
        with zipfile.ZipFile(source) as lu, zipfile.ZipFile(neuf, "w", zipfile.ZIP_DEFLATED) as ecrit:
            for piece in lu.infolist():
                octets = lu.read(piece.filename)
                if trouve := re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", piece.filename):
                    octets = _CASE.sub(lambda m, siens=feuilles[noms[int(trouve[1]) - 1]]: _case(m, siens), octets.decode()).encode()
                ecrit.writestr(piece, octets)
        shutil.move(neuf, source)


def _case(m: re.Match[str], siens: dict[str, float]) -> str:
    return f'<c r="{m[1]}"{re.sub(r" t=.[a-z]+.", "", m[2])}>{m[3]}<v>{siens[m[1]]!r}</v></c>'
