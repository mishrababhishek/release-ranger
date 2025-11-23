# 🚀 Automated Release Notes Generator (Gemini ADK Pipeline)

This project provides a fully-automated **AI-powered Release Notes Generator** built using the **Google AI Developer Kit (ADK)** and **Gemini 2.5 models**.  
It reads commit logs from local text files, drafts release notes, performs refinement cycles, analyzes the release impact, saves the final notes to disk, and produces an executive stakeholder summary.

---

## 📌 Key Features

| Stage | Component | Responsibility |
|-------|-----------|----------------|
| 1 | **LogAgent** | Reads and summarizes commit logs from `/logs/*.txt` |
| 2 | **DraftAgent** | Converts raw logs into structured release notes using a strict template |
| 3 | **CriticAgent** | Validates draft (format correctness, emojis, tone, date, sections) |
| 4 | **RefinerAgent + LoopAgent** | Iteratively fixes notes until the critic approves |
| 5 | **FinalizerAgent** | Locks approved release notes |
| 6 | **AnalyzerAgent** | Produces highlights, risks, and recommended actions |
| 7 | **SaveAgent** | Saves release notes into `/releases` |
| 8 | **Aggregator** | Generates a stakeholder-friendly summary |

---

## 📁 Project Structure

```
.
├── release-notes.py        # Main pipeline script
├── logs/                   # Add commit log .txt files here
├── releases/               # Output gets saved here automatically
├── .env                    # Store your Google API key
└── requirements.txt        # (Optional) Python dependencies
```

---

## 🔧 Requirements

| Dependency | Purpose |
|-----------|---------|
| `python >= 3.10` | Runtime |
| `google-adk` | Agent-based pipeline framework |
| `python-dotenv` | Load `.env` variables |
| `chardet` | Detect log file encodings |

Install dependencies:

```bash
pip install google-adk python-dotenv chardet
```

---

## 🔑 Environment Variables

Create a `.env` file in the project root:

```
GOOGLE_API_KEY=<your-google-api-key>
```

---

## 📝 How to Use

1️⃣ Place your commit log `.txt` files into the `logs/` directory.  
Each file may contain multiple commit lines.

2️⃣ Run the pipeline:

```bash
python release-notes.py
```

3️⃣ When execution finishes:
- Final release notes appear in `./releases/release_<timestamp>.txt`
- Console prints final analysis summary
- A stakeholder report is generated automatically

---

## 💡 Commit Log Examples

```
WEB: Added dark mode toggle (#342)
API: Fixed latency issue in user auth middleware
Frontend – UI alignment patch for dashboard cards
BE – new /metrics endpoint for monitoring
```

The system automatically:
✔ Categorizes commits into Frontend vs Backend  
✔ Removes ticket numbers  
✔ Deduplicates similar changes  
✔ Converts to the final release notes template  

---

## 🔁 Draft → Refinement Loop

The generated draft undergoes automatic quality control:

| Condition Required for Approval |
|--------------------------------|
| Correct sections and emojis |
| Realistic version + date |
| No placeholder text |
| Professional tone |
| Items placed in the correct categories |
| No markdown fences |

If all conditions are satisfied, the critic responds `APPROVED`; otherwise the refiner rewrites the draft and tries again.

---

## 📤 Outputs

| Output | Location |
|--------|----------|
| Final release notes | `./releases/` |
| Stakeholder report | Printed in console |
| Analysis summary | Part of final structured output |

---

## 🌐 Roadmap

| Planned Feature | Status |
|----------------|--------|
| Read logs directly via Git CLI | ⏳ |
| Notify via Slack / MS Teams | ⏳ |
| Push release notes to Confluence | ⏳ |
| Multi-language support | ⏳ |

---

## 🤝 Contributing

Pull requests and feature proposals are welcome!

---

## 📜 License

MIT — free for commercial and personal use.
