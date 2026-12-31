"""Settings shared by all scripts. Change the model here."""
from pathlib import Path

# Name of the model exactly as shown by `ollama list`.
MODEL = "qwen3:1.7b"

# The four labels Percy uses.
LABELS = ["urgent", "action", "fyi", "noise"]

# Mail bodies longer than this are cut, so the prompt fits into the model's memory.
MAX_BODY_CHARS = 3000

# Labelled mails used by evaluate.py when no --data is given: 150 real + 50 synthetic
# (built by dataset/build_mixed.py).
DATASET_DIR = Path(__file__).resolve().parents[2] / "dataset"
DEFAULT_DATA = [DATASET_DIR / "mixed" / "emails.json"]

# Where evaluate.py saves its result files.
RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"
