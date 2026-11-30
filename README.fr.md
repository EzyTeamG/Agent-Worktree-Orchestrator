# Herdr Worktree Orchestrator

Une compétence réutilisable pour coordonner des tâches de programmation en parallèle dans plusieurs worktrees Git avec Herdr TUI, Codex CLI, Claude Code ou une combinaison de ces outils. Elle aide l’agent principal à planifier des tâches indépendantes, à faire avancer l’implémentation et l’assurance qualité en parallèle, à rattacher des worktrees existants et à intégrer les résultats en toute sécurité.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Contenu

- `SKILL.md` : une méthode pratique pour planifier, répartir, superviser et intégrer le travail d’agents en parallèle.
- `references/` : des guides sur Herdr CLI, la capacité des worktrees, l’assurance qualité et la supervision des groupes, la configuration de Codex et Claude, la sécurité Git et l’installation dans un projet.
- `scripts/install_project.py` : copie la compétence dans un projet Git pour Codex, Claude ou les deux.
- `scripts/repo_probe.py` : inspecte en lecture seule le dépôt et les outils d’agents installés localement.
- `scripts/state_board.py` : tableau local facultatif de suivi des tâches.

Le processus prend en charge jusqu’à 50 worktrees affectés simultanément par dépôt, dans les limites du projet et des ressources de la machine. Un worktree ne constitue pas une frontière de sécurité.

## Prérequis

- Git et Python 3 pour les scripts auxiliaires. Ils utilisent uniquement la bibliothèque standard de Python.
- Herdr TUI pour contrôler les espaces de travail et les agents Herdr.
- Codex CLI, Claude Code CLI ou les deux, selon les agents à utiliser.

Les commandes de contrôle Herdr doivent être exécutées dans un panneau Herdr TUI avec `HERDR_ENV=1`. Cette compétence n’installe pas Herdr et ne démarre pas de session d’agent.

## Installation dans un projet

Clonez ce dépôt, puis lancez l’installateur en indiquant avec `--repo` le chemin du projet où vous souhaitez utiliser la compétence :

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

Par défaut, l’installateur copie la compétence dans `.agents/skills/` (Codex) et `.claude/skills/` (Claude Code). Utilisez `--agents codex` ou `--agents claude` pour n’en choisir qu’un. Ajoutez `--link-instructions` pour ajouter la courte directive facultative à `AGENTS.md` et importer ce fichier depuis `CLAUDE.md`, tout en conservant le contenu existant. Utilisez `--dry-run` pour prévisualiser les changements.

Après l’installation, démarrez une nouvelle session Codex ou Claude si nécessaire, puis demandez à l’agent d’utiliser `herdr-worktree-orchestrator` pour la tâche. Pour utiliser les commandes Herdr, démarrez l’agent depuis un panneau Herdr TUI.

## Structure du dépôt

```text
SKILL.md                  Processus principal et règles de sécurité
references/               Guides détaillés de configuration et d’utilisation
scripts/                  Installateur, sonde du dépôt et tableau facultatif
assets/                   Extrait d’instructions réutilisable et icône
agents/openai.yaml        Métadonnées de la compétence
```

## Licence

Ce projet est distribué sous licence Apache License 2.0. Consultez [LICENSE](LICENSE).
