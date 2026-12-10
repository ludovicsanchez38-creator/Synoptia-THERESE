# -*- mode: python ; coding: utf-8 -*-
"""
THÉRÈSE v2 - PyInstaller Spec
Produit un exécutable unique pour le sidecar Tauri.
"""

import importlib.util
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

# Répertoire du backend
backend_dir = os.path.dirname(os.path.abspath(SPEC))

# Hidden imports nécessaires au runtime
hidden_imports = [
    # Serveur ASGI
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    # FastAPI / Pydantic / SQLModel
    "pydantic",
    "pydantic_settings",
    "sqlmodel",
    "sqlalchemy",
    "sqlalchemy.dialects.sqlite",
    "aiosqlite",
    "sqlcipher3",  # US-014 : chiffrement SQLCipher de therese.db
    # HTTP / API clients
    "httpx",
    "anthropic",
    "openai",
    # Qdrant
    "qdrant_client",
    # Embeddings (sentence-transformers + torch + sklearn/scipy)
    "sentence_transformers",
    "torch",
    "numpy",
    "einops",
    "sklearn",
    "scipy",
    # Sécurité
    "cryptography",
    "keyring",
    "keyring.backends",
    "keyring.backends.macOS",
    # Rate limiting
    "slowapi",
    # Multipart
    "multipart",
    "python_multipart",
    # Office
    "docx",
    "pptx",
    "openpyxl",
    # Images & PDF
    "PIL",
    "reportlab",
    "pypdf",
    # Web scraping
    "bs4",
    # Async
    "greenlet",
    # Google APIs
    "google.auth",
    "google.oauth2",
    "google_auth_oauthlib",
    "googleapiclient",
    # Email / Calendar
    "imap_tools",
    "aiosmtplib",
    "caldav",
    "icalendar",
    # YAML
    "yaml",
    # Alembic
    "alembic",
    "alembic.config",
    "alembic.command",
    # App modules
    *collect_submodules("app"),
]

# Data files à inclure dans le bundle
datas = [
    (os.path.join(backend_dir, "alembic"), "alembic"),
    (os.path.join(backend_dir, "alembic.ini"), "."),
    # v0.5 : configs agents IA (SOUL.md + agent.json)
    (os.path.join(backend_dir, "app", "agents"), os.path.join("app", "agents")),
    # v0.12 : bibliotheque de prompts
    (os.path.join(backend_dir, "app", "data"), os.path.join("app", "data")),
]

# Collecter les data files des bibliothèques qui en ont besoin
datas += collect_data_files("sentence_transformers")
datas += collect_data_files("qdrant_client")
datas += collect_data_files("certifi")
# BUG-024 : templates DOCX/PPTX nécessaires au runtime
datas += collect_data_files("docx")
datas += collect_data_files("pptx")
# NOTE BUG-035 : les templates sont bien collectés, mais python-docx/pptx les
# résolvent via __file__ + '..' (ex: docx/parts/../templates/default-footer.xml).
# Or PyInstaller met les modules dans PYZ, donc docx/parts/ n'existe pas sur disque.
# Le runtime hook runtime_hook_templates.py crée ces répertoires vides au démarrage.
# B-948 (23/09/2026) : sauf quand le bundle est en lecture seule (paquet .deb
# sous /usr/lib), où le hook échoue en silence depuis BUG-052 et où la
# génération DOCX tombait sur FileNotFoundError. On embarque donc un témoin dans
# chacun de ces répertoires : ils existent dans tout bundle.
_mod_rep = importlib.util.spec_from_file_location(
    "repertoires_bundle", os.path.join(backend_dir, "repertoires_bundle.py")
)
_repertoires_bundle = importlib.util.module_from_spec(_mod_rep)
_mod_rep.loader.exec_module(_repertoires_bundle)
datas += _repertoires_bundle.datas_repertoires_requis()

# Voix locale souveraine (0.27) : STT faster-whisper (ctranslate2 natif) +
# TTS Piper (onnxruntime + données espeak-ng). Embarquées UNIQUEMENT si le
# groupe optionnel voice-local est installé dans l'env de build (release.yml
# fait `uv sync --extra voice-local`) - un build local sans l'extra reste
# possible et produit simplement une app sans la voix locale.
binaries = []
_VOICE_PKGS = ("faster_whisper", "ctranslate2", "piper", "onnxruntime")
if all(importlib.util.find_spec(p) for p in _VOICE_PKGS):
    for _pkg in _VOICE_PKGS:
        _datas, _binaries, _hidden = collect_all(_pkg)
        datas += _datas
        binaries += _binaries
        hidden_imports += _hidden
    print("backend.spec : voix locale EMBARQUEE (faster-whisper + piper)")
