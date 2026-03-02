# Dataset Pipeline

Collects, cleans, and formats training data for fine-tuning Qwen2.5 7B
on Python web development (Django, FastAPI, Flask) with a focus on
security best practices.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Fill in `.env`:
```
GITHUB_TOKEN=        # github.com/settings/tokens (read-only)
HF_TOKEN=            # huggingface.co/settings/tokens
GROQ_API_KEY=        # console.groq.com (free)
```

## Run

```bash
# Full pipeline
python main.py

# Individual stages
python main.py --stage collect
python main.py --stage clean
python main.py --stage dedupe
python main.py --stage generate --backend groq     # or ollama
python main.py --stage validate
python main.py --stage merge
```

**Note:** After activating the venv, use `python` (not `python3`). If running without venv activation, use `./venv/bin/python` instead.

## Inspect your data at any stage

```bash
python -m utils.inspect_dataset data/final/train.jsonl
python -m utils.inspect_dataset data/final/train.jsonl --examples
```

## Output

`data/final/train.jsonl` and `data/final/eval.jsonl` — ready for training.

## Pipeline stages

```
raw/github/*.jsonl
      ↓ cleaner.py         → processed/*_clean.jsonl
      ↓ deduplicator.py    → processed/*_deduped.jsonl
      ↓ instruction_generator.py (Groq/Ollama)
                           → final/*_instructions.jsonl

raw/docs/*.jsonl
      ↓ instruction_generator.py (rule-based, no LLM)
                           → final/*_qa.jsonl

raw/stackoverflow/*.jsonl
      ↓ instruction_generator.py (reformat only)
                           → final/*_formatted.jsonl

All final/*.jsonl
      ↓ quality_filter.py  → final/*_validated.jsonl
      ↓ merge              → final/train.jsonl + final/eval.jsonl
```