"""Deux avis acceptés le 22/12/2026, tant que THÉRÈSE n'emploie pas ce qu'ils visent.

- Pillow 13.0.0, CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9) : une division ou un
  modulo de ``PIL.ImageMath`` par -1, sur une image en mode I, arrête le
  processus. Touche jusqu'à 13.0.0 comprise, aucune version corrigée.
- Transformers 4.57.6, CVE-2026-145808 (GHSA-p9cj-vqc4-6qf6) : la commande
  ``transformers serve`` laisse un client du réseau charger un autre modèle que
  celui imposé. Corrigée en 5.25.0, un saut de majeure.

L'exception de la CI ne vaut que si personne n'appelle ces deux fonctions : ni
THÉRÈSE, ni ce que son paquet autonome embarque. Dès que la condition tombe, ou
qu'une version corrigée entre dans le verrou, ces essais rougissent.
"""
import re
import tomllib
from pathlib import Path

import PIL
import pytest

RACINE = Path(__file__).resolve().parents[1]
BIBLIOTHEQUES = Path(PIL.__file__).resolve().parents[1]
IMAGEMATH = re.compile(rb'ImageMath|_imagingmath')
SERVEUR = re.compile(
    rb'''transformers[-_]cli\W+serve|transformers\s+serve\b|["']transformers["']\s*,\s*["']serve'''
    rb'''|transformers\.(?:commands|cli)\b(?!/)|from\s+transformers\s+import\s+[^\n]*\b(?:commands|cli)\b|\bServeCommand\b'''
)
# (avis, paquet, version acceptée, ce qui est visé, dossiers du paquet lui-même)
AVIS = [
    ('CVE-2026-137940', 'pillow', '13.0.0', IMAGEMATH, ('PIL',)),
    ('CVE-2026-145808', 'transformers', '4.57.6', SERVEUR, ('transformers',)),
]
CAS = pytest.mark.parametrize(('avis', 'paquet', 'version', 'motif', 'siens'), AVIS, ids=[a[1] for a in AVIS])


def _code_de_therese() -> list[Path]:
    """Le moteur, son point d'entrée et sa recette de paquet, les scripts et la coquille du poste."""
    fichiers = [
        *(RACINE / 'src/backend').rglob('*.py'), *(RACINE / 'src/backend').glob('*.spec'),
        *(RACINE / 'scripts').rglob('*.py'), *(RACINE / 'scripts').glob('*.sh'),
        *(RACINE / 'src/frontend/src-tauri/src').rglob('*.rs'), RACINE / 'src/frontend/src-tauri/tauri.conf.json',
        *(RACINE / '.github/workflows').glob('*.yml'),
    ]
    return [f for f in fichiers if '__pycache__' not in f.parts]


def _code_du_paquet(siens: tuple[str, ...]) -> list[Path]:
    """Les bibliothèques installées, celles que PyInstaller range dans le paquet autonome."""
    return [f for f in BIBLIOTHEQUES.rglob('*.py') if f.relative_to(BIBLIOTHEQUES).parts[0] not in siens]


def _employeurs(fichiers: list[Path], motif: re.Pattern[bytes]) -> list[str]:
    trouves = []
    for fichier in fichiers:
        texte = fichier.read_bytes()
        if fichier.suffix == '.yml':  # la CI nomme l'avis qu'elle accepte : ses commentaires ne lancent rien
            texte = b'\n'.join(ligne for ligne in texte.splitlines() if not ligne.lstrip().startswith(b'#'))
        if motif.search(texte):
            trouves.append(str(fichier))
    return trouves


@CAS
def test_therese_n_emploie_pas_ce_que_vise_l_avis(avis, paquet, version, motif, siens):
    fichiers = _code_de_therese()
    assert len(fichiers) > 300, 'le code lu ne ressemble plus à THÉRÈSE'
    assert not _employeurs(fichiers, motif), f'{avis} : à corriger ou à retirer, l’exception ne tient plus'


@CAS
def test_le_paquet_autonome_n_emploie_pas_ce_que_vise_l_avis(avis, paquet, version, motif, siens):
    fichiers = _code_du_paquet(siens)
    assert len(fichiers) > 3000, 'les bibliothèques du paquet n’ont pas été lues'
    assert not _employeurs(fichiers, motif), f'{avis} : une bibliothèque du paquet s’en sert'


@CAS
def test_l_exception_part_avec_la_version_acceptee(avis, paquet, version, motif, siens):
    verrou = tomllib.loads((RACINE / 'uv.lock').read_text(encoding='utf-8'))
    versions = {p['version'] for p in verrou['package'] if p['name'] == paquet}
    ci = (RACINE / '.github/workflows/ci.yml').read_text(encoding='utf-8')
    assert (f'--ignore-vuln {avis}' in ci) is (versions == {version}), (
        f'{paquet} {versions} : accepter {avis} seulement en {version}, et le retirer au premier correctif'
    )
    assert f'"{paquet}": "{version}"' in ci, 'la CI doit elle aussi refuser une exception devenue sans objet'


def test_le_code_ecrit_par_un_modele_n_y_a_pas_acces():
    from app.services.skills.code_executor import ALLOWED_IMPORTS

    racines = {module.split('.')[0] for modules in ALLOWED_IMPORTS.values() for module in modules}
    assert racines and not racines & {'PIL', 'transformers'}


@pytest.mark.parametrize(('motif', 'code'), [
    (IMAGEMATH, b'from PIL import Image, ImageMath'),
    (IMAGEMATH, b'PIL.ImageMath.lambda_eval(f, a=im)'),
    (SERVEUR, b"subprocess.Popen(['transformers', 'serve', '--port', '8000'])"),
    (SERVEUR, b'os.system("transformers serve --force-model x")'),
    (SERVEUR, b'transformers-cli serve'),
    (SERVEUR, b'from transformers.commands.serving import ServeCommand'),
])
def test_la_surveillance_voit_un_emploi(motif, code):
    assert motif.search(code)


@pytest.mark.parametrize('code', [
    b'from PIL import Image, ImageOps',
    b'from sentence_transformers import SentenceTransformer',
    b'blob/main/src/transformers/commands/env.py',
    b'token generated when running `transformers-cli\n            login`',
])
def test_la_surveillance_laisse_passer_le_reste(code):
    assert not IMAGEMATH.search(code) and not SERVEUR.search(code)
