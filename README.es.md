# Agent Worktree Orchestrator

Agent Worktree Orchestrator coordina Codex CLI, Claude Code o ambos en worktrees de Git independientes. El ejecutor nativo funciona en un terminal normal. Herdr TUI es opcional. Incluye una skill reutilizable, una plantilla de 53 puestos para Product Studio, ampliable en cada proyecto con especialistas aprobados por el CTO, y ocho skills de departamento.

Los workers heredan por defecto el CLI del CTO. Puedes elegir otro CLI para una ejecución, asignar ambos por tarea o guardar en `awo.toml` las preferencias y un fallback si falta el CLI. El método de trabajo se configura por separado. [Preferencias de workers y ejemplos](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Qué incluye

- `SKILL.md`: un flujo práctico para planificar, asignar, supervisar e integrar el trabajo de agentes en paralelo.
- `references/`: guías de Herdr CLI, capacidad de worktrees, QA y supervisión de grupos, configuración de Codex y Claude, seguridad de Git e instalación en proyectos.
- `scripts/install_project.py`: copia la skill en un proyecto Git para Codex, Claude o ambos.
- `scripts/update_skill.py`: comprueba versiones estables, muestra las notas de publicación y pide aprobación antes de actualizar con Skills CLI; conserva una copia de seguridad.
- `scripts/repo_probe.py`: inspección de solo lectura del repositorio y de las herramientas locales para agentes.
- `scripts/state_board.py`: tablero local opcional para el estado de las tareas.

El flujo admite hasta 50 worktrees asignados simultáneamente por repositorio, sujeto a los límites del proyecto y del equipo. Un worktree no es una barrera de seguridad.

## Ejecutar desde un terminal

Para la ejecución nativa necesitas Linux, Git y Python 3.11 o posterior. Instala el CLI del agente que quieras usar e inicia sesión. Desde un clon local de confianza, ejecuta estos comandos en un entorno virtual de Python:

```bash
python3 -m pip install .
python3 -m awo doctor --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

Consulta la [guía del CLI y la configuración](references/cli-and-configuration.md) para preparar el plan de tu proyecto y revisar la rama candidata y los resultados de las pruebas. Si usas Herdr TUI, empieza en un panel gestionado por Herdr y verifica el entorno heredado. [Guía de Herdr](references/herdr-cli.md)

Usa `awo memory show --run <run> --task <task>` para consultar el encargo y lo que dejó registrado el agente al pasar una tarea entre Codex y Claude Code. [Memoria del proyecto y ejemplos](references/cli-and-configuration.md#share-project-memory-between-workers)

Revisa el contexto y las fuentes omitidas antes de iniciar la tarea con `awo memory preview --file plan.json --task <task>`.

[Verifica las interfaces compartidas](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3) antes de aceptar la versión integrada.

En modo Native, cada agente puede usar `awo outcome completed` en su directorio asignado. AWO puede solicitar una corrección del informe sin repetir la implementación. [Resultados y recuperación](references/cli-and-configuration.md#report-a-worker-outcome)

## Instalar en un proyecto

AWO está disponible en ambos directorios de skills. AgentSkill.sh conserva la URL original de la ficha. [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

Desde el directorio del proyecto, instala la skill principal de AWO con Skills CLI instalado.

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

Skills.sh usa telemetría anónima de Skills CLI para contabilizar las instalaciones. [Cómo cuenta Skills.sh las instalaciones](https://www.skills.sh/docs/faq)

Para instalar desde un clon local de confianza o vincular las instrucciones del proyecto, ejecuta primero el instalador con `--dry-run` para revisar los cambios y vuelve a ejecutarlo sin esa opción para instalarlos. Indica el proyecto de destino con `--repo`. El instalador usa Skills CLI si está en PATH; si no, copia los archivos desde el clon local. Añade `--use-npx` para ejecutar Skills CLI explícitamente mediante npx.

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project
```

De forma predeterminada, el instalador copia la skill en `.agents/skills/` (Codex) y `.claude/skills/` (Claude Code). Usa `--agents codex` o `--agents claude` para elegir solo uno. Añade `--link-instructions` para agregar la directiva breve opcional a `AGENTS.md` e importar ese archivo desde `CLAUDE.md`, conservando el contenido existente. Usa `--dry-run` para previsualizar los cambios.

Tras la instalación, inicia una nueva sesión de Codex o Claude si hace falta y pide al agente que use `agent-worktree-orchestrator`.

Para instalar la skill principal y las de los ocho departamentos para tu usuario, consulta la [guía de instalación del paquete Product Studio](references/project-bootstrap.md#install-the-studio-bundle-for-your-user).

## Migrar una instalación anterior

Si tienes instalada la skill con el identificador anterior, `herdr-worktree-orchestrator`, sigue la [guía de migración](references/project-bootstrap.md#migrate-from-the-herdr-skill-id) para adoptar el identificador actual con una copia de seguridad.

## Comprobar y aprobar una actualización

El actualizador conserva durante 24 horas el resultado de la comprobación en GitHub. Muestra la versión instalada (o `unrecorded`), la última versión estable y sus notas. Usa el siguiente comando para comprobarlo manualmente.

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

Después de revisar los cambios, aprueba la versión exacta que quieres instalar:

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version APPROVED_TAG
```

Tras la aprobación, el actualizador guarda una copia de seguridad de las carpetas existentes en los metadatos de Git. Si Skills CLI está en PATH, lo usa para instalar exactamente la etiqueta aprobada; si no, descarga esa etiqueta de GitHub y copia los archivos con el instalador local. Añade `--use-npx` para ejecutar Skills CLI mediante npx. No ejecuta `install_project.py` descargado desde el archivo de lanzamiento. Usa `--scope global` para instalaciones de usuario, `--agents codex` o `--agents claude` para actualizar un solo CLI y `--force-check` para omitir la espera de 24 horas. Si la última versión cambia antes de la aprobación, se detiene y solicita una aprobación nueva. Si Skills CLI falla, restaura las carpetas anteriores y conserva la copia de seguridad.

Tras una actualización de proyecto aprobada, el actualizador renueva la sección que ya gestiona AWO en `AGENTS.md` y registra la etiqueta de la versión aprobada. Usa `--scope project` para incluir este paso.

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
