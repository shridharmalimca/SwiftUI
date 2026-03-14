"""
Fine-Tune via Ollama Modelfile

Generates an Ollama Modelfile that bakes confirmed training patterns
into the model as MESSAGE pairs (system-level few-shot examples).
This creates a custom model variant that remembers your training data
without needing prompt injection at query time.

Usage:
  python3 fine_tune.py              # generate Modelfile + create model
  python3 fine_tune.py --dry-run    # just print the Modelfile
"""

import os
import subprocess
import sys
from datetime import datetime
from typing import Optional

import signal_db
import config

_MODELFILE_DIR = os.path.join(os.path.dirname(__file__), ".modelfiles")
_CUSTOM_MODEL_PREFIX = "trading-"


def get_confirmed_labels(min_confidence: float = 0.0) -> list[dict]:
    """Get all confirmed (reviewed) price action labels."""
    all_labels = signal_db.get_all_labels(confirmed_only=True)
    if min_confidence > 0:
        all_labels = [l for l in all_labels if (l.get("confidence") or 0) >= min_confidence]
    return all_labels


def build_training_messages(labels: list[dict]) -> list[dict]:
    """
    Convert confirmed labels into user/assistant MESSAGE pairs.
    Each label becomes a training example that teaches the model
    what patterns look like and whether they were correct.
    """
    messages = []

    # Group by correct vs incorrect for balanced training
    correct = [l for l in labels if l.get("user_correct") == 1]
    incorrect = [l for l in labels if l.get("user_correct") == 0]

    for l in correct:
        user_msg = _label_to_user_prompt(l)
        assistant_msg = _label_to_correct_response(l)
        messages.append({"role": "user", "content": user_msg})
        messages.append({"role": "assistant", "content": assistant_msg})

    # Also include incorrect examples so model learns what NOT to do
    for l in incorrect:
        user_msg = _label_to_user_prompt(l)
        assistant_msg = _label_to_incorrect_response(l)
        messages.append({"role": "user", "content": user_msg})
        messages.append({"role": "assistant", "content": assistant_msg})

    return messages


def _label_to_user_prompt(l: dict) -> str:
    return (
        f"At {l.get('candle_time', '?')}, price was {l.get('price_at_detect', 0):.2f} "
        f"near {l.get('level_name', '?')} level ({l.get('level_price', 0):.2f}). "
        f"Pattern detected: {l.get('label_type', '?')} with {l.get('direction', '?')} direction. "
        f"What is the correct classification and action?"
    )


def _label_to_correct_response(l: dict) -> str:
    desc = l.get("description", "")
    notes = l.get("user_notes", "")
    return (
        f"This is a CORRECT {l.get('label_type', '?')} pattern at {l.get('level_name', '?')}. "
        f"{desc} "
        f"Confidence: {(l.get('confidence', 0) * 100):.0f}%. "
        f"Direction: {l.get('direction', 'N/A')}. "
        + (f"Trader notes: {notes}" if notes else "")
    )


def _label_to_incorrect_response(l: dict) -> str:
    desc = l.get("description", "")
    notes = l.get("user_notes", "")
    return (
        f"WARNING: This appeared to be a {l.get('label_type', '?')} at {l.get('level_name', '?')}, "
        f"but it was INCORRECTLY classified. {desc} "
        f"The pattern did not hold. "
        + (f"Reason: {notes}" if notes else "Avoid similar false signals.")
    )


def generate_modelfile(base_model: str = None, labels: list[dict] = None) -> str:
    """
    Generate an Ollama Modelfile string.
    Uses the base model + system prompt + training MESSAGE pairs.
    """
    if base_model is None:
        base_model = config.OLLAMA_MODEL

    if labels is None:
        labels = get_confirmed_labels()

    messages = build_training_messages(labels)

    from ollama_agent import SYSTEM_PROMPT

    lines = [
        f"FROM {base_model}",
        "",
        "# Trading LLM — Fine-tuned with confirmed price action patterns",
        f"# Generated: {datetime.now().isoformat()}",
        f"# Training examples: {len(labels)} ({sum(1 for l in labels if l.get('user_correct') == 1)} correct, "
        f"{sum(1 for l in labels if l.get('user_correct') == 0)} incorrect)",
        "",
        "PARAMETER temperature 0.3",
        "PARAMETER top_p 0.9",
        "PARAMETER num_ctx 4096",
        "",
        f'SYSTEM """{SYSTEM_PROMPT}"""',
        "",
    ]

    # Add training messages
    for msg in messages:
        role = msg["role"].upper()
        content = msg["content"].replace('"', '\\"')
        lines.append(f'MESSAGE {role.lower()} """{content}"""')

    return "\n".join(lines)


def create_custom_model(base_model: str = None, model_name: str = None) -> dict:
    """
    Generate Modelfile, save it, and run `ollama create` to build the custom model.
    Returns status dict with model_name, num_examples, etc.
    """
    if base_model is None:
        base_model = config.OLLAMA_MODEL

    labels = get_confirmed_labels()
    if not labels:
        return {
            "status": "error",
            "message": "No confirmed training labels found. "
                       "Go to Training tab and mark patterns as correct/incorrect first.",
            "num_examples": 0,
        }

    modelfile_content = generate_modelfile(base_model, labels)

    # Save Modelfile
    os.makedirs(_MODELFILE_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if model_name is None:
        model_name = f"{_CUSTOM_MODEL_PREFIX}{base_model}"
    modelfile_path = os.path.join(_MODELFILE_DIR, f"Modelfile_{timestamp}")

    with open(modelfile_path, "w") as f:
        f.write(modelfile_content)

    # Run ollama create
    try:
        result = subprocess.run(
            ["ollama", "create", model_name, "-f", modelfile_path],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode != 0:
            return {
                "status": "error",
                "message": f"ollama create failed: {result.stderr}",
                "num_examples": len(labels),
                "modelfile_path": modelfile_path,
            }

        # Update config to use the new model
        config.OLLAMA_MODEL = model_name

        n_correct = sum(1 for l in labels if l.get("user_correct") == 1)
        n_incorrect = sum(1 for l in labels if l.get("user_correct") == 0)

        return {
            "status": "success",
            "model_name": model_name,
            "base_model": base_model,
            "num_examples": len(labels),
            "num_correct": n_correct,
            "num_incorrect": n_incorrect,
            "modelfile_path": modelfile_path,
            "message": f"Custom model '{model_name}' created with {len(labels)} training examples "
                       f"({n_correct} correct, {n_incorrect} incorrect). "
                       f"Model is now active.",
        }
    except FileNotFoundError:
        return {
            "status": "error",
            "message": "ollama command not found. Make sure Ollama is installed.",
            "num_examples": len(labels),
            "modelfile_path": modelfile_path,
        }
    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "message": "Model creation timed out (300s). Try with fewer examples.",
            "num_examples": len(labels),
        }


# ── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    args = sys.argv[1:]
    dry_run = "--dry-run" in args

    labels = get_confirmed_labels()
    print(f"Found {len(labels)} confirmed labels")

    if dry_run:
        print("\n" + generate_modelfile(labels=labels))
    else:
        result = create_custom_model()
        print(result["message"])