else:
    print("backend.spec : voix locale absente de l'env de build, non embarquee")

if importlib.util.find_spec("onnx_asr"):
    _datas, _binaries, _hidden = collect_all("onnx_asr")
    datas += _datas
    binaries += _binaries
    hidden_imports += _hidden

# Runtime VC++ (msvcp140*, vcomp140) : le dossier de redistribution officiel de
# Visual Studio passe en tête du PATH, sinon PyInstaller le prenait au hasard du
# PATH du runner (JDK, ImageMagick ; relevé du 06/11/2026). Vérifié après Analysis.
_vc_redist = []
if sys.platform == "win32":
    _runtime_spec = importlib.util.spec_from_file_location(
        "windows_runtime", os.path.normpath(os.path.join(backend_dir, "../../scripts/windows_runtime.py"))
    )
    _windows_runtime = importlib.util.module_from_spec(_runtime_spec)
    _runtime_spec.loader.exec_module(_windows_runtime)
    _vc_redist = _windows_runtime.redist_dirs()
    # Python d'abord : vcruntime140*.dll reste celui de python.org (couvert par sa notice).
    os.environ["PATH"] = os.pathsep.join([sys.base_prefix, *map(str, _vc_redist), os.environ.get("PATH", "")])
    print("backend.spec : runtime VC++ depuis " + ", ".join(map(str, _vc_redist)))

a = Analysis(
    [os.path.join(backend_dir, "main.py")],
    pathex=[backend_dir],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[os.path.join(backend_dir, "runtime_hook_templates.py")],
    excludes=[
        "tkinter",
        "matplotlib",
        "IPython",
        "jupyter",
        "notebook",
        "pytest",
        "mypy",
        "ruff",
        # NOTE : NE PAS exclure les sous-modules torch (torch.cuda, torch.distributed, etc.)
        # torch les importe à l'init et PyInstaller crash si ils manquent
        "triton",
        "caffe2",
    ],
    noarchive=False,
    cipher=block_cipher,
)

# Enregistrer la provenance avant strip/signature/compression, y compris les
# bibliothèques rangées parmi les données. La garde inspecte ensuite les octets.
# system_libraries importe cpython_components, son voisin de scripts/ : le
# dossier doit être importable (l'Analysis est déjà faite, rien n'est collecté).
_scripts_dir = os.path.normpath(os.path.join(backend_dir, "../../scripts"))
if _scripts_dir not in sys.path:
    sys.path.insert(0, _scripts_dir)
_system_spec = importlib.util.spec_from_file_location(
    "system_libraries", os.path.join(_scripts_dir, "system_libraries.py")
)
_system_module = importlib.util.module_from_spec(_system_spec)
_system_spec.loader.exec_module(_system_module)
# UCRT (api-ms-win-*, ucrtbase) : composant de Windows 10+, jamais embarquée.
# PyInstaller la ramassait dans le dossier du JDK du runner (relevé du 06/11/2026).
if sys.platform == "win32":
    a.binaries = _system_module.without_windows_ucrt(a.binaries)
    _windows_runtime.check_sources(a.binaries, [sys.base_prefix, *_vc_redist])
_system_module.record_analysis([*a.binaries, *a.datas])

pyz = PYZ(a.pure, cipher=block_cipher)

if sys.platform == "linux":
    # Mode onedir pour Linux : les .so OpenBLAS/scipy restent sur disque,
    # pas d'extraction en /tmp, pas d'erreur ELF page-alignment.
    # BUG-044 : libscipy_openblas64_.so non aligné en mémoire avec --onefile.
    exe = EXE(
        pyz,
        a.scripts,
        [],             # binaries et datas vont dans COLLECT, pas dans EXE
        exclude_binaries=True,
        name="backend",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,    # strip peut corrompre certains .so ELF sur Linux
        upx=False,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="backend",
    )
else:
    # Mode onefile pour macOS et Windows (comportement actuel)
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="backend",
        debug=False,
        bootloader_ignore_signals=False,
        strip=sys.platform != "win32",  # strip corrompt les DLL Windows
        upx=False,                      # UPX corrompt python3xx.dll et vcruntime140.dll sur Windows
        upx_exclude=[],
        runtime_tmpdir=None,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        # PyInstaller signe chaque bibliothèque après réécriture de ses chemins,
        # AVANT son insertion dans le onefile (impossible à faire après coup).
        codesign_identity=os.environ.get("MACOS_SIGNING_IDENTITY", "-") if sys.platform == "darwin" else None,
        entitlements_file=os.path.join(backend_dir, "../frontend/src-tauri/Entitlements.plist") if sys.platform == "darwin" else None,
    )
