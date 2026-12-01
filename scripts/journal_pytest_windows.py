"""Conserver les phases pytest quand un délai arrête brutalement le processus."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path


class Journal:
    def __init__(self, chemin: Path):
        self.sortie = chemin.open(mode="w", encoding="utf-8", newline="\n", buffering=1)

    def ecrire(self, **evenement):
        # Chaque ligne est envoyée au système avant de rendre la main à pytest.
        self.sortie.write(json.dumps(evenement, ensure_ascii=True) + "\n")

    def pytest_runtest_logstart(self, nodeid):
        self.ecrire(nodeid=nodeid, phase="debut")

    def pytest_runtest_logreport(self, report):
        self.ecrire(nodeid=report.nodeid, phase=report.when,
                    verdict=report.outcome, duree=report.duration)

    def pytest_unconfigure(self):
        self.sortie.close()


def pytest_addoption(parser):
    parser.addoption("--journal-phases", metavar="JSONL")


def pytest_configure(config):
    chemin = config.getoption("--journal-phases")
    if chemin:
        config.pluginmanager.register(Journal(Path(chemin)), "journal-phases-windows")


def lire_phases(journal: Path):
    occurrences = []
    with journal.open(mode="r", encoding="utf-8") as source:
        for ligne in source:
            if not ligne.endswith("\n"):
                break  # Une interruption peut tronquer la dernière ligne.
            evenement = json.loads(ligne)
            nodeid, phase = evenement["nodeid"], evenement["phase"]
            if phase == "debut":
                occurrences.append((nodeid, {}))
            else:
                courant, phases = occurrences[-1]
                if courant != nodeid:
                    raise ValueError(f"Phases pytest non séquentielles pour {nodeid}")
                phases[phase] = evenement
    return occurrences


def ecrire_partiel(occurrences, destination: Path):
    suite = ET.Element("testsuite", name="pytest - rapport partiel")
    for nodeid, phases in occurrences:
        chemin, _, nom = nodeid.partition("::")
        duree = sum(phase["duree"] for phase in phases.values())
        cas = ET.SubElement(suite, "testcase", classname=chemin, name=nom, time=f"{duree:.3f}")
        if "teardown" not in phases:
            ordre = ("setup", "call", "teardown")
            if phases.get("setup", {}).get("verdict") in {"failed", "skipped"}:
                ordre = ("setup", "teardown")
            etape = next(phase for phase in ordre if phase not in phases)
            ET.SubElement(cas, "error", message=f"Rapport interrompu avant le bilan de {etape}")
        for phase, evenement in phases.items():
            if evenement["verdict"] == "failed":
                nature = "failure" if phase == "call" else "error"
                ET.SubElement(cas, nature, message=f"Échec signalé pendant {phase}")
            elif evenement["verdict"] == "skipped":
                ET.SubElement(cas, "skipped", message=f"Cas sauté pendant {phase}")

    suite.set("tests", str(len(occurrences)))
    for compteur, element in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
        suite.set(compteur, str(sum(cas.find(element) is not None for cas in suite)))
    ET.ElementTree(suite).write(destination, encoding="utf-8", xml_declaration=True)


def choisir_rapport(rapport: Path, journal: Path, partiel: Path) -> Path | None:
    try:
        racine = ET.parse(rapport).getroot()
    except (FileNotFoundError, ET.ParseError):
        pass
    else:
        if racine.tag == "testsuite" or racine.find("testsuite") is not None:
            return rapport

    if journal.is_file() and (occurrences := lire_phases(journal)):
        ecrire_partiel(occurrences, partiel)
        return partiel
    return None
