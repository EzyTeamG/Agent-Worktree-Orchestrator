# Herdr Worktree Orchestrator

Herdr TUI, Codex CLI, Claude Code অথবা এদের সমন্বয় ব্যবহার করে একাধিক Git worktree-তে সমান্তরাল কোডিং কাজ পরিচালনার জন্য এটি একটি পুনর্ব্যবহারযোগ্য এজেন্ট স্কিল। এটি প্রধান এজেন্টকে স্বাধীন কাজের পরিকল্পনা করতে, বাস্তবায়ন ও QA পাশাপাশি এগিয়ে নিতে, বিদ্যমান worktree যুক্ত করতে এবং নিরাপদে ফলাফল একীভূত করতে সাহায্য করে।

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## এতে যা রয়েছে

- `SKILL.md`: সমান্তরাল এজেন্টের কাজ পরিকল্পনা, বরাদ্দ, তদারকি ও একীভূত করার ব্যবহারিক পদ্ধতি।
- `references/`: Herdr CLI, worktree-র সক্ষমতা, QA ও গ্রুপ তদারকি, Codex ও Claude সেটআপ, Git নিরাপত্তা এবং প্রকল্পে ইনস্টলেশনের নির্দেশিকা।
- `scripts/install_project.py`: Codex, Claude অথবা উভয়ের জন্য Git প্রকল্পে স্কিলটি কপি করে।
- `scripts/update_skill.py`: স্থিতিশীল রিলিজ পরীক্ষা করে, রিলিজ নোট দেখায়, Skills CLI দিয়ে আপডেটের আগে অনুমতি চায় এবং আগের কপির ব্যাকআপ রাখে।
- `scripts/repo_probe.py`: রিপোজিটরি ও স্থানীয় এজেন্ট টুলিং শুধু-পঠন পদ্ধতিতে পরীক্ষা করে।
- `scripts/state_board.py`: ঐচ্ছিক স্থানীয় কাজের অবস্থা বোর্ড।

প্রকল্প ও মেশিনের সীমা সাপেক্ষে, এই পদ্ধতিতে প্রতি রিপোজিটরিতে একসঙ্গে সর্বোচ্চ ৫০টি বরাদ্দ করা worktree ব্যবহার করা যায়। Worktree কোনো নিরাপত্তা সীমানা নয়।

## প্রয়োজনীয়তা

- সহায়ক স্ক্রিপ্ট চালাতে Git ও Python 3। স্ক্রিপ্টগুলো শুধু Python-এর স্ট্যান্ডার্ড লাইব্রেরি ব্যবহার করে।
- Herdr workspace ও agent নিয়ন্ত্রণ করতে Herdr TUI।
- যে agent চালাতে চান তার ওপর নির্ভর করে Codex CLI, Claude Code CLI অথবা উভয়ই।

Herdr নিয়ন্ত্রণের কমান্ড `HERDR_ENV=1` সহ Herdr TUI pane-এর ভেতরে চালাতে হবে। এই স্কিল Herdr ইনস্টল করে না বা agent session শুরু করে না।

## কোনো প্রকল্পে ইনস্টল করুন

এই রিপোজিটরি clone করুন, তারপর `--repo`-তে সেই প্রকল্পের পথ দিয়ে ইনস্টলার চালান যেখানে স্কিলটি ব্যবহার করতে চান। বিশ্বাসযোগ্য স্থানীয় clone থেকে চালান; রিলিজ আর্কাইভ থেকে ইনস্টলার ডাউনলোড করে সরাসরি চালাবেন না।

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

ডিফল্টভাবে, ইনস্টলার স্কিলটি `.agents/skills/` (Codex) এবং `.claude/skills/` (Claude Code)—দুই জায়গাতেই কপি করে। একটি CLI বেছে নিতে `--agents codex` অথবা `--agents claude` ব্যবহার করুন। `--link-instructions` যোগ করলে বিদ্যমান লেখা অক্ষত রেখে ঐচ্ছিক সংক্ষিপ্ত নির্দেশ `AGENTS.md`-তে যুক্ত হয় এবং `CLAUDE.md` থেকে সেটি import হয়। পরিবর্তন আগে দেখতে `--dry-run` ব্যবহার করুন।

ইনস্টল করার পর প্রয়োজনে নতুন Codex বা Claude session শুরু করুন, তারপর কাজের জন্য agent-কে `herdr-worktree-orchestrator` ব্যবহার করতে বলুন। Herdr নিয়ন্ত্রণ করতে agent-কে Herdr TUI pane থেকে শুরু করুন।

## আপডেট পরীক্ষা ও অনুমোদন

স্কিল ব্যবহারের সময় এটি সর্বোচ্চ প্রতি ২৪ ঘণ্টায় একবার GitHub পরীক্ষা করে। ইনস্টল করা সংস্করণ (অথবা `unrecorded`), সর্বশেষ স্থিতিশীল সংস্করণ এবং রিলিজ নোট দেখায়; পরীক্ষায় কোনো ফাইল বদলায় না। হাতে পরীক্ষা করতে:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

দেখানো পরিবর্তন পর্যালোচনা করে ইনস্টল করার নির্দিষ্ট সংস্করণ অনুমোদন করুন:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version 0.0.4
```

অনুমোদনের পর updater Git metadata-তে আগের স্কিল ফোল্ডারের ব্যাকআপ রাখে এবং অনুমোদিত release tag ইনস্টল করতে [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) ব্যবহার করে। এটি ডাউনলোড করা release archive-এর `install_project.py` চালায় না। ব্যবহারকারীর সব প্রকল্পের জন্য `--scope global`, একটি CLI-র জন্য `--agents codex` বা `--agents claude`, এবং ২৪ ঘণ্টার অপেক্ষা এড়াতে `--force-check` ব্যবহার করুন। অনুমোদনের আগে সর্বশেষ সংস্করণ বদলে গেলে এটি থেমে নতুন অনুমতি চায়। Skills CLI ব্যর্থ হলে আগের ফোল্ডার ফিরিয়ে আনে এবং ব্যাকআপ রেখে দেয়।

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
