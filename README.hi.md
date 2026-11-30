# Herdr Worktree Orchestrator

यह एक पुनः उपयोग योग्य एजेंट स्किल है, जो Herdr TUI, Codex CLI, Claude Code या इनके संयोजन के साथ कई Git worktree में समानांतर कोडिंग कार्यों का समन्वय करता है। यह लीड एजेंट को स्वतंत्र कार्यों की योजना बनाने, विकास और QA को साथ-साथ आगे बढ़ाने, मौजूदा worktree जोड़ने और परिणामों को सुरक्षित रूप से एकीकृत करने में मदद करता है।

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## इसमें क्या है

- `SKILL.md`: समानांतर एजेंट कार्य की योजना, आवंटन, निगरानी और एकीकरण के लिए व्यावहारिक प्रक्रिया।
- `references/`: Herdr CLI, worktree क्षमता, QA और समूह पर्यवेक्षण, Codex और Claude सेटअप, Git सुरक्षा तथा प्रोजेक्ट इंस्टॉलेशन के मार्गदर्शक।
- `scripts/install_project.py`: Codex, Claude या दोनों के लिए इस स्किल को Git प्रोजेक्ट में कॉपी करता है।
- `scripts/update_skill.py`: स्थिर रिलीज़ जाँचता है, रिलीज़ नोट दिखाता है और Skills CLI से अपडेट करने से पहले आपकी मंज़ूरी लेता है; पुरानी कॉपी का बैकअप रखता है।
- `scripts/repo_probe.py`: रिपॉज़िटरी और स्थानीय एजेंट टूलिंग का केवल-पठन निरीक्षण।
- `scripts/state_board.py`: वैकल्पिक स्थानीय कार्य-स्थिति बोर्ड।

यह प्रक्रिया हर रिपॉज़िटरी में अधिकतम 50 सक्रिय रूप से आवंटित worktree का समर्थन करती है; वास्तविक सीमा प्रोजेक्ट और मशीन के संसाधनों पर निर्भर है। Worktree सुरक्षा सीमा नहीं है।

## आवश्यकताएँ

- सहायक स्क्रिप्ट के लिए Git और Python 3। स्क्रिप्ट केवल Python की मानक लाइब्रेरी का उपयोग करती हैं।
- Herdr workspace और एजेंट नियंत्रित करने के लिए Herdr TUI।
- आपके चुने हुए एजेंटों के अनुसार Codex CLI, Claude Code CLI या दोनों।

Herdr नियंत्रण कमांड Herdr TUI pane के अंदर `HERDR_ENV=1` के साथ चलाने चाहिए। यह स्किल Herdr इंस्टॉल नहीं करती और न ही एजेंट सत्र शुरू करती है।

## किसी प्रोजेक्ट में इंस्टॉल करें

इस रिपॉज़िटरी को clone करें, फिर इंस्टॉलर चलाते समय `--repo` में वह प्रोजेक्ट दें जहाँ आप स्किल इस्तेमाल करना चाहते हैं। इसे भरोसेमंद स्थानीय clone से चलाएँ; रिलीज़ आर्काइव से डाउनलोड किए इंस्टॉलर को सीधे न चलाएँ।

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

डिफ़ॉल्ट रूप से इंस्टॉलर स्किल को `.agents/skills/` (Codex) और `.claude/skills/` (Claude Code) दोनों में कॉपी करता है। केवल एक CLI चुनने के लिए `--agents codex` या `--agents claude` दें। `--link-instructions` जोड़ने पर मौजूदा सामग्री सुरक्षित रखते हुए वैकल्पिक संक्षिप्त निर्देश `AGENTS.md` में जुड़ता है और `CLAUDE.md` उसे import करता है। बदलाव देखने के लिए `--dry-run` इस्तेमाल करें।

इंस्टॉलेशन के बाद, ज़रूरत पड़ने पर नया Codex या Claude सत्र शुरू करें और एजेंट से काम के लिए `herdr-worktree-orchestrator` इस्तेमाल करने को कहें। Herdr नियंत्रण के लिए एजेंट को Herdr TUI pane से शुरू करें।

## अपडेट जाँचें और मंज़ूरी दें

स्किल इस्तेमाल होने पर यह हर 24 घंटे में अधिकतम एक बार GitHub जाँचती है। यह इंस्टॉल किया गया संस्करण (या `unrecorded`), नवीनतम स्थिर संस्करण और रिलीज़ नोट दिखाती है; जाँच से फ़ाइलें नहीं बदलतीं। मैन्युअल जाँच:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

दिखाए गए बदलाव देखने के बाद, इंस्टॉल के लिए ठीक उसी संस्करण की मंज़ूरी दें:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version 0.0.4
```

मंज़ूरी के बाद updater मौजूदा स्किल फ़ोल्डरों का Git metadata में बैकअप रखता है और [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) से मंज़ूर release tag इंस्टॉल करता है। यह डाउनलोड किए release archive से `install_project.py` नहीं चलाता। यूज़र-स्तर की स्किल के लिए `--scope global`, केवल एक CLI के लिए `--agents codex` या `--agents claude`, और 24 घंटे का अंतराल अनदेखा करने के लिए `--force-check` दें। मंज़ूरी से पहले नवीनतम संस्करण बदल जाए तो यह रुककर नई मंज़ूरी माँगता है। Skills CLI विफल होने पर पिछली स्किल कॉपी बहाल की जाती है और बैकअप रखा रहता है।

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
