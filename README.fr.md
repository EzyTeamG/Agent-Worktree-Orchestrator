# Herdr Worktree Orchestrator

Une compétence réutilisable pour coordonner des tâches de programmation en parallèle dans plusieurs worktrees Git avec Herdr TUI, Codex CLI, Claude Code ou une combinaison de ces outils. Elle aide l’agent principal à planifier des tâches indépendantes, à faire avancer l’implémentation et l’assurance qualité en parallèle, à rattacher des worktrees existants et à intégrer les résultats en toute sécurité.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Contenu

- `SKILL.md` : une méthode pratique pour planifier, répartir, superviser et intégrer le travail d’agents en parallèle.
- `references/` : des guides sur Herdr CLI, la capacité des worktrees, l’assurance qualité et la supervision des groupes, la configuration de Codex et Claude, la sécurité Git et l’installation dans un projet.
- `scripts/install_project.py` : copie la compétence dans un projet Git pour Codex, Claude ou les deux.
- `scripts/update_skill.py` : télécharge la dernière version stable sur GitHub, met à jour la compétence et mémorise les vérifications pendant 24 heures.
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

## Mettre à jour depuis la dernière version stable

Lancez le programme de mise à jour avec un accès Internet et indiquez avec `--repo` le projet Git où la compétence est installée :

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project
```

Le programme récupère la dernière version publiée sur GitHub qui n’est pas une préversion, puis l’installe pour les deux interfaces d’agent. Les dossiers existants sont conservés sous forme de sauvegardes horodatées. Il enregistre l’heure de la dernière vérification réussie et la version dans les métadonnées Git ; si la version installée correspond, il ignore les vérifications GitHub pendant 24 heures. Utilisez `--force-check` pour vérifier immédiatement. Utilisez `--agents codex` ou `--agents claude` pour n’en mettre à jour qu’une, `--link-instructions` pour ajouter les liens facultatifs aux consignes ou `--dry-run` pour prévisualiser les changements. En l’absence de version stable, le programme s’arrête sans modifier le projet ni enregistrer une vérification réussie.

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
