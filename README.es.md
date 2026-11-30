# Herdr Worktree Orchestrator

Una skill reutilizable para coordinar trabajo de programación en paralelo entre varios worktrees de Git con Herdr TUI, Codex CLI, Claude Code o una combinación de ambos. Ayuda al agente principal a planificar tareas independientes, avanzar la implementación y el QA en paralelo, conectar worktrees existentes e integrar los resultados de forma segura.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Qué incluye

- `SKILL.md`: un flujo práctico para planificar, asignar, supervisar e integrar el trabajo de agentes en paralelo.
- `references/`: guías de Herdr CLI, capacidad de worktrees, QA y supervisión de grupos, configuración de Codex y Claude, seguridad de Git e instalación en proyectos.
- `scripts/install_project.py`: copia la skill en un proyecto Git para Codex, Claude o ambos.
- `scripts/update_skill.py`: descarga la última versión estable de GitHub, actualiza la instalación y registra las comprobaciones durante 24 horas.
- `scripts/repo_probe.py`: inspección de solo lectura del repositorio y de las herramientas locales para agentes.
- `scripts/state_board.py`: tablero local opcional para el estado de las tareas.

El flujo admite hasta 50 worktrees asignados simultáneamente por repositorio, sujeto a los límites del proyecto y del equipo. Un worktree no es una barrera de seguridad.

## Requisitos

- Git y Python 3 para los scripts auxiliares. Solo usan la biblioteca estándar de Python.
- Herdr TUI para controlar los espacios de trabajo y agentes de Herdr.
- Codex CLI, Claude Code CLI o ambos, según los agentes que quieras ejecutar.

Los comandos de control de Herdr deben ejecutarse dentro de un panel de Herdr TUI con `HERDR_ENV=1`. La skill no instala Herdr ni inicia sesiones de agentes.

## Instalar en un proyecto

Clona este repositorio y ejecuta el instalador indicando con `--repo` el proyecto donde quieres usar la skill:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

De forma predeterminada, el instalador copia la skill en `.agents/skills/` (Codex) y `.claude/skills/` (Claude Code). Usa `--agents codex` o `--agents claude` para elegir solo uno. Añade `--link-instructions` para agregar la directiva breve opcional a `AGENTS.md` e importar ese archivo desde `CLAUDE.md`, conservando el contenido existente. Usa `--dry-run` para previsualizar los cambios.

Después de instalarla, inicia una sesión nueva de Codex o Claude si hace falta y pide al agente que use `herdr-worktree-orchestrator` para la tarea. Para usar los controles de Herdr, inicia el agente desde un panel de Herdr TUI.

## Actualizar desde la última versión estable

Ejecuta el actualizador con acceso a Internet e indica con `--repo` el proyecto Git donde está instalada la skill:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project
```

El actualizador descarga la última versión publicada de GitHub que no sea una versión preliminar y la instala para ambos CLI de agentes. Las carpetas existentes se conservan como copias de seguridad con marca de tiempo. Guarda en los metadatos de Git la hora de la última comprobación correcta y la versión; si la instalación coincide con esa versión, omite las consultas a GitHub durante 24 horas. Usa `--force-check` para comprobar de nuevo de inmediato. Usa `--agents codex` o `--agents claude` para actualizar uno, `--link-instructions` para añadir los enlaces opcionales a las instrucciones o `--dry-run` para previsualizar los cambios. Si no hay una versión estable publicada, termina sin modificar el proyecto ni registrar una comprobación correcta.

## Estructura del repositorio

```text
SKILL.md                  Flujo principal y reglas de seguridad
references/               Guías detalladas de configuración y operación
scripts/                  Instalador, actualizador de versiones, sondeo y tablero
assets/                   Fragmento de instrucciones reutilizable e icono
agents/openai.yaml        Metadatos de la skill
```

## Licencia

Este proyecto está bajo la Apache License 2.0. Consulta [LICENSE](LICENSE).
