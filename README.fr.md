# Agent Worktree Orchestrator

Agent Worktree Orchestrator coordonne Codex CLI, Claude Code ou les deux dans des worktrees Git distincts. Le mode natif fonctionne depuis un terminal standard. Herdr TUI est facultatif. Le projet comprend une compétence réutilisable, un organigramme Product Studio de 53 postes, que chaque projet peut compléter par des spécialistes approuvés par le CTO, et huit compétences départementales.

Par défaut, les agents utilisent le CLI du CTO. Vous pouvez choisir un autre CLI pour une exécution, répartir les tâches entre les deux ou enregistrer dans `awo.toml` les préférences et un recours si le CLI manque. La méthode de travail se choisit séparément. [Préférences des agents et exemples](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Contenu

- `SKILL.md` : une méthode pratique pour planifier, répartir, superviser et intégrer le travail d’agents en parallèle.
- `references/` : des guides sur Herdr CLI, la capacité des worktrees, l’assurance qualité et la supervision des groupes, la configuration de Codex et Claude, la sécurité Git et l’installation dans un projet.
- `scripts/install_project.py` : copie la compétence dans un projet Git pour Codex, Claude ou les deux.
- `scripts/update_skill.py` : vérifie les versions stables, affiche les notes de version et demande l’accord avant toute mise à jour via Skills CLI ; une sauvegarde est conservée.
- `scripts/repo_probe.py` : inspecte en lecture seule le dépôt et les outils d’agents installés localement.
- `scripts/state_board.py` : tableau local facultatif de suivi des tâches.

Le processus prend en charge jusqu’à 50 worktrees affectés simultanément par dépôt, dans les limites du projet et des ressources de la machine. Un worktree ne constitue pas une frontière de sécurité.

## Exécution depuis un terminal

Le mode natif nécessite Linux, Git et Python 3.11 ou une version ultérieure. Installez le CLI de chaque agent utilisé et authentifiez-vous. Depuis un clone local de confiance, exécutez ces commandes dans un environnement virtuel Python :

```bash
python3 -m pip install .
python3 -m awo doctor --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

Consultez le [guide des commandes et de la configuration](references/cli-and-configuration.md) pour préparer le plan de votre projet, puis contrôler la branche candidate et les résultats des tests. Pour Herdr TUI, lancez l’agent principal dans un panneau géré par Herdr et vérifiez l’environnement hérité. [Guide de Herdr](references/herdr-cli.md)

Utilisez `awo memory show --run <run> --task <task>` pour consulter la mission et le compte rendu lors du passage d’une tâche entre Codex et Claude Code. [Mémoire du projet et exemples](references/cli-and-configuration.md#share-project-memory-between-workers)

Vérifiez le contexte et les sources écartées avant le lancement avec `awo memory preview --file plan.json --task <task>`.

[Vérifiez les interfaces partagées](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3) avant d’accepter la version intégrée.

En mode Native, un agent peut lancer `awo outcome completed` dans son répertoire de travail. AWO peut demander une correction du compte rendu sans relancer le développement. [Résultats et récupération](references/cli-and-configuration.md#report-a-worker-outcome)

## Installation dans un projet

AWO figure dans les deux répertoires de compétences. AgentSkill.sh conserve l’URL d’origine de la fiche. [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

Depuis le dossier de votre projet, installez la compétence principale d’AWO avec Skills CLI déjà installé.

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

Skills.sh utilise les données de télémétrie anonymes de Skills CLI pour compter les installations. [Comment Skills.sh compte les installations](https://www.skills.sh/docs/faq)

Pour installer depuis un clone local de confiance ou lier les instructions du projet, lancez d’abord l’installateur avec `--dry-run` afin de vérifier les changements, puis relancez-le sans cette option pour installer. Indiquez le projet cible avec `--repo`. L’installateur utilise Skills CLI s’il est dans PATH ; sinon, il copie les fichiers depuis le clone local. Ajoutez `--use-npx` pour lancer explicitement Skills CLI via npx.

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project
```

Par défaut, l’installateur copie la compétence dans `.agents/skills/` (Codex) et `.claude/skills/` (Claude Code). Utilisez `--agents codex` ou `--agents claude` pour n’en choisir qu’un. Ajoutez `--link-instructions` pour ajouter la courte directive facultative à `AGENTS.md` et importer ce fichier depuis `CLAUDE.md`, tout en conservant le contenu existant. Utilisez `--dry-run` pour prévisualiser les changements.

Après l’installation, démarrez une nouvelle session Codex ou Claude si nécessaire et demandez à l’agent d’utiliser `agent-worktree-orchestrator`.

Pour installer la compétence principale et celles des huit départements pour votre compte, consultez le [guide d’installation du pack Product Studio](references/project-bootstrap.md#install-the-studio-bundle-for-your-user).

## Migrer une installation existante

Si votre compétence utilise encore l’identifiant `herdr-worktree-orchestrator`, suivez le [guide de migration](references/project-bootstrap.md#migrate-from-the-herdr-skill-id) pour passer à l’identifiant actuel en conservant une sauvegarde.

## Vérifier et approuver une mise à jour

Le programme de mise à jour conserve le résultat de la vérification GitHub pendant 24 heures. Il affiche la version installée (ou `unrecorded`), la dernière version stable et ses notes. Utilisez la commande suivante pour effectuer la vérification.

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

Après avoir consulté les changements, approuvez la version exacte à installer :

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version APPROVED_TAG
```

Après approbation, le programme sauvegarde les dossiers existants dans les métadonnées Git. Si Skills CLI est dans PATH, il l’utilise pour installer exactement le tag approuvé ; sinon, il télécharge ce tag depuis GitHub et copie les fichiers avec l’installateur local. Ajoutez `--use-npx` pour lancer explicitement Skills CLI via npx. Le programme n’exécute jamais `install_project.py` téléchargé depuis l’archive. Utilisez `--scope global` pour une installation utilisateur, `--agents codex` ou `--agents claude` pour n’en mettre à jour qu’une, et `--force-check` pour ignorer l’attente de 24 heures. Si la dernière version change avant l’approbation, le programme s’arrête et demande un nouvel accord. En cas d’échec de Skills CLI, il restaure les dossiers précédents et conserve la sauvegarde.

Après une mise à jour approuvée dans un projet, l’outil actualise la section existante gérée par AWO dans `AGENTS.md` et y consigne le tag de la version approuvée. Utilisez `--scope project` pour inclure cette étape.

## Structure du dépôt

```text
SKILL.md                  Processus principal et règles de sécurité
references/               Guides détaillés de configuration et d’utilisation
scripts/                  Installateur, mise à jour des versions, sonde et tableau
assets/                   Extrait d’instructions réutilisable et icône
agents/openai.yaml        Métadonnées de la compétence
```

## Licence

Ce projet est distribué sous licence Apache License 2.0. Consultez [LICENSE](LICENSE).
