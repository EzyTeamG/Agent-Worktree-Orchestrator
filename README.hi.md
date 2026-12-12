# Agent Worktree Orchestrator

Agent Worktree Orchestrator अलग-अलग Git worktree में Codex CLI, Claude Code या दोनों का समन्वय करता है। नेटिव रनर सामान्य टर्मिनल से चलता है। Herdr TUI वैकल्पिक है। प्रोजेक्ट में एक पुनः उपयोग योग्य स्किल, 53 भूमिकाओं वाला Product Studio, जिसमें हर प्रोजेक्ट CTO द्वारा स्वीकृत विशेषज्ञ जोड़ सकता है, और आठ विभागीय स्किल शामिल हैं।

वर्कर डिफ़ॉल्ट रूप से CTO का CLI इस्तेमाल करते हैं। एक रन के लिए दूसरा CLI चुनें, काम को task के अनुसार दोनों में बाँटें, या `awo.toml` में पसंद और CLI न मिलने पर fallback तय करें। काम करने का तरीका अलग से चुना जा सकता है। [वर्कर की पसंद और उदाहरण](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## इसमें क्या है

- `SKILL.md`: समानांतर एजेंट कार्य की योजना, आवंटन, निगरानी और एकीकरण के लिए व्यावहारिक प्रक्रिया।
- `references/`: Herdr CLI, worktree क्षमता, QA और समूह पर्यवेक्षण, Codex और Claude सेटअप, Git सुरक्षा तथा प्रोजेक्ट इंस्टॉलेशन के मार्गदर्शक।
- `scripts/install_project.py`: Codex, Claude या दोनों के लिए इस स्किल को Git प्रोजेक्ट में कॉपी करता है।
- `scripts/update_skill.py`: स्थिर रिलीज़ जाँचता है, रिलीज़ नोट दिखाता है और Skills CLI से अपडेट करने से पहले आपकी मंज़ूरी लेता है; पुरानी कॉपी का बैकअप रखता है।
- `scripts/repo_probe.py`: रिपॉज़िटरी और स्थानीय एजेंट टूलिंग का केवल-पठन निरीक्षण।
- `scripts/state_board.py`: वैकल्पिक स्थानीय कार्य-स्थिति बोर्ड।

यह प्रक्रिया हर रिपॉज़िटरी में अधिकतम 50 सक्रिय रूप से आवंटित worktree का समर्थन करती है; वास्तविक सीमा प्रोजेक्ट और मशीन के संसाधनों पर निर्भर है। Worktree सुरक्षा सीमा नहीं है।

## टर्मिनल से चलाएँ

नेटिव रनर के लिए Linux, Git और Python 3.11 या नया संस्करण चाहिए। जिस एजेंट का उपयोग करना है उसका CLI इंस्टॉल करें और साइन इन करें। भरोसेमंद स्थानीय क्लोन से Python वर्चुअल एनवायरनमेंट में ये कमांड चलाएँ:

```bash
python3 -m pip install .
python3 -m awo doctor --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

अपने प्रोजेक्ट की योजना बनाने और एकीकरण शाखा व टेस्ट परिणाम जाँचने के लिए [CLI और कॉन्फ़िगरेशन गाइड](references/cli-and-configuration.md) देखें। Herdr TUI का उपयोग करते समय Herdr द्वारा प्रबंधित पैन में शुरुआत करें और उसी से मिले एनवायरनमेंट की जाँच करें। [Herdr गाइड](references/herdr-cli.md)

Codex और Claude Code के बीच काम सौंपते समय कार्य का विवरण और पिछले एजेंट की रिपोर्ट पढ़ने के लिए `awo memory show --run <run> --task <task>` चलाएँ। [प्रोजेक्ट मेमोरी और उदाहरण](references/cli-and-configuration.md#share-project-memory-between-workers)

कार्य शुरू करने से पहले चुना गया संदर्भ और छोड़े गए स्रोत देखने के लिए `awo memory preview --file plan.json --task <task>` चलाएँ।

एकीकृत संस्करण स्वीकार करने से पहले [साझा इंटरफ़ेस जाँचें](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3)।

Native मोड में एजेंट अपनी कार्य निर्देशिका में `awo outcome completed` चला सकता है। AWO काम दोहराए बिना एक बार रिपोर्ट सुधारने को कह सकता है। [परिणाम और पुनर्प्राप्ति](references/cli-and-configuration.md#report-a-worker-outcome)

## किसी प्रोजेक्ट में इंस्टॉल करें

AWO दोनों स्किल निर्देशिकाओं में उपलब्ध है। AgentSkill.sh पर सूची का मूल URL कायम है। [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

अपने प्रोजेक्ट की डायरेक्टरी से पहले से इंस्टॉल किए गए Skills CLI के ज़रिए AWO की मुख्य स्किल इंस्टॉल करें।

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

Skills.sh इंस्टॉल की गिनती के लिए Skills CLI से मिली गुमनाम टेलीमेट्री का इस्तेमाल करता है। [Skills.sh इंस्टॉल कैसे गिनता है](https://www.skills.sh/docs/faq)

भरोसेमंद स्थानीय clone से इंस्टॉल करने या प्रोजेक्ट निर्देश जोड़ने के लिए, पहले बदलाव देखने हेतु इंस्टॉलर को `--dry-run` के साथ चलाएँ, फिर इंस्टॉल करने के लिए बिना इस विकल्प के दोबारा चलाएँ। `--repo` में लक्ष्य प्रोजेक्ट का पथ दें। PATH में Skills CLI मिलने पर इंस्टॉलर उसका उपयोग करता है; अन्यथा स्थानीय clone से फ़ाइलें कॉपी करता है। Skills CLI को npx से स्पष्ट रूप से चलाने के लिए `--use-npx` जोड़ें।

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project
```

डिफ़ॉल्ट रूप से इंस्टॉलर स्किल को `.agents/skills/` (Codex) और `.claude/skills/` (Claude Code) दोनों में कॉपी करता है। केवल एक CLI चुनने के लिए `--agents codex` या `--agents claude` दें। `--link-instructions` जोड़ने पर मौजूदा सामग्री सुरक्षित रखते हुए वैकल्पिक संक्षिप्त निर्देश `AGENTS.md` में जुड़ता है और `CLAUDE.md` उसे import करता है। बदलाव देखने के लिए `--dry-run` इस्तेमाल करें।

इंस्टॉलेशन के बाद ज़रूरत हो तो नया Codex या Claude सत्र शुरू करें और एजेंट से `agent-worktree-orchestrator` इस्तेमाल करने को कहें।

मुख्य स्किल और आठों विभागों की स्किल अपने यूज़र खाते में इंस्टॉल करने के लिए [Product Studio बंडल की इंस्टॉलेशन गाइड](references/project-bootstrap.md#install-the-studio-bundle-for-your-user) देखें।

## पुराना इंस्टॉलेशन माइग्रेट करें

अगर स्किल पुराने `herdr-worktree-orchestrator` आईडी से इंस्टॉल है, तो बैकअप के साथ मौजूदा आईडी पर जाने के लिए [माइग्रेशन गाइड](references/project-bootstrap.md#migrate-from-the-herdr-skill-id) देखें।

## अपडेट जाँचें और मंज़ूरी दें

अपडेटर GitHub जाँच का नतीजा 24 घंटे तक कैश में रखता है। यह इंस्टॉल किया गया संस्करण (या `unrecorded`), नवीनतम स्थिर संस्करण और रिलीज़ नोट दिखाता है। मैन्युअल जाँच के लिए नीचे दिया गया कमांड चलाएँ।

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

दिखाए गए बदलाव देखने के बाद, इंस्टॉल के लिए ठीक उसी संस्करण की मंज़ूरी दें:

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version APPROVED_TAG
```

मंज़ूरी के बाद updater मौजूदा स्किल फ़ोल्डरों का Git metadata में बैकअप रखता है। PATH में Skills CLI मिलने पर यह उससे ठीक मंज़ूर release tag इंस्टॉल करता है; अन्यथा GitHub से वही tag लेकर स्थानीय installer code से फ़ाइलें कॉपी करता है। Skills CLI को npx से स्पष्ट रूप से चलाने के लिए `--use-npx` जोड़ें। यह डाउनलोड किए release archive से `install_project.py` नहीं चलाता। यूज़र-स्तर की स्किल के लिए `--scope global`, केवल एक CLI के लिए `--agents codex` या `--agents claude`, और 24 घंटे का अंतराल अनदेखा करने के लिए `--force-check` दें। मंज़ूरी से पहले नवीनतम संस्करण बदल जाए तो यह रुककर नई मंज़ूरी माँगता है। Skills CLI विफल होने पर पिछली स्किल कॉपी बहाल की जाती है और बैकअप रखा रहता है।

प्रोजेक्ट के लिए मंज़ूर अपडेट के बाद, अपडेटर `AGENTS.md` में AWO के मौजूदा प्रबंधित अनुभाग को ताज़ा करता है और स्वीकृत रिलीज़ टैग दर्ज करता है। इस चरण को शामिल करने के लिए `--scope project` का उपयोग करें।

## रिपॉज़िटरी संरचना

```text
SKILL.md                  मुख्य प्रक्रिया और सुरक्षा नियम
references/               विस्तृत सेटअप और संचालन मार्गदर्शिकाएँ
scripts/                  इंस्टॉलर, रिलीज़ updater, रिपॉज़िटरी प्रोब और स्थिति बोर्ड
assets/                   पुनः उपयोग योग्य निर्देश अंश और आइकन
agents/openai.yaml        स्किल मेटाडेटा
```

## लाइसेंस

यह प्रोजेक्ट Apache License 2.0 के अंतर्गत लाइसेंस प्राप्त है। [LICENSE](LICENSE) देखें।
