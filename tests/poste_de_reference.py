"""Le poste que simulent les essais, quelle que soit la machine qui les joue.

THÉRÈSE règle le débat local et la fenêtre d'Ollama sur la mémoire vive du
poste (`ollama_budget.plafond_memoire`). Un essai qui laisse lire la vraie
mémoire passe sur une machine de 20 Gio et échoue sur un exécuteur « 16 Go »
(15,6 Gio lus, donc moins de 16 Gio). La suite joue donc par défaut un poste
de 32 Gio (fixture `poste_de_reference` de conftest.py). Un essai qui veut un
autre poste appelle `fixer` avec sa mémoire, ou remplace lui-même la lecture.
"""

import os

GIO = 1024**3
MEMOIRE_DE_REFERENCE = 32 * GIO


def fixer(memoire: int = MEMOIRE_DE_REFERENCE, poser=setattr) -> None:
    """Remplacer les deux lectures natives de la mémoire totale (POSIX et Windows).

    `poser` vaut `monkeypatch.setattr` dans un essai (défait à la fin de
    l'essai) et `setattr` dans un sous-processus jetable. Seule la mémoire
    totale change : les autres clés de `os.sysconf` restent celles du système,
    et Windows (sans `os.sysconf`) n'en reçoit pas.
    """
    from app.services import system_resources

    if hasattr(os, "sysconf"):
        vraie = os.sysconf
        page = vraie("SC_PAGE_SIZE")
        pages = ("SC_PHYS_PAGES", os.sysconf_names.get("SC_PHYS_PAGES"))

        def sysconf(nom):
            return memoire // page if nom in pages else vraie(nom)

        poser(os, "sysconf", sysconf)
    poser(system_resources, "_windows_total_ram_bytes", lambda: memoire)
