#!/usr/bin/env python3
"""Inventorier les octets natifs réellement livrés ; refuser une origine non revue.

Le catalogue est une preuve versionnée, jamais une liste de noms autorisés.
Une évolution du runner exige un nouveau rapprochement SHA-256 et une revue des
notices/sources. Aucune licence n'est déduite d'un SONAME.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import importlib.metadata
import importlib.machinery
import json
import os
import re
import subprocess
import sys
import sysconfig
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import cpython_components

ROOT = Path(__file__).resolve().parents[1]
CATALOG = 'licenses/system-libraries.lock.json'
UBUNTU_MIRROR = 'https://archive.ubuntu.com/ubuntu/'
UBUNTU_LAUNCHPAD = 'https://launchpad.net/ubuntu/+archive/primary/'
MACOS_PACKAGE_URL = 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg'
MACOS_PACKAGE_SHA256 = '3053592af66128269efab37fe7851a4894920b27c442aeec99ce4d34d17c07e3'
WINDOWS_MEMBERS = {
    'python313.dll': ('core', 'python.dll'),
    'vcruntime140.dll': ('exe', 'vcruntime140.dll'),
    'vcruntime140_1.dll': ('exe', 'vcruntime140_1.dll'),
    'libcrypto-3.dll': ('lib', 'libcrypto_3.dll'),
    'libssl-3.dll': ('lib', 'libssl_3.dll'),
    'libffi-8.dll': ('lib', 'libffi_8.dll'),
    'sqlite3.dll': ('lib', 'sqlite3.dll'),
}
WINDOWS_IDENTITY = {
    'python313.dll': ('CPython', '3.13.17', 'CPython'),
    'vcruntime140.dll': ('Microsoft VC Runtime', '14.51.36247.0', 'microsoft-distributable-code'),
    'vcruntime140_1.dll': ('Microsoft VC Runtime', '14.51.36247.0', 'microsoft-distributable-code'),
    'libcrypto-3.dll': ('OpenSSL', '3.5.9', 'openssl'),
    'libssl-3.dll': ('OpenSSL', '3.5.9', 'openssl'),
    'libffi-8.dll': ('libffi', '3.4.4', 'libffi'),
    'sqlite3.dll': ('SQLite', '3.50.4', 'sqlite3'),
}
# Runtime VC++ pris dans le redistribuable de Visual Studio (windows_runtime.py),
# livré sur décision de Ludo du 06/11/2026 (carte val-2026-11-06-24) sous les
# conditions « Distributable Code » de Visual Studio Community 2026, notice jointe.
VS_REDIST_VERSION = '14.52.37025'
VS_REDIST_MEMBERS = {
    'msvcp140.dll': 'Microsoft.VC145.CRT',
    'msvcp140_1.dll': 'Microsoft.VC145.CRT',
    'vcomp140.dll': 'Microsoft.VC145.OpenMP',
}
VS_REDIST_DISTRIBUTION = 'Visual Studio 18, redistribuable MSVC ' + VS_REDIST_VERSION + ' x64'
VS_REDIST_NOTICE = 'licenses/system-windows/microsoft-visual-studio-distributable-code.txt'
VS_LICENSE_TERMS = 'licenses/system-windows/visual-studio-2026-community-license-ENU-20261106.docx'
VS_DISTRIBUTABLE_LIST = 'licenses/system-windows/visual-studio-2026-redistribution-20261106.html'
BUILD = '.work-release/system-libraries.json'
ANALYSIS = '.work-release/pyinstaller-origins.json'
KNOWN = {'GPL-3.0-or-later', 'LGPL-2.1-or-later', 'GPL-3.0-or-later WITH GCC-exception-3.1',
         'bzip2-1.0.6', 'Apache-2.0', 'MIT', 'LicenseRef-Public-Domain', 'X11',
         'BSD-3-Clause', 'Zlib', 'PSF-2.0', 'LicenseRef-Microsoft-Distributable-Code'}
REVIEWED_LICENSES = {'readline': 'GPL-3.0-or-later', 'gdbm': 'GPL-3.0-or-later',
    'glibc': 'LGPL-2.1-or-later', 'gcc-12': 'GPL-3.0-or-later WITH GCC-exception-3.1',
    'bzip2': 'bzip2-1.0.6', 'openssl': 'Apache-2.0', 'libffi': 'MIT',
    'xz-utils': 'LicenseRef-Public-Domain', 'ncurses': 'X11', 'sqlite3': 'LicenseRef-Public-Domain',
    'util-linux': 'BSD-3-Clause', 'zlib': 'Zlib', 'CPython': 'PSF-2.0',
    'microsoft-distributable-code': 'LicenseRef-Microsoft-Distributable-Code',
    'visual-studio-redist': 'LicenseRef-Microsoft-Distributable-Code'}
MAGICS = {b'\x7fELF', b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf',
          b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca', b'\xca\xfe\xba\xbf'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def native(head):
    return head[:4] in MAGICS or head[:2] == b'MZ'


def known_license(value):
    return bool(value and not re.search(r'unknown|NOASSERTION|inconnue|TODO', value, re.I))


def local(root, name):
    path = root / name
    if Path(name).is_absolute() or '..' in Path(name).parts or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Chemin de preuve invalide')
    return path


def checked_file(root, item):
    path = local(root, item['path'])
    raw = path.read_bytes()
    if sha(raw) != item['sha256']:
        raise ValueError('Preuve/notice modifiée : ' + item['path'])
    return raw


def validate_catalog(catalog, root):
    if catalog.get('schema') != 1:
        raise ValueError('Schéma système inconnu')
    evidence = json.loads(checked_file(root, catalog['evidence']))
    originals = evidence['bibliotheques']
    rows = catalog['libraries']
    names = {r['name'] for r in rows}
    if len(names) != len(rows) or names != set(originals) | {'libpython3.13.so.1.0'}:
        raise ValueError('Couverture du catalogue différente de la preuve')
    update_evidence = json.loads(checked_file(root, catalog['linux_update_evidence']))
    updates = update_evidence['bibliotheques']
    updated_rows = catalog['linux_updates']
    if (len(updated_rows) != len(updates) or {r['name'] for r in updated_rows} != set(updates)
            or not updates.keys() <= originals.keys()):
        raise ValueError('Couverture des mises à jour Linux différente de la preuve')
    with_evidence = [(row, originals.get(row['name'])) for row in rows]
    with_evidence.extend((row, updates[row['name']]) for row in updated_rows)
    if len({r['sha256'] for r, _ in with_evidence}) != len(with_evidence):
        raise ValueError('Empreinte Linux dupliquée')
    for row, original in with_evidence:
        if (row['platform'] != 'Linux' or row['license'] != REVIEWED_LICENSES.get(row['source_package']) or
                row['license'] not in KNOWN) or not re.fullmatch('[0-9a-f]{64}', row['sha256']):
            raise ValueError('Licence/empreinte système inconnue : ' + row['name'])
        checked_file(root, row['notice'])
        if original is not None:
            for key, old in [('sha256', 'sha256_dans_le_deb'), ('package', 'paquet'),
                             ('version', 'version'), ('source_package', 'source'),
                             ('source_version', 'version'), ('binary_package_sha256', 'deb_sha256'),
                             ('binary_member', 'fichier')]:
                if row[key] != original[old]:
                    raise ValueError('Identité système différente de la preuve : ' + row['name'])
            if row['binary_package_url'] != 'https://archive.ubuntu.com/ubuntu/' + original['deb']:
                raise ValueError('URL du paquet différente de la preuve')
        elif (row['package'], row['version'], row['sha256']) != (
                'CPython', '3.13.17', 'a2402bd49cbfaa23e9cdeb7dde5feed0c21f3d915a84ee8d909b9d9d6b75560c'):
            raise ValueError('Identité CPython différente du complément relu')
        needs_source = ('GPL' in row['license'] and 'WITH GCC-exception-3.1' not in row['license'])
        if row['source_required'] != needs_source:
            raise ValueError('Obligation de sources contradictoire : ' + row['name'])
        if needs_source and not any(s['package'] == row['source_package'] and
                                   s['version'] == row['source_version'] for s in catalog['sources']):
            raise ValueError('Sources système absentes : ' + row['name'])
    expected = [{'package': s['paquet_source'], 'version': s['version'], 'filename': s['fichier'],
                 'url': s['url'].replace('http:', 'https:'), 'sha256': s['sha256'], 'size': s['octets']}
                for s in evidence['sources']]
    if catalog['sources'] != expected:
        raise ValueError('Sources système différentes de la preuve (dsc/orig/correctifs/signatures requis)')
    mac = json.loads(checked_file(root, catalog['macos_evidence']))
    notice = mac['package_notice']
    if notice['member'] != 'Resources/License.rtf':
        raise ValueError('Notice du paquet macOS différente de la preuve')
    checked_file(root, {'path': notice['local_copy'], 'sha256': notice['sha256']})
    if (mac.get('schema') != 1 or mac.get('binary_package_url') != MACOS_PACKAGE_URL or
            mac.get('binary_package_sha256') != MACOS_PACKAGE_SHA256 or
            catalog['macos_libraries'] != [entry['catalog_row'] for entry in mac['libraries']] or
            len(mac['libraries']) != 4 or mac['excluded']):
        raise ValueError('Catalogue système macOS différent de la preuve relue')
    mac_names = {r['name'] for r in catalog['macos_libraries']}
    if mac_names != {'Python.framework/Versions/3.13/Python', 'libcrypto.3.dylib',
                     'libncurses.6.dylib', 'libssl.3.dylib'}:
        raise ValueError('Couverture système macOS ambiguë')
    mac_by_name = {r['name']: r for r in catalog['macos_libraries']}
    for entry in mac['libraries']:
        row = entry['catalog_row']
        member = ('Versions/3.13/' + row['name'].removeprefix('Python.framework/Versions/3.13/')
                  if row['name'].startswith('Python.framework/Versions/3.13/') else
                  'Versions/3.13/lib/' + row['name'])
        if (row['platform'] != 'macOS' or row['binary_member'] != member or
                row['binary_package_url'] != MACOS_PACKAGE_URL or
                row['binary_package_sha256'] != MACOS_PACKAGE_SHA256 or
                row['distribution'] != 'python.org CPython 3.13.17 macOS 11+ universal2' or
                row['license'] != REVIEWED_LICENSES.get(row['source_package']) or
                row['license'] not in KNOWN or not re.fullmatch('[0-9a-f]{64}', row['sha256']) or
                row['size'] <= 0 or row['source_required'] or not entry['version_observation'] or
                not entry['notice_provenance']['sha256'] == row['notice']['sha256']):
            raise ValueError('Identité système macOS différente de la preuve : ' + row['name'])
        checked_file(root, row['notice'])
    ssl = next(e for e in mac['libraries'] if e['catalog_row']['name'] == 'libssl.3.dylib')
    if ssl['version_observation'].get('linked_library_sha256') != mac_by_name['libcrypto.3.dylib']['sha256']:
        raise ValueError('OpenSSL macOS sans paire vérifiée')
    win = json.loads(checked_file(root, catalog['windows_evidence']))
    packages = win['binary_packages']
    visual_studio = win['visual_studio_redist']['libraries']
    if (win.get('schema') != 1 or len(packages) != 3 or
            {p['id']: (p['url'], p['sha256']) for p in packages} !=
            {key: (cpython_components.windows_msi_url(key), value)
             for key, value in cpython_components.WINDOWS_MSI.items()} or
            catalog['windows_libraries'] != [entry['catalog_row'] for entry in win['libraries'] + visual_studio] or
            len(win['libraries']) != 7 or
            {r['name'] for r in catalog['windows_libraries']} != set(WINDOWS_MEMBERS) | set(VS_REDIST_MEMBERS)):
        raise ValueError('Catalogue système Windows différent de la preuve relue')
    package_notice = win['package_notice']
    if (package_notice['binary_package'] != 'exe' or package_notice['member'] != 'LICENSE.txt' or
            package_notice['section']['path'] != 'licenses/system-windows/microsoft-distributable-code.txt'):
        raise ValueError('Notice Microsoft différente de la preuve')
    checked_file(root, package_notice)
    checked_file(root, package_notice['section'])
    for entry in win['libraries']:
        row = entry['catalog_row']
        package, member = WINDOWS_MEMBERS[row['name']]
        identity = WINDOWS_IDENTITY[row['name']]
        if (row['platform'] != 'Windows' or row['distribution'] != 'python.org CPython 3.13.17 Windows x64' or
                (row['package'], row['version'], row['source_package']) != identity or
                row['source_version'] != row['version'] or
                row['binary_package_url'] != cpython_components.windows_msi_url(package) or
                row['binary_package_sha256'] != cpython_components.WINDOWS_MSI[package] or
                row['binary_member'] != member or row['size'] <= 0 or
                not re.fullmatch('[0-9a-f]{64}', row['sha256']) or
                row['license'] != REVIEWED_LICENSES.get(row['source_package']) or
                row['license'] not in KNOWN or row['source_required'] or
                not entry['version_observation'].get('value') or
                entry['notice_provenance']['sha256'] != row['notice']['sha256']):
            raise ValueError('Identité système Windows différente de la preuve : ' + row['name'])
        checked_file(root, row['notice'])
    if win['excluded']:
        raise ValueError('Exclusion Windows sans décision : ' + ', '.join(e['name'] for e in win['excluded']))
    validate_visual_studio_redist(win['visual_studio_redist'], root)


def validate_visual_studio_redist(vs, root):
    """Runtime VC++ de Visual Studio : octets du runner et conditions Microsoft relues.

    Seuls les dossiers CRT et OpenMP du redistribuable sont redistribuables ;
    debug_nonredist (et OpenMP.LLVM qu'il contient) relève des « Utilities ».
    """
    for key, path in (('license_terms', VS_LICENSE_TERMS), ('distributable_list', VS_DISTRIBUTABLE_LIST),
                      ('notice', VS_REDIST_NOTICE)):
        if vs[key]['path'] != path:
            raise ValueError('Conditions Microsoft différentes de la preuve : ' + key)
        checked_file(root, vs[key])
    base = vs['redist_root'].replace('\\', '/').lower().rstrip('/')
    if (vs['redist_version'] != VS_REDIST_VERSION or
            not base.endswith('/vc/redist/msvc/' + VS_REDIST_VERSION + '/x64') or
            vs['license_terms']['section'] != '8. DISTRIBUTABLE CODE' or
            vs['distributable_list']['section'] != 'Visual C++ Runtime Files' or
            len(vs['libraries']) != len(VS_REDIST_MEMBERS) or
            {e['catalog_row']['name'] for e in vs['libraries']} != set(VS_REDIST_MEMBERS)):
        raise ValueError('Redistribuable Visual Studio différent de la preuve relue')
    for entry in vs['libraries']:
        row = entry['catalog_row']
        folder = VS_REDIST_MEMBERS[row['name']]
        runner = entry['runner_path'].replace('\\', '/').lower()
        if (row['platform'] != 'Windows' or row['distribution'] != VS_REDIST_DISTRIBUTION or
                row['package'] != 'Microsoft Visual C++ Redistributable' or
                row['source_package'] != 'visual-studio-redist' or row['source_version'] != row['version'] or
                row['binary_member'] != f'VC/Redist/MSVC/{VS_REDIST_VERSION}/x64/{folder}/{row["name"]}' or
                runner != f'{base}/{folder.lower()}/{row["name"]}' or 'debug_nonredist' in runner or
                row['size'] <= 0 or not re.fullmatch('[0-9a-f]{64}', row['sha256']) or
                row['license'] != REVIEWED_LICENSES.get(row['source_package']) or
                row['license'] not in KNOWN or row['source_required'] or row['notice'] != vs['notice'] or
                entry['version_observation'] != {'kind': 'utf16le', 'value': row['version']} or
                entry['version_resource'].get('FileVersion') != row['version'] or
                not entry['authenticode_certificates']):
            raise ValueError('Identité Visual Studio différente de la preuve : ' + row['name'])


def load_catalog(root=ROOT):
    catalog = json.loads((root / CATALOG).read_text(encoding='utf-8'))
    validate_catalog(catalog, root)
    catalog['cpython'] = cpython_components.load(root)
    return catalog


def reviewed_libraries(catalog):
    return catalog['libraries'] + catalog['linux_updates'] + catalog['macos_libraries'] + catalog['windows_libraries']


def render_notices(root=ROOT):
    catalog = load_catalog(root)
    lines = ['Bibliothèques système — catalogue relu et contrôlé au build',
             'Les versions ci-dessous constituent un catalogue conservateur ; les fichiers effectivement',
             'embarqués sont dans system-libraries.json et dans les preuves de chaque installeur.',
             'Sources exactes : THERESE-sources-systeme-linux.tar.gz, jointe à la même release.',
             'Les trois composants readline, gdbm et glibc y incluent les correctifs de distribution.', '']
    notices = {}
    for row in reviewed_libraries(catalog):
        lines += [row['name'] + ' — ' + row['package'] + ' ' + row['version'],
                  'Distribution : ' + row['distribution'], 'Licence : ' + row['license'],
                  'SHA-256 : ' + row['sha256'], 'Source : ' + row['source_package'] + ' ' + row['source_version']]
        if 'GPL' in row['license']:
            lines.append('ATTENTION COPYLEFT' + (' — exception GCC Runtime Library 3.1' if 'WITH' in row['license'] else ' — sources jointes'))
        notices[row['notice']['path']] = checked_file(root, row['notice']).decode('utf-8').replace('\r\n', '\n')
    # Les copyright Debian renvoient parfois aux common-licenses du système.
    for filename in ('GPL-2.0.json', 'GPL-3.0.txt', 'LGPL-2.0.txt', 'LGPL-2.1.txt', 'GCC-exception-3.1.txt'):
        path = root / 'licenses/supplements' / filename
        raw = path.read_text(encoding='utf-8')
        notices['licence complète/' + filename] = json.loads(raw)['text'] if filename.endswith('.json') else raw
    for path, text in sorted(notices.items()):
        lines += ['', '=' * 72, path, text]
    return '\n'.join(lines) + '\n\n' + cpython_components.render(root, catalog['cpython'])


def ubuntu_download_urls(item: dict) -> tuple[str, str | None]:
    """Dériver l'archive permanente des champs verrouillés, sans autre origine."""
    package, version, filename = (item[key] for key in ('package', 'version', 'filename'))
    for value, pattern in ((package, r'[a-z0-9][a-z0-9+.-]*'),
                           (version, r'[0-9][A-Za-z0-9.+:~\-]*'),
                           (filename, r'[A-Za-z0-9][A-Za-z0-9.+:~_\-]*')):
        if not re.fullmatch(pattern, value):
            raise ValueError('Identité Ubuntu invalide : ' + value)
    permanent = (UBUNTU_LAUNCHPAD + '+files/' + filename if filename.endswith('.deb') else
                 UBUNTU_LAUNCHPAD + f'+sourcefiles/{package}/{version}/{filename}')
    url = item['url']
    if url == permanent:
        return url, None
    mirror_pattern = (re.escape(UBUNTU_MIRROR) +
                      r'pool/(?:main|universe|restricted|multiverse)/[a-z0-9]+/' +
                      re.escape(package) + '/' + re.escape(filename))
    if not re.fullmatch(mirror_pattern, url):
        raise ValueError('URL Ubuntu non canonique : ' + url)
    return url, permanent


class UbuntuRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuser une destination non admise avant qu'urllib ne la demande."""

    def __init__(self, allowed_hosts: set[str]):
        self.allowed_hosts = allowed_hosts

    def http_error_302(self, req, fp, code, msg, headers):
        location = headers.get('location', headers.get('uri'))
        if location is not None:
            target = urllib.parse.urlsplit(urllib.parse.urljoin(req.full_url, location))
            # Comparer l'autorité entière exclut aussi les ports explicites
            # (même :443) et les identifiants placés avant l'hôte.
            if target.scheme != 'https' or target.netloc.lower() not in self.allowed_hosts:
                fp.close()
                raise ValueError('Redirection Ubuntu refusée vers l’hôte : ' +
                                 (target.hostname or '(sans hôte)'))
        return super().http_error_302(req, fp, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


# 30/11/2026 : archive.ubuntu.com répond 403 à l'agent par défaut d'urllib
# (« Python-urllib/3.x ») et 200 à un agent nommé. L'assembleur s'annonce.
AGENT_SOURCES = 'THERESE-sources/1 (+https://github.com/ludovicsanchez38-creator/Synoptia-THERESE)'


def ouvreur_ubuntu(hosts: set[str]):
    opener = urllib.request.build_opener(UbuntuRedirectHandler(hosts))
    opener.addheaders = [('User-Agent', AGENT_SOURCES)]
    return opener


def download_ubuntu_source(item: dict) -> bytes:
    url, permanent = ubuntu_download_urls(item)
    launchpad_hosts = {'launchpad.net', 'launchpadlibrarian.net'}
    hosts = {'archive.ubuntu.com'} if permanent is not None else launchpad_hosts
    opener = ouvreur_ubuntu(hosts)
    try:
        with opener.open(url, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        # 404 : fichier retiré du miroir ; 403 : miroir qui refuse le client.
        if exc.code not in (403, 404) or permanent is None:
            raise
        exc.close()
    # Un seul repli : les erreurs Launchpad, délais et autres codes HTTP
    # remontent au CLI. L'assembleur contrôle SHA-256 ET taille avant écriture.
    opener = ouvreur_ubuntu(launchpad_hosts)
    with opener.open(permanent, timeout=60) as response:
        return response.read()


def assemble_sources(folder, root=ROOT, cache=None):
    catalog = load_catalog(root)
    folder.mkdir(parents=True, exist_ok=False)
    for item in catalog['sources']:
        cached = cache / item['filename'] if cache else None
        if cached and cached.is_file():
            raw = cached.read_bytes()
        else:
            raw = download_ubuntu_source(item)
        if sha(raw) != item['sha256'] or len(raw) != item['size']:
            raise ValueError('Source système altérée : ' + item['filename'])
        target = folder / 'sources' / item['filename']
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(raw)
    windows = json.loads(checked_file(root, catalog['windows_evidence']))
    for item in [catalog['evidence'], catalog['linux_update_evidence'], catalog['macos_evidence'], catalog['windows_evidence'],
                 {'path': 'licenses/system-macos/License.rtf',
                  'sha256': json.loads(checked_file(root, catalog['macos_evidence']))['package_notice']['sha256']},
                 windows['package_notice'],
                 windows['visual_studio_redist']['license_terms'],
                 windows['visual_studio_redist']['distributable_list'],
                 *[r['notice'] for r in reviewed_libraries(catalog)]]:
        target = folder / item['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(checked_file(root, item))
    for item in [catalog['cpython']['evidence'], catalog['cpython']['macos_evidence'],
                 catalog['cpython']['windows_evidence'],
                 *cpython_components.notice_files(catalog['cpython'])]:
        target = folder / item['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(cpython_components.checked(root, item))
    (folder / cpython_components.CATALOG).write_bytes((root / cpython_components.CATALOG).read_bytes())
    (folder / 'system-libraries.lock.json').write_bytes((root / CATALOG).read_bytes())
    (folder / 'THIRD_PARTY_LICENSES-systeme-linux.txt').write_text(render_notices(root), encoding='utf-8')
    (folder / 'LISEZMOI-SOURCES.txt').write_bytes((root / 'licenses/LISEZMOI-SOURCES.txt').read_bytes())
    return len(catalog['sources']), sum(i['size'] for i in catalog['sources'])


def scan_tree(directory):
    if not directory.is_dir():
        raise ValueError('Dossier de binaires absent')
    result = {}
    for path in sorted(directory.rglob('*')):
        if path.is_symlink():
            if not path.resolve().is_relative_to(directory.resolve()) or not path.exists():
                raise ValueError('Lien de bibliothèque hors dossier : ' + path.name)
            if path.is_dir():
                raise ValueError('Répertoire symbolique à inventorier explicitement : ' + path.name)
        if path.is_file():
            with path.open('rb') as f:
                head = f.read(4)
            if native(head):
                result[path.relative_to(directory).as_posix()] = file_sha(path)
    return result


# Runtime C universel (UCRT) : composant de Windows depuis Windows 10, que
# Tauri 2 exige déjà. Microsoft déconseille son déploiement local ; PyInstaller
# le ramasse là où le PATH du runner le trouve (dossier d'un JDK le 06/11/2026).
UCRT = re.compile(r'(?:api-ms-win-[a-z0-9-]+|ucrtbase)\.dll', re.I)


def is_windows_ucrt(name):
    return bool(UCRT.fullmatch(Path(name.replace('\\', '/')).name))


def without_windows_ucrt(toc):
    """Retirer l'UCRT de la table des binaires PyInstaller (Windows)."""
    return [entry for entry in toc if not is_windows_ucrt(entry[0])]


def verify_files(actual, records):
    ucrt = sorted(n for n in actual if is_windows_ucrt(n))
    if ucrt:
        raise ValueError('UCRT de Windows embarquée, composant du système à exclure du moteur : ' + ', '.join(ucrt))
    if set(actual) != set(records):
        raise ValueError('Bibliothèque absente de l’inventaire ou du paquet : ' +
                         ', '.join(sorted(set(actual) ^ set(records))))
    for name, digest in actual.items():
        record = records[name]
        if digest != record.get('sha256'):
            raise ValueError('Bibliothèque modifiée : ' + name)
        if not known_license(record.get('license')) or not record.get('origin'):
            raise ValueError('Bibliothèque sans licence/origine connue : ' + name)


def run(args):
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode:
        raise ValueError('Rapprochement impossible : ' + args[0])
    return proc.stdout.strip()


def dpkg_identity(path):
    # dpkg peut enregistrer /lib alors que realpath renvoie /usr/lib (usrmerge).
    candidates = [str(path), str(path.resolve())]
    candidates += [s.removeprefix('/usr') for s in list(candidates) if s.startswith('/usr/lib/')]
    for candidate in dict.fromkeys(candidates):
        try:
            owner = run(['dpkg-query', '-S', candidate]).splitlines()[0].rsplit(': ', 1)[0]
            data = run(['dpkg-query', '-W', '-f=${Package}\t${Version}\t${source:Package}\t${source:Version}', owner])
            fields = data.split('\t')
            if len(fields) == 4:
                return tuple(fields)
        except ValueError:
            pass
    raise ValueError('Bibliothèque sans paquet de distribution : ' + path.name)


def match_system(path, digest, catalog, platform):
    cpython = cpython_components.identify(digest, platform, catalog['cpython'])
    if cpython:
        return cpython
    rows = [r for r in reviewed_libraries(catalog)
            if r['sha256'] == digest and r['platform'] == platform]
    if not rows:
        raise ValueError('Bibliothèque système hors catalogue : ' + path.name + ' SHA-256 ' + digest)
    row = rows[0]
    if platform not in {'Linux', 'macOS', 'Windows'}:
        raise ValueError('Plateforme système sans preuve : ' + platform)
    if row['package'] != 'CPython' and platform == 'Linux':
        identity = dpkg_identity(path)
        if identity != (row['package'], row['version'], row['source_package'], row['source_version']):
            raise ValueError('Version du paquet différente du catalogue : ' + path.name)
    return {'origin': 'system:' + row['package'] + '@' + row['version'], 'license': row['license'],
            'source_package': row['source_package'], 'source_version': row['source_version'],
            'source_required': row['source_required'], 'catalog_sha256': row['sha256']}


def record_analysis(entries, root=ROOT):
    """Appelé par le spec APRÈS Analysis, avant les transformations de PyInstaller."""
    origins = {}
    for name, source, kind in entries:
        path = Path(source)
        if kind == 'SYMLINK' or not path.is_file():
            continue
        with path.open('rb') as f:
            if not native(f.read(4)):
                continue
        record = {'path': str(path.resolve()), 'sha256': file_sha(path)}
        if name in origins and origins[name] != record:
            raise ValueError('Origine native ambiguë : ' + name)
        origins[name] = record
    target = root / ANALYSIS
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(origins, indent=2) + '\n', encoding='utf-8')


def distribution_files():
    result = {}
    for dist in importlib.metadata.distributions():
        name = re.sub(r'[-_.]+', '-', dist.metadata['Name']).lower()
        for file in dist.files or []:
            path = Path(dist.locate_file(file)).resolve()
            if file.hash and file.hash.mode == 'sha256':
                digest = base64.urlsafe_b64decode(file.hash.value + '=' * (-len(file.hash.value) % 4)).hex()
                result[path] = (name, dist.version, digest)
    return result


def classify(source, catalog, packages, installed, platform):
    path = Path(source['path'])
    if file_sha(path) != source['sha256']:
        raise ValueError('Origine modifiée après Analysis : ' + path.name)
    cpython = cpython_components.identify(source['sha256'], platform, catalog['cpython'])
    if cpython:
        return cpython
    owned = installed.get(path.resolve())
    if owned:
        name, version, digest = owned
        if digest != source['sha256']:
            raise ValueError('Bibliothèque différente du RECORD : ' + name)
        key = f'python:{name}@{version}'
        # Les roues CPU sont verrouillées séparément du sdist torch.
        candidates = [r for r in packages if r['id'] == key or r['id'].startswith(key + '/')]
        if not candidates and name == 'torch' and version.endswith('+cpu'):
            key = f'python:torch@{version.removesuffix("+cpu")}'
            candidates = [r for r in packages if r['id'].startswith(key + '/wheel-')]
        if not candidates or any(not known_license(r.get('license')) for r in candidates):
            raise ValueError('Paquet natif hors verrou/licence : ' + key)
        return {'origin': key, 'license': ' ; '.join(sorted({r['license'] for r in candidates})),
                'record_sha256': digest}
    # Un nom de module, un suffixe ABI et une version ne prouvent pas la composition.
    # Seuls les octets rapprochés ci-dessus autorisent l'attribution CPython.
    stdlib = Path(sysconfig.get_path('stdlib')).resolve()
    cpython = next(r for r in catalog['libraries'] if r['package'] == 'CPython')
    runtime_version = '.'.join(map(str, sys.version_info[:3]))
    relative = path.resolve().relative_to(stdlib).as_posix() if path.resolve().is_relative_to(stdlib) else ''
    extension_names = {name + suffix for name in sys.stdlib_module_names
                       for suffix in importlib.machinery.EXTENSION_SUFFIXES}
    if (relative.startswith('lib-dynload/') and '/' not in relative.removeprefix('lib-dynload/')
            and Path(relative).name in extension_names and runtime_version == cpython['version']):
        raise ValueError('Extension CPython hors catalogue de composition : ' + path.name)
    return match_system(path, source['sha256'], catalog, platform)


def onefile(executable):
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(executable))
    result = {}
    for name, entry in archive.toc.items():
        raw = archive.extract(name)
        if raw and native(raw[:4]):
            result[name] = sha(raw)
    if not result:
        raise ValueError('Aucun binaire dans le moteur onefile')
    return result


def build_inventory(platform, root=ROOT):
    catalog = load_catalog(root)
    cpython_components.require_notices(root, catalog['cpython'])
    origins = json.loads((root / ANALYSIS).read_text(encoding='utf-8'))
    packages = json.loads((root / 'licenses/inventory.json').read_text(encoding='utf-8'))['packages']
    installed = distribution_files()
    base = root / 'src/frontend/src-tauri/binaries'
    if platform == 'Linux':
        actual = scan_tree(base / 'backend-libs')
    else:
        candidates = [p for p in base.glob('backend-*') if p.is_file()]
        if len(candidates) != 1:
            raise ValueError('Un unique moteur est requis')
        actual = onefile(candidates[0])
    if not actual:
        raise ValueError('Aucun fichier natif à inventorier')
    records = {}
    failures = []
    by_source_hash = {}
    for source in origins.values():
        by_source_hash.setdefault(source['sha256'], source)
    for name, digest in actual.items():
        if platform == 'Linux' and name == 'backend':
            records[name] = {'sha256': digest, 'origin': 'THERESE/PyInstaller bootloader',
                             'license': 'GPL-2.0-or-later WITH Bootloader-exception'}
            continue
        key = name.removeprefix('_internal/')
        source = origins.get(key) or by_source_hash.get(digest)
        try:
            if is_windows_ucrt(name):
                raise ValueError('UCRT de Windows embarquée, composant du système à exclure du moteur')
            if source is None:
                raise ValueError('Binaire sans origine Analysis : ' + name)
            record = classify(source, catalog, packages, installed, platform)
            if platform == 'Linux' and digest != source['sha256']:
                raise ValueError('Octets Linux transformés après Analysis : ' + name)
            records[name] = {'sha256': digest, 'source_sha256': source['sha256'], **record}
        except ValueError as exc:
            failures.append(name + ' : ' + str(exc))
            records[name] = {'sha256': digest, 'license': 'UNKNOWN', 'origin': 'à rapprocher'}
            if platform == 'Linux' and source:
                try:
                    records[name]['candidate_dpkg'] = dpkg_identity(Path(source['path']))
                except ValueError:
                    pass
    if failures:
        draft = root / '.work-release/system-libraries-unreviewed.json'
        draft.write_text(json.dumps({'platform': platform, 'files': records, 'errors': failures},
                                    ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        raise ValueError('Inventaire incomplet, release refusée (system-libraries-unreviewed.json) :\n' +
                         '\n'.join(failures))
    verify_files(actual, records)
    manifest = {'schema': 1, 'platform': platform, 'catalog_sha256': file_sha(root / CATALOG),
                'cpython_catalog_sha256': file_sha(root / cpython_components.CATALOG),
                'notices_sha256': file_sha(root / 'THIRD_PARTY_LICENSES'), 'files': records}
    (root / BUILD).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(records)} fichiers natifs inventoriés ; {sum(r["origin"].startswith("system:") for r in records.values())} fichiers système.')
    return manifest


def load_build(root=ROOT):
    manifest = json.loads((root / BUILD).read_text(encoding='utf-8'))
    catalog = load_catalog(root)
    cpython_components.require_notices(root, catalog['cpython'])
    if (manifest.get('schema') != 1 or manifest.get('catalog_sha256') != file_sha(root / CATALOG)
            or manifest.get('cpython_catalog_sha256') != file_sha(root / cpython_components.CATALOG)
            or manifest.get('notices_sha256') != file_sha(root / 'THIRD_PARTY_LICENSES')):
        raise ValueError('Inventaire du build périmé')
    verify_files({n: r['sha256'] for n, r in manifest['files'].items()}, manifest['files'])
    for record in manifest['files'].values():
        cpython_components.verify_record(record, manifest['platform'], catalog['cpython'])
        if record['origin'].startswith('system:'):
            row = next((r for r in reviewed_libraries(catalog)
                        if r['sha256'] == record.get('catalog_sha256') and
                        r['platform'] == manifest['platform']), None)
            if (row is None or record['license'] != row['license'] or
                    record.get('source_required') != row['source_required'] or
                    record.get('source_package') != row['source_package'] or
                    record.get('source_version') != row['source_version'] or
                    record['origin'] != 'system:' + row['package'] + '@' + row['version'] or
                    (manifest['platform'] == 'Linux' and record['sha256'] != row['sha256'])):
                raise ValueError('Entrée système différente du catalogue')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['check', 'inventory', 'assemble-sources'])
    parser.add_argument('folder', type=Path, nargs='?')
    parser.add_argument('--platform', choices=['Linux', 'macOS', 'Windows'])
    parser.add_argument('--cache', type=Path)
    args = parser.parse_args()
    if args.command == 'inventory':
        if not args.platform:
            parser.error('--platform requis')
        build_inventory(args.platform)
    elif args.command == 'assemble-sources':
        if not args.folder:
            parser.error('dossier requis')
        count, size = assemble_sources(args.folder, cache=args.cache)
        print(f'{count} ressources source système ; {size} octets vérifiés')
    else:
        data = load_catalog()
        cpython_components.require_notices(ROOT, data['cpython'])
        print(f'{len(data["libraries"])} bibliothèques système Linux ; '
              f'{len(data["macos_libraries"])} macOS ; {len(data["windows_libraries"])} Windows ; '
              f'{len(data["sources"])} ressources source')
        print(f'{len(data["cpython"]["files"])} fichiers CPython Linux ; '
              f'{len(data["cpython"]["macos_files"])} macOS ; '
              f'{len(data["cpython"]["windows_files"])} Windows')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
