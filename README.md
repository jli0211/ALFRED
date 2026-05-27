# ALFRED
**A**utonomous **L**ocal **F**ramework for **R**easoning and **E**xecution **D**aemon

A local AI assistant powered by [Ollama](https://ollama.com), running entirely on your machine — no cloud, no API keys, no data leaving your device.

---

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com/download) installed and running
- macOS (app control features are macOS-only)

---

## Installation

**1. Clone the repo**
```bash
git clone https://github.com/yourusername/ALFRED.git
cd ALFRED
```

**2. Create and activate a virtual environment**
```bash
python -m venv venv
source venv/bin/activate
```

**3. Install dependencies**
```bash
pip install -r requirements.txt
```

**4. Pull the model**
```bash
ollama pull llama3
```

**5. Start Ollama** (in a separate terminal)
```bash
ollama serve
```

**6. Run ALFRED**
```bash
python main.py
```

---

## Usage

Just talk to ALFRED naturally:

| What you say | What happens |
|---|---|
| `open Spotify` | Opens the Spotify app |
| `close Safari` | Closes the Safari app |
| `how's the weather?` | Chat response via LLM |
| `exit` / `quit` / `bye` | Shuts down ALFRED |

---

## Project Structure

```
ALFRED/
├── main.py              # Entry point
├── brain/
│   ├── llm.py           # Ollama LLM interface
│   └── planner.py       # Intent detection & routing
└── tools/
    └── apps.py          # App open/close utilities
```

---

## Configuration

You can change the model in `main.py`:
```python
llm = LLM("llama3")  # swap for any model you have pulled
```

To see available models:
```bash
ollama list
```

---

## Notes

- App control (`open`/`close`) uses macOS-native commands and AppleScript
- Conversation history is kept in memory for the duration of the session
- ALFRED runs fully offline — Ollama handles all inference locally