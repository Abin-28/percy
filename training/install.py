"""Step 3, on the laptop: add the trained model to Ollama under the name percy-1.7b.

Put percy-1.7b.gguf from Google Colab into this folder. Then run from the project folder:
    python -m training.install
"""
import re
import subprocess
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
BASE, NAME = "qwen3:1.7b", "percy-1.7b"
MODEL_FILE = FOLDER / f"{NAME}.gguf"


def main() -> None:
    if not MODEL_FILE.exists():
        raise SystemExit(f"Please put {MODEL_FILE.name} into the folder {FOLDER} first.")
    # Take over all settings of the normal model and only exchange the model itself.
    settings = subprocess.run(["ollama", "show", BASE, "--modelfile"], capture_output=True,
                              text=True, encoding="utf-8", check=True).stdout
    recipe = FOLDER / "Modelfile"
    recipe.write_text(use_our_model(settings), encoding="utf-8")
    subprocess.run(["ollama", "create", NAME, "-f", str(recipe)], check=True)
    print(f"\nDone. Test it with: python -m evaluation.evaluate --model {NAME}")


def use_our_model(settings: str) -> str:
    return re.sub(r"^FROM .*$", f"FROM ./{MODEL_FILE.name}", settings, count=1, flags=re.M)


if __name__ == "__main__":
    main()
