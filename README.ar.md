# Agent Worktree Orchestrator

ينسّق Agent Worktree Orchestrator عمل Codex CLI أو Claude Code أو كليهما عبر مساحات عمل Git مستقلة. يعمل المشغّل مباشرةً من الطرفية افتراضيًا، ويمكن استخدام Herdr TUI اختياريًا. يتضمن المشروع مهارة قابلة لإعادة الاستخدام وهيكل فريق Product Studio من 53 دورًا يمكن لكل مشروع أن يضيف إليه متخصصين يعتمدهم CTO، وثماني مهارات للأقسام.

يستخدم الوكلاء أداة الـCTO افتراضيًا. تقدر تختار أداة أخرى لجولة واحدة، أو تحفظ تفضيل المشروع في `awo.toml`، أو توزّع المهام بين Codex وClaude Code وتحدد بديلًا عند غياب الأداة. وتقدر تختار طريقة العمل بشكل مستقل. [الإعدادات والأمثلة](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## ما الذي يتضمنه المشروع؟

- `SKILL.md`: سير عمل عملي لتخطيط أعمال الوكلاء المتوازية وتوزيعها والإشراف عليها ودمج نتائجها.
- `references/`: أدلة لأوامر Herdr CLI، وسعة worktrees، وضمان الجودة والإشراف على المجموعات، وإعداد Codex وClaude، وأمان Git، وتثبيت المهارة في المشاريع.
- `scripts/install_project.py`: يثبّت المهارة في مشروع Git لتعمل مع Codex أو Claude أو كليهما.
- `scripts/update_skill.py`: يفحص الإصدارات المستقرة ويعرض ملاحظاتها ويطلب الموافقة قبل تثبيت التحديث مع الاحتفاظ بنسخة احتياطية.
- `scripts/repo_probe.py`: فحص للقراءة فقط للمستودع وأدوات الوكلاء المحلية.
- `scripts/state_board.py`: لوحة محلية اختيارية لمتابعة حالة المهام.

يدعم سير العمل ما يصل إلى 50 worktree مخصصاً لمهام جارية في كل مستودع، مع مراعاة حدود المشروع وموارد الجهاز. لا يشكّل worktree حاجزاً أمنياً.

## التشغيل من الطرفية

يتطلّب التشغيل المباشر Linux وGit وPython 3.11 أو أحدث. ثبّت واجهة الوكيل التي تريد استخدامها وسجّل الدخول إليها. من نسخة محلية موثوقة، نفّذ الأوامر التالية داخل بيئة Python افتراضية:

```bash
python3 -m pip install .
python3 -m awo doctor --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

اطّلع على [دليل الأوامر والإعدادات](references/cli-and-configuration.md) لإعداد خطة لمشروعك وفحص فرع الدمج ونتائج الاختبارات. لاستخدام Herdr TUI، ابدأ من لوحة تديرها Herdr وتحقّق من البيئة الموروثة. راجع [دليل Herdr](references/herdr-cli.md).

استخدم `awo memory show --run <run> --task <task>` لقراءة التكليف وتسليم الموظف عند انتقال المهمة بين Codex وClaude Code. [ذاكرة المشروع وأمثلة الاستخدام](references/cli-and-configuration.md#share-project-memory-between-workers)

لمراجعة السياق المختار والمصادر المستبعدة قبل إطلاق العامل، استخدم `awo memory preview --file plan.json --task <task>`.

[تحقق من توافق الواجهات](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3) على النسخة المدمجة قبل قبولها.

يستطيع العامل في وضع Native استخدام `awo outcome completed` داخل مجلد مهمته. يمكن لـ AWO طلب تصحيح النتيجة مرة واحدة دون إعادة التنفيذ. [تسجيل النتائج والاسترداد](references/cli-and-configuration.md#report-a-worker-outcome)

## معاينة جولة على Herdr قبل إطلاق الوكلاء

### تحقّق من تثبيت AWO

من داخل مجلد المشروع وفي نافذة يديرها Herdr، شغّل:

```bash
command -v awo
awo --version
awo doctor --repo . --backend herdr
```

تأكد من ظهور `ok: true` و`backend: herdr`. إذا عمل أمر `awo` وظهر `No module named awo` عند استخدام `python3 -m awo`، استخدم الأمر المثبّت `awo`. يعرض `head -n 1 "$(command -v awo)"` مفسّر Python عندما يكون الأمر سكربت Python، وقد يشير إلى بيئة افتراضية أو إلى بيئة أنشأها مدير أدوات مثل uv. إذا لم تجد الأمر، [ثبّت واجهة AWO في بيئة Python](#التشغيل-من-الطرفية). تحديث المهارة عبر Skills CLI خطوة مستقلة عن تثبيت واجهة الأوامر.

### اعثر على ملف الخطة

استخدم ملف JSON الذي جهّزه الـCTO للمهمة الحالية. إذا تعرف معرّف الجولة، ابحث من داخل المشروع واستبدل `my-run` بالمعرّف الفعلي. إذا ما تعرف المعرّف، استخدم نمط البحث `"worktree_limit"\s*:` للعثور على ملفات مرشحة. يشمل البحث المجلدات التي يتجاهلها Git ويستبعد بيانات Git ونسخ العمل التي ينشئها AWO ومجلدات البناء الشائعة.

```bash
rg -l --hidden --no-ignore -g '*.json' \
  -g '!.git/**' -g '!.awo/worktrees/**' -g '!**/build/**' -g '!**/node_modules/**' \
  '"run"\s*:\s*"my-run"' .
```

تأكد أن الملف يحتوي على `run` و`worktree_limit` و`tasks` في المستوى الأعلى. قد يظهر تقرير تشخيص في نتائج البحث إذا تضمّن معرّف الجولة. راجع المهام وتعليمات الوكلاء وأوامر الاختبار. المسار التالي مثال.

```bash
plan=./review/my-run.json
jq '{run, goal, worktree_limit, tasks: [.tasks[] | {id, title}]}' "$plan"
awo plan validate --repo . --file "$plan"
```

إذا كانت الجولة قد بدأت، افحصها بـ`awo status --repo . --run my-run`، واعرض خطتها المحفوظة بـ`awo plan export --repo . --run my-run`. إذا ظهر `Unknown run`، فلا يوجد سجل محفوظ بهذا المعرّف في المستودع الحالي. ممكن يكون ملف الخطة موجودًا قبل بدء الجولة. راجع [استئناف الجولات الحالية](references/cli-and-configuration.md#inspect-and-recover-a-run).

### راجع المعاينة

```bash
awo run --repo . --plan "$plan" --backend herdr --dry-run
```

شغّل الأمر بحسابك العادي داخل Herdr. المعاينة تعرض الخطة دون إنشاء worktrees أو إطلاق وكلاء. إذا احتجت تحديد مساحة المصدر صراحةً، استخدم `--herdr-source-workspace ID` مع معرّف مساحة أساسية متحقق منها.

| الحقل | وش تتحقّق منه؟ |
| --- | --- |
| `dry_run` و`backend` | القيم المتوقعة `true` و`herdr`. |
| `herdr_placement.source_workspace_id` و`herdr_placement.source_checkout_path` | تطابق مساحة الـCTO ونسخة المشروع التي ينطلق منها. راجع أي تحذيرات. |
| `checkout_directory` و`checkout_layout` | قارن جذر نسخ عمل الوكلاء المقترح بتعليمات المشروع. المسار الافتراضي للجولات الجديدة في مشروع له نسخة عمل أساسية هو `.awo/worktrees/<run>/`. استخدم `git worktree list --porcelain` لفحص نسخ العمل الموجودة. |
| `commit_policy` | راجع مصدر السياسة والفروع المقترحة وأي تعارض. خطافات Git تُختبر فعليًا عند إنشاء commits. |
| `worker_access` و`providers` | راجع المزود ونمط الصلاحيات المخطط. `provider-managed` يصف سياسة Herdr. التحقق من الصلاحيات الفعلية لوكيل شغّال يتم من جلسته نفسها. |
| `dispatch_preview` | راجع أول دفعة، والمهام المنتظرة وشروطها، والتحذيرات والحجوزات القائمة. |

أبقِ `--dry-run` إذا خالف مسار العمل أو الفروع أو سياسة الصلاحيات تعليمات المشروع. إذا اشترطت المهمة worktree موجودًا ومرتبطًا بـHerdr، تحقّق من النسخة المطلوبة واتبع طريقة التشغيل المعتمدة في المشروع. [دليل Herdr](references/herdr-cli.md) · [مسار نسخ العمل](references/cli-and-configuration.md#locate-the-runs-worktrees) · [أنماط الصلاحيات](references/cli-and-configuration.md#inherit-verified-lead-permissions)

## التثبيت في مشروع

تجد مهارة AWO في الدليلين. يحتفظ AgentSkill.sh برابط الإدراج الأصلي. [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

من داخل مجلد مشروعك، ثبّت مهارة AWO الرئيسية عبر Skills CLI.

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

يستخدم Skills.sh بيانات قياس مجهولة الهوية من Skills CLI لاحتساب عمليات التثبيت. [كيف يحتسب Skills.sh عمليات التثبيت](https://www.skills.sh/docs/faq)

لتثبيت المهارة من نسخة محلية موثوقة أو لربط تعليمات المشروع، عاين أولًا مسارات التثبيت المقترحة داخل مشروع Git.

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
```

بعد مراجعة المعاينة، شغّل أمر التثبيت من النسخة المحلية الموثوقة.

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project
```

يستخدم المثبّت أمر `skills` عند توفره. إذا غاب، ينسخ الملفات من النسخة المحلية الموثوقة. أضف `--use-npx` لاختيار تشغيل Skills CLI عبر npx.

افتراضياً، تنسخ الأداة المهارة إلى `.agents/skills/` (Codex) و`.claude/skills/` (Claude Code). اختر أداة واحدة باستخدام `--agents codex` أو `--agents claude`. أضف `--link-instructions` لإلحاق توجيه مختصر اختياري بملف `AGENTS.md` واستيراده من `CLAUDE.md` مع الحفاظ على المحتوى الموجود.

بعد التثبيت، ابدأ جلسة Codex أو Claude جديدة عند الحاجة، ثم اطلب من الوكيل استخدام `agent-worktree-orchestrator` للمهمة.

لتثبيت المهارة الرئيسية ومهارات الأقسام الثمانية على مستوى المستخدم، اتّبع [دليل تثبيت حزمة Product Studio](references/project-bootstrap.md#install-the-studio-bundle-for-your-user).

## ترحيل تثبيت سابق

إذا ثبّتّ المهارة بالمعرّف السابق `herdr-worktree-orchestrator`، فاتّبع [دليل الترحيل](references/project-bootstrap.md#migrate-from-the-herdr-skill-id) لاستبداله بالمعرّف الحالي مع الاحتفاظ بنسخ احتياطية.

## التحقق من التحديث والموافقة عليه

يعرض برنامج التحديث النسخة المثبّتة (أو `unrecorded`) وأحدث إصدار مستقر وملاحظاته. ويحتفظ بنتيجة فحص GitHub لمدة 24 ساعة دون تعديل ملفات المهارة المثبّتة. يمكنك تشغيل الفحص يدويًا بالأمر التالي.

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

بعد مراجعة التغييرات المعروضة، وافق على الإصدار المحدد لتثبيته:

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version APPROVED_TAG
```

بعد الموافقة، تحفظ الأداة نسخة احتياطية ضمن بيانات Git وتستخدم `skills` لتثبيت الوسم الموافق عليه عند توفر الأمر. إذا غاب، تجلب الوسم نفسه من GitHub وتنسخ ملفات المهارة. أضف `--use-npx` لتشغيل Skills CLI عبر npx. استخدم `--scope global` للتثبيت على مستوى المستخدم، أو `--agents codex` و`--agents claude` لتحديث واجهة واحدة، و`--force-check` لتجاوز مهلة 24 ساعة. إذا تغيّر الإصدار قبل التثبيت، تطلب الأداة موافقة جديدة. وإذا فشل التثبيت، تستعيد النسخة السابقة.

عند تحديث المهارة في المشروع بإصدار معتمد، تجدّد أداة التحديث قسم AWO المُدار الموجود في `AGENTS.md` وتسجّل وسم الإصدار المعتمد فيه. استخدم `--scope project` لتضمين هذا التحديث.

## بنية المستودع

```text
SKILL.md                  سير العمل الأساسي وقواعد الأمان
references/               أدلة مفصلة للإعداد والتشغيل
scripts/                  أدوات التثبيت والتحديث وفحص المستودع ولوحة الحالة
assets/                   مقطع تعليمات قابل لإعادة الاستخدام وأيقونة
agents/openai.yaml        بيانات وصفية للمهارة
```

## الترخيص

هذا المشروع مرخص بموجب Apache License 2.0. راجع [LICENSE](LICENSE).
