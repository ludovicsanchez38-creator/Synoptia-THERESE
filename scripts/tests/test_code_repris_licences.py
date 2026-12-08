"""Annexe « Portions de code reprises » de THIRD_PARTY_LICENSES (avis MIT d'Hermes Agent)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'third_party_licenses.py'
ROOT = Path(__file__).resolve().parents[2]
AVIS = 'MIT License\n\nCopyright (c) 2025 Nous Research\n\nPermission is hereby granted, free of charge.\n'


class CodeReprisTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('licenses', SCRIPT)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    def test_les_notices_livrees_portent_l_avis_de_chaque_portion(self):
        texte = (ROOT / 'THIRD_PARTY_LICENSES').read_text(encoding='utf-8')
        portions = json.loads((ROOT / 'licenses/code-repris.json').read_text(encoding='utf-8'))['portions']
        self.assertTrue(portions)
        self.assertIn('Copyright (c) 2025 Nous Research', texte)
        for portion in portions:
            self.assertIn(portion['avis'].rstrip('\n'), texte)
            self.assertIn('Fichier chez THÉRÈSE : ' + portion['fichier'], texte)
        self.assertTrue(texte.endswith(self.m.render_code_repris(ROOT)))

    def _racine(self, dossier, contenu):
        racine = Path(dossier)
        (racine / 'licenses').mkdir()
        (racine / 'src').mkdir()
        if contenu is not None:
            (racine / 'src/repris.py').write_text(contenu, encoding='utf-8')
        portion = {'projet': 'Projet', 'auteur': 'Nous Research', 'annee': '2025', 'licence': 'MIT',
                   'source': 'https://example.invalid/projet', 'fichier': 'src/repris.py', 'avis': AVIS}
        (racine / self.m.CODE_REPRIS).write_text(json.dumps({'portions': [portion]}), encoding='utf-8')
        return racine

    def test_avis_present_aux_espaces_pres_est_rendu(self):
        with tempfile.TemporaryDirectory() as dossier:
            contenu = '"""Repris.\n\n    ' + AVIS.replace('\n', '\n    ') + '"""\n'
            rendu = self.m.render_code_repris(self._racine(dossier, contenu))
        self.assertIn('Portions de code reprises', rendu)
        self.assertIn('Fichier chez THÉRÈSE : src/repris.py', rendu)
        self.assertIn(AVIS.rstrip('\n'), rendu)

    def test_fichier_absent_ou_sans_avis_est_refuse(self):
        for contenu, motif in ((None, 'fichier absent'), ('print(1)\n', 'avis absent')):
            with tempfile.TemporaryDirectory() as dossier:
                racine = self._racine(dossier, contenu)
                with self.assertRaisesRegex(ValueError, motif):
                    self.m.render_code_repris(racine)

    def test_sans_catalogue_rien_n_est_ajoute(self):
        with tempfile.TemporaryDirectory() as dossier:
            self.assertEqual(self.m.render_code_repris(Path(dossier)), '')


if __name__ == '__main__':
    unittest.main()
