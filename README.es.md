# Herdr Worktree Orchestrator

Una skill reutilizable para coordinar trabajo de programación en paralelo entre varios worktrees de Git con Herdr TUI, Codex CLI, Claude Code o una combinación de ambos. Ayuda al agente principal a planificar tareas independientes, avanzar la implementación y el QA en paralelo, conectar worktrees existentes e integrar los resultados de forma segura.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Qué incluye

- `SKILL.md`: un flujo práctico para planificar, asignar, supervisar e integrar el trabajo de agentes en paralelo.
- `references/`: guías de Herdr CLI, capacidad de worktrees, QA y supervisión de grupos, configuración de Codex y Claude, seguridad de Git e instalación en proyectos.
- `scripts/install_project.py`: copia la skill en un proyecto Git para Codex, Claude o ambos.
- `scripts/update_skill.py`: comprueba versiones estables, muestra las notas de publicación y pide aprobación antes de actualizar con Skills CLI; conserva una copia de seguridad.
- `scripts/repo_probe.py`: inspección de solo lectura del repositorio y de las herramientas locales para agentes.
- `scripts/state_board.py`: tablero local opcional para el estado de las tareas.

El flujo admite hasta 50 worktrees asignados simultáneamente por repositorio, sujeto a los límites del proyecto y del equipo. Un worktree no es una barrera de seguridad.

## Requisitos

- Git y Python 3 para los scripts auxiliares. Solo usan la biblioteca estándar de Python.
- Herdr TUI para controlar los espacios de trabajo y agentes de Herdr.
- Codex CLI, Claude Code CLI o ambos, según los agentes que quieras ejecutar.

Los comandos de control de Herdr deben ejecutarse dentro de un panel de Herdr TUI con `HERDR_ENV=1`. La skill no instala Herdr ni inicia sesiones de agentes.

## Instalar en un proyecto

Clona este repositorio y ejecuta el instalador indicando con `--repo` el proyecto donde quieres usar la skill. Ejecútalo desde un clon local de confianza; no descargues el archivo de instalación de un paquete de lanzamiento para ejecutarlo directamente.

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

De forma predeterminada, el instalador copia la skill en `.agents/skills/` (Codex) y `.claude/skills/` (Claude Code). Usa `--agents codex` o `--agents claude` para elegir solo uno. Añade `--link-instructions` para agregar la directiva breve opcional a `AGENTS.md` e importar ese archivo desde `CLAUDE.md`, conservando el contenido existente. Usa `--dry-run` para previsualizar los cambios.

Después de instalarla, inicia una sesión nueva de Codex o Claude si hace falta y pide al agente que use `herdr-worktree-orchestrator` para la tarea. Para usar los controles de Herdr, inicia el agente desde un panel de Herdr TUI.

## Comprobar y aprobar una actualización

Al usar la skill, comprueba GitHub como máximo una vez cada 24 horas. Muestra la versión instalada (o `unrecorded`), la última versión estable y sus notas; la comprobación no modifica archivos. Para comprobar manualmente:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

Después de revisar los cambios, aprueba la versión exacta que quieres instalar:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version 0.0.4
```

Tras la aprobación, el actualizador guarda una copia de seguridad de las carpetas existentes en los metadatos de Git y utiliza [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) para instalar la etiqueta aprobada. No ejecuta `install_project.py` descargado desde el archivo de lanzamiento. Usa `--scope global` para instalaciones de usuario, `--agents codex` o `--agents claude` para actualizar un solo CLI y `--force-check` para omitir la espera de 24 horas. Si la última versión cambia antes de la aprobación, se detiene y solicita una aprobación nueva. Si Skills CLI falla, restaura las carpetas anteriores y conserva la copia de seguridad.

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
