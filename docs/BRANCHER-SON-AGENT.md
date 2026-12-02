# Brancher son agent à THÉRÈSE

Cette notice relie THÉRÈSE Bot sur Hermes au profil de THÉRÈSE ouvert sur le même ordinateur. Le pilote commence avec une fiche fictive et une note datée. Hermes cherche la fiche et prépare la proposition. Tu la relis dans la salle avant que le guichet l’enregistre dans THÉRÈSE.

## Préparer le Bot

Utilise le Bot avec le raccord Hermes du commit `44822d0` et Hermes `v0.23.5` (commit `a428f5344f77`). Le pilote texte utilise le profil Hermes dédié et les huit outils métier du Bot. Installe Hermes depuis les sources au tag indiqué avec les extras `telegram` et `mcp`. Le parcours vocal du Bot demande aussi un modèle Ollama local et les poids Whisper locaux. Active le mode local d’Ollama avant de charger des données métier. [Version Hermes](https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.5) · [Installation d’Hermes](https://hermes-agent.nousresearch.com/docs/getting-started/installation) · [Mode local d’Ollama](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

Sous Linux, dans le dossier du Bot qui contient `install.sh`, copie `reglages/therese.exemple.toml` et renseigne-le avec des données fictives pour ce premier essai. Utilise le Python de ton environnement Hermes. Si le Bot est déjà installé, conserve son fichier de réglages et mets à jour son profil dédié. Le plan à blanc affiche les opérations prévues avant l’installation.

```bash
./install.sh --reglages /chemin/vers/mes-reglages.toml --hermes-python /chemin/vers/hermes/bin/python --a-blanc
./install.sh --reglages /chemin/vers/mes-reglages.toml --hermes-python /chemin/vers/hermes/bin/python
~/.local/bin/therese-hermes verifier
```

La commande de vérification doit valider les huit outils `mcp__therese__…`. Elle valide leur enregistrement dans Hermes. La recherche d’une fiche à l’étape suivante vérifie la connexion à THÉRÈSE. Garde le profil Hermes limité au jeu d’outils métier du Bot. Pour un déploiement avec des données métier, isole les droits de la salle et du guichet du compte qui exécute l’agent. Les permissions de fichier du pilote protègent des autres comptes locaux.

## Accorder les accès depuis THÉRÈSE

1. Ouvre THÉRÈSE et enregistre ton profil. Va dans **Paramètres > Sécurité et confidentialité > THÉRÈSE Bot > Gérer l’accès du Bot**.
2. Coche **Consulter les fiches du carnet général** et **Créer des notes datées sur les fiches**, puis **Séparer les jetons de lecture et d’écriture pour Hermes**. Clique sur **Autoriser les accès sélectionnés**. Si un accès à jeton unique est déjà actif, révoque-le avant de créer la paire.
3. Enregistre le **Jeton de lecture** dans `~/.config/therese-bot/pont-lecture.cle` et le **Jeton d’écriture** dans `~/.config/therese-bot/pont-ecriture.cle`, dans la maison du compte qui utilise le Bot. Les fichiers sont ordinaires, appartiennent à ce compte et ont les permissions `600`. Le processus d’outils lit le premier. Le guichet utilise le second après décision signée. Garde les jetons hors du chat, des instructions du modèle et du fichier de configuration d’Hermes.
4. Clique sur **Masquer les jetons** quand tu as fini. Garde THÉRÈSE ouverte. Le Bot utilise la connexion directe sur la boucle locale de cette machine.

Pour la saisie dans le terminal du compte du Bot, cette commande demande une valeur à la fois et masque ce que tu colles. Elle crée les fichiers avec les droits requis et remplace les anciennes valeurs lors d’un renouvellement.

```bash
python3 - <<'PY'
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

dossier = Path.home() / ".config" / "therese-bot"
dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
for nom, libelle in (("lecture", "lecture"), ("ecriture", "écriture")):
    with NamedTemporaryFile(dir=dossier, prefix=".pont-", delete=False,
                            mode="w", encoding="ascii") as fichier:
        fichier.write(getpass(f"Jeton de {libelle} : ").strip() + "\n")
    Path(fichier.name).replace(dossier / f"pont-{nom}.cle")
PY
```

## Vérifier la connexion de bout en bout

Pour un essai texte, installe `llama-server` et renseigne le chemin des poids GGUF de Qwen 3.5 2B. Le pilote a utilisé les poids texte distribués avec le modèle Ollama `qwen3.5:2b`. Laisse le serveur tourner dans un premier terminal. Il écoute sur la boucle locale et annonce un contexte de 65 536 jetons. Cette version d’Hermes demande au moins 64 000 jetons pour les outils. [Modèle `qwen3.5:2b`](https://ollama.com/library/qwen3.5:2b) · [Fichiers GGUF disponibles](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF) · [Serveur llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

```bash
llama-server --host 127.0.0.1 --port 8080 \
  --model /chemin/vers/qwen3.5-2b.gguf --alias qwen3.5:2b \
  --ctx-size 65536 --parallel 1 --jinja --reasoning-budget 0 \
  --cache-type-k q4_0 --cache-type-v q4_0 --flash-attn on
```

Dans un second terminal, sélectionne le profil dédié et donne au petit modèle un accès direct aux huit outils du Bot. `OPENAI_BASE_URL` indique l’adresse du modèle local dès le démarrage, y compris lors de la toute première utilisation du profil. La valeur `local` est une clé factice pour le serveur de l’exemple. Si tu as déjà un serveur de modèles compatible, utilise son adresse locale sous `/v1` et le nom qu’il publie. Le modèle doit prendre en charge les appels d’outils et servir le contexte requis. [Hermes avec un serveur local](https://hermes-agent.nousresearch.com/docs/guides/local-ollama-setup)

```bash
export HERMES_HOME="$HOME/.local/share/therese-bot/hermes"
/chemin/vers/hermes/bin/hermes config set tools.tool_search.enabled off
OPENAI_BASE_URL=http://127.0.0.1:8080/v1 /chemin/vers/hermes/bin/hermes chat \
  --provider custom --base-url http://127.0.0.1:8080/v1 --api-key local \
  --model qwen3.5:2b --toolsets mcp-therese --reasoning none
```

1. Dans THÉRÈSE, crée une fiche fictive **Camille Exemple** dans le carnet général. Demande à Hermes « Appelle `mcp__therese__chercher_contact` pour Camille Exemple et donne-moi le nom et l’identifiant retournés ». Vérifie le nom et la société si plusieurs fiches apparaissent.
2. Dans un deuxième message, demande à Hermes d’utiliser `mcp__therese__proposer_note` avec l’identifiant confirmé, la date de la visite, le titre, le texte et la prochaine étape. Hermes prépare la proposition dans la salle. Pour ouvrir la salle d’un pilote fraîchement installé, pose le mot de passe dans le terminal avec `~/.local/bin/therese salle mot-de-passe`, puis démarre la salle avec `~/.local/bin/therese salle servir`. Ouvre l’adresse locale annoncée et contrôle la fiche, la date, le texte et les prochaines étapes. Avant ton accord, la note est encore en attente.
3. Donne ton accord dans la salle. Pour traiter la proposition approuvée, relève son identifiant avec `~/.local/bin/therese gestes lister`, puis lance `~/.local/bin/therese guichet ecrire-dans-therese IDENTIFIANT_DU_GESTE`. Le guichet affiche le reçu, et la note apparaît dans la chronologie de la fiche dans THÉRÈSE. Les prochaines étapes restent du texte dans la note. Une tâche éventuelle fait l’objet d’une proposition distincte.
4. Pour essayer l’agenda en cache, la préparation d’un brouillon ou les tâches, ajoute les portées correspondantes depuis le panneau. Le choix de l’agenda demande de sélectionner les calendriers à partager. Les brouillons préparés se relisent dans Mémoire et leur envoi se fait dans l’application après ta validation.

Si THÉRÈSE est fermée, rouvre-la avant de reprendre une proposition. Si le guichet annonce un reçu incertain, cherche le geste sur la fiche dans THÉRÈSE avant de formuler une nouvelle demande. En cas de perte d’un jeton, **Renouveler les jetons** remplace les deux valeurs et conserve l’identité de l’accès pour reconnaître les gestes déjà reçus. **Révoquer l’accès** coupe les deux. Après restauration d’une sauvegarde, recrée un accès si THÉRÈSE le demande. Avant un retour à une version à jeton unique, révoque la paire depuis la 0.88.
