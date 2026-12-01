# Herdr Worktree Orchestrator

مهارة قابلة لإعادة الاستخدام لتنسيق أعمال البرمجة المتوازية عبر عدة Git worktrees باستخدام Herdr TUI أو Codex CLI أو Claude Code أو مزيج منها. تساعد الوكيل القائد على تخطيط المهام المستقلة، ومواصلة التنفيذ وضمان الجودة بالتوازي، وربط worktrees الموجودة، ودمج النتائج بأمان.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## ما الذي يتضمنه المشروع؟

- `SKILL.md`: سير عمل عملي لتخطيط أعمال الوكلاء المتوازية وتوزيعها والإشراف عليها ودمج نتائجها.
- `references/`: أدلة لأوامر Herdr CLI، وسعة worktrees، وضمان الجودة والإشراف على المجموعات، وإعداد Codex وClaude، وأمان Git، وتثبيت المهارة في المشاريع.
- `scripts/install_project.py`: ينسخ المهارة إلى مشروع Git لتعمل مع Codex أو Claude أو كليهما.
- `scripts/update_skill.py`: يفحص الإصدارات المستقرة، ويعرض ملاحظات الإصدار، ويطلب الموافقة قبل التحديث عبر Skills CLI مع الاحتفاظ بنسخة احتياطية.
- `scripts/repo_probe.py`: فحص للقراءة فقط للمستودع وأدوات الوكلاء المحلية.
- `scripts/state_board.py`: لوحة محلية اختيارية لمتابعة حالة المهام.

يدعم سير العمل ما يصل إلى 50 worktree مخصصاً لمهام جارية في كل مستودع، مع مراعاة حدود المشروع وموارد الجهاز. لا يشكّل worktree حاجزاً أمنياً.

## المتطلبات

- Git وPython 3 لتشغيل السكربتات المساعدة. تستخدم السكربتات مكتبة Python القياسية فقط.
- Herdr TUI للتحكم في مساحات عمل Herdr ووكلائه.
- Codex CLI أو Claude Code CLI أو كلاهما، حسب الوكلاء الذين تريد تشغيلهم.

يجب تشغيل أوامر التحكم في Herdr من داخل لوحة Herdr TUI مع ضبط `HERDR_ENV=1`. لا تثبّت هذه المهارة Herdr ولا تبدأ جلسات الوكلاء.

## التثبيت في مشروع

استنسخ هذا المستودع أو استخدم نسخة محلية موثوقة منه. من طرفية عادية، عاين أولًا مسارات التثبيت المقترحة داخل مشروع Git الذي تريد استخدام المهارة فيه.

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
```

بعد مراجعة المعاينة، شغّل أمر التثبيت من النسخة المحلية الموثوقة.

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

افتراضياً، تنسخ الأداة المهارة إلى `.agents/skills/` (Codex) و`.claude/skills/` (Claude Code). اختر أداة واحدة باستخدام `--agents codex` أو `--agents claude`. أضف `--link-instructions` لإلحاق توجيه مختصر اختياري بملف `AGENTS.md` واستيراده من `CLAUDE.md` مع الحفاظ على المحتوى الموجود.

بعد التثبيت، ابدأ جلسة Codex أو Claude جديدة عند الحاجة، ثم اطلب من الوكيل استخدام `herdr-worktree-orchestrator` للمهمة. لاستخدام أوامر Herdr، شغّل الوكيل من لوحة Herdr TUI.

## التحقق من التحديث والموافقة عليه

عند استخدام المهارة، تتحقق من GitHub بحد أقصى مرة كل 24 ساعة. تعرض النسخة المثبتة (أو `unrecorded`)، وأحدث إصدار مستقر، وملاحظات الإصدار. لا تغيّر هذه الخطوة أي ملفات. للتحقق يدوياً:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

بعد مراجعة التغييرات المعروضة، وافق على الإصدار المحدد لتثبيته:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version 0.0.4
```

بعد الموافقة، تحفظ الأداة نسخة احتياطية من مجلدات المهارة ضمن بيانات Git، ثم تستخدم [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) وتثبّت الوسم الموافق عليه. لا تشغّل `install_project.py` من محتوى إصدار تم تنزيله. استخدم `--scope global` للتثبيت على مستوى المستخدم، أو `--agents codex` و`--agents claude` لتحديث واجهة واحدة، و`--force-check` لتجاوز مهلة 24 ساعة. إذا تغيّر الإصدار الأحدث قبل الموافقة، تتوقف الأداة وتطلب موافقة جديدة. وإذا فشل Skills CLI، تستعيد النسخة السابقة وتُبقي النسخة الاحتياطية.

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
