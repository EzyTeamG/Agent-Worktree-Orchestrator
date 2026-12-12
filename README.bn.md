# Agent Worktree Orchestrator

Agent Worktree Orchestrator আলাদা Git worktree-তে Codex CLI, Claude Code বা দুটিকেই চালায়। ডিফল্ট রানার সাধারণ টার্মিনালে চলে। Herdr TUI ঐচ্ছিক। এতে একটি পুনর্ব্যবহারযোগ্য স্কিল, ৫৩ আসনের Product Studio, যাতে প্রতিটি প্রকল্প CTO-অনুমোদিত বিশেষজ্ঞ যোগ করতে পারে, এবং আটটি বিভাগীয় স্কিল রয়েছে।

ওয়ার্কাররা ডিফল্টভাবে CTO-র CLI ব্যবহার করে। এক রানের জন্য অন্য CLI বেছে নিন, task অনুযায়ী দুই CLI-তে কাজ ভাগ করুন, অথবা `awo.toml`-এ পছন্দ ও CLI না থাকলে fallback নির্ধারণ করুন। কাজের পদ্ধতি আলাদাভাবে বেছে নেওয়া যায়। [ওয়ার্কার পছন্দ ও উদাহরণ](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## এতে যা রয়েছে

- `SKILL.md`: সমান্তরাল এজেন্টের কাজ পরিকল্পনা, বরাদ্দ, তদারকি ও একীভূত করার ব্যবহারিক পদ্ধতি।
- `references/`: Herdr CLI, worktree-র সক্ষমতা, QA ও গ্রুপ তদারকি, Codex ও Claude সেটআপ, Git নিরাপত্তা এবং প্রকল্পে ইনস্টলেশনের নির্দেশিকা।
- `scripts/install_project.py`: Codex, Claude অথবা উভয়ের জন্য Git প্রকল্পে স্কিলটি কপি করে।
- `scripts/update_skill.py`: স্থিতিশীল রিলিজ পরীক্ষা করে, রিলিজ নোট দেখায়, Skills CLI দিয়ে আপডেটের আগে অনুমতি চায় এবং আগের কপির ব্যাকআপ রাখে।
- `scripts/repo_probe.py`: রিপোজিটরি ও স্থানীয় এজেন্ট টুলিং শুধু-পঠন পদ্ধতিতে পরীক্ষা করে।
- `scripts/state_board.py`: ঐচ্ছিক স্থানীয় কাজের অবস্থা বোর্ড।

প্রকল্প ও মেশিনের সীমা সাপেক্ষে, এই পদ্ধতিতে প্রতি রিপোজিটরিতে একসঙ্গে সর্বোচ্চ ৫০টি বরাদ্দ করা worktree ব্যবহার করা যায়। Worktree কোনো নিরাপত্তা সীমানা নয়।

## টার্মিনাল থেকে চালান

নেটিভ রানারের জন্য Linux, Git এবং Python 3.11 বা পরবর্তী সংস্করণ প্রয়োজন। যে এজেন্ট ব্যবহার করবেন তার CLI ইনস্টল করে লগ ইন করুন। বিশ্বস্ত লোকাল চেকআউট থেকে Python ভার্চুয়াল এনভায়রনমেন্টে চালান:

```bash
python3 -m pip install .
python3 -m awo doctor --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

নিজের প্রকল্পের প্ল্যান, ইন্টিগ্রেশন ব্রাঞ্চ ও পরীক্ষার ফল যাচাই করতে [CLI ও কনফিগারেশন নির্দেশিকা](references/cli-and-configuration.md) দেখুন। Herdr TUI ব্যবহার করলে Herdr-এর একটি পেন থেকে শুরু করে সেখানকার এনভায়রনমেন্ট যাচাই করুন। [Herdr নির্দেশিকা](references/herdr-cli.md)

Codex ও Claude Code সেশনের মধ্যে কাজ হস্তান্তরের সময় দায়িত্ব ও কর্মীর প্রতিবেদন পড়তে `awo memory show --run <run> --task <task>` ব্যবহার করুন। [প্রকল্পের মেমরি ও উদাহরণ](references/cli-and-configuration.md#share-project-memory-between-workers)

কাজ শুরুর আগে নির্বাচিত প্রসঙ্গ ও বাদ পড়া উৎস দেখতে `awo memory preview --file plan.json --task <task>` চালান।

সমন্বিত সংস্করণ গ্রহণের আগে [শেয়ার করা ইন্টারফেস যাচাই করুন](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3)।

Native মোডে কর্মী তার নির্ধারিত ডিরেক্টরিতে `awo outcome completed` চালাতে পারে। কাজটি আবার না করে AWO একবার ফলাফল সংশোধনের অনুরোধ করতে পারে। [ফলাফল ও পুনরুদ্ধার](references/cli-and-configuration.md#report-a-worker-outcome)

## কোনো প্রকল্পে ইনস্টল করুন

দুটি স্কিল ডিরেক্টরিতেই AWO পাওয়া যায়। AgentSkill.sh তালিকার পুরোনো ঠিকানাটি রেখেছে। [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

প্রজেক্টের ডিরেক্টরি থেকে আগে থেকে ইনস্টল করা Skills CLI দিয়ে মূল AWO স্কিলটি ইনস্টল করুন।

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

ইনস্টল গণনা করতে Skills.sh বেনামি টেলিমেট্রি ব্যবহার করে, যা Skills CLI থেকে আসে। [Skills.sh কীভাবে ইনস্টল গণনা করে](https://www.skills.sh/docs/faq)

বিশ্বাসযোগ্য স্থানীয় clone থেকে ইনস্টল করতে বা প্রজেক্টের নির্দেশনা যুক্ত করতে, আগে `--dry-run` দিয়ে প্রস্তাবিত পরিবর্তন দেখুন; পরে একই কমান্ড `--dry-run` ছাড়া চালান। `--repo`-তে লক্ষ্য প্রজেক্টের পথ দিন। ইনস্টলার PATH-এ থাকা Skills CLI ব্যবহার করে; সেটি না থাকলে স্থানীয় clone থেকে ফাইল কপি করে। `--use-npx` দিলে এটি স্পষ্টভাবে npx-এর মাধ্যমে Skills CLI চালায়।

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project
```

ডিফল্টভাবে, ইনস্টলার স্কিলটি `.agents/skills/` (Codex) এবং `.claude/skills/` (Claude Code)—দুই জায়গাতেই কপি করে। একটি CLI বেছে নিতে `--agents codex` অথবা `--agents claude` ব্যবহার করুন। `--link-instructions` যোগ করলে বিদ্যমান লেখা অক্ষত রেখে ঐচ্ছিক সংক্ষিপ্ত নির্দেশ `AGENTS.md`-তে যুক্ত হয় এবং `CLAUDE.md` থেকে সেটি import হয়। পরিবর্তন আগে দেখতে `--dry-run` ব্যবহার করুন।

ইনস্টলেশনের পর প্রয়োজনে নতুন Codex বা Claude সেশন খুলে কাজটির জন্য `agent-worktree-orchestrator` স্কিলটি ব্যবহার করতে বলুন।

মূল স্কিল এবং আটটি বিভাগের স্কিল ব্যবহারকারী পর্যায়ে ইনস্টল করতে [Product Studio বান্ডেল ইনস্টল করার নির্দেশিকা](references/project-bootstrap.md#install-the-studio-bundle-for-your-user) দেখুন।

## আগের ইনস্টলেশন স্থানান্তর

পুরোনো `herdr-worktree-orchestrator` আইডি দিয়ে স্কিলটি ইনস্টল করা থাকলে, ব্যাকআপ রেখে বর্তমান আইডিতে যেতে [স্থানান্তর নির্দেশিকা](references/project-bootstrap.md#migrate-from-the-herdr-skill-id) অনুসরণ করুন।

## আপডেট পরীক্ষা ও অনুমোদন

আপডেটার GitHub পরীক্ষার ফল ২৪ ঘণ্টার জন্য ক্যাশ করে। এটি ইনস্টল করা সংস্করণ (অথবা `unrecorded`), সর্বশেষ স্থিতিশীল সংস্করণ ও রিলিজ নোট দেখায়। ম্যানুয়ালি পরীক্ষা করতে নিচের কমান্ড চালান।

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

দেখানো পরিবর্তন পর্যালোচনা করে ইনস্টল করার নির্দিষ্ট সংস্করণ অনুমোদন করুন:

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version APPROVED_TAG
```

অনুমোদনের পর updater Git metadata-তে আগের স্কিল ফোল্ডারের ব্যাকআপ রাখে। PATH-এ Skills CLI থাকলে এটি দিয়ে ঠিক অনুমোদিত release tag ইনস্টল করে; CLI না থাকলে GitHub থেকে সেই tag এনে স্থানীয় installer code দিয়ে ফাইল কপি করে। `--use-npx` দিলে Skills CLI npx-এর মাধ্যমে চালায়। এটি ডাউনলোড করা release archive-এর `install_project.py` চালায় না। ব্যবহারকারীর সব প্রকল্পের জন্য `--scope global`, একটি CLI-র জন্য `--agents codex` বা `--agents claude`, এবং ২৪ ঘণ্টার অপেক্ষা এড়াতে `--force-check` ব্যবহার করুন। অনুমোদনের আগে সর্বশেষ সংস্করণ বদলে গেলে এটি থেমে নতুন অনুমতি চায়। Skills CLI ব্যর্থ হলে আগের ফোল্ডার ফিরিয়ে আনে এবং ব্যাকআপ রেখে দেয়।

অনুমোদিত প্রকল্প আপডেটের পর আপডেটার `AGENTS.md`-তে AWO-এর বিদ্যমান পরিচালিত অংশটি হালনাগাদ করে এবং অনুমোদিত রিলিজ ট্যাগটি সেখানে লিখে রাখে। এই হালনাগাদ অন্তর্ভুক্ত করতে `--scope project` ব্যবহার করুন।

## রিপোজিটরির বিন্যাস

```text
SKILL.md                  মূল পদ্ধতি ও নিরাপত্তা নিয়ম
references/               বিস্তারিত সেটআপ ও পরিচালনার নির্দেশিকা
scripts/                  ইনস্টলার, রিলিজ আপডেটার, রিপোজিটরি প্রোব ও অবস্থা বোর্ড
assets/                   পুনর্ব্যবহারযোগ্য নির্দেশের অংশ ও আইকন
agents/openai.yaml        স্কিলের মেটাডেটা
```

## লাইসেন্স

এই প্রকল্প Apache License 2.0-এর অধীনে লাইসেন্সপ্রাপ্ত। [LICENSE](LICENSE) দেখুন।
