"""
Level 3: LoRA Fine-Tuning Script using Unsloth

Fine-tunes llama3 on your labeled trading signal data.
Produces a LoRA adapter that can be merged and loaded into Ollama.

Requirements:
  pip install unsloth torch transformers datasets trl

Usage:
  python3 finetune_lora.py --data training_data.jsonl
  python3 finetune_lora.py --data training_data.jsonl --epochs 3 --output ./lora_model
"""

import argparse
import json
import os


def load_dataset(path: str):
    from datasets import Dataset
    records = []
    with open(path) as f:
        for line in f:
            records.append(json.loads(line.strip()))
    return Dataset.from_list(records)


def format_prompt(example: dict) -> dict:
    """Convert Alpaca-format to chat prompt for llama3."""
    text = (
        f"<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
        f"{example['instruction']}<|eot_id|>"
        f"<|start_header_id|>user<|end_header_id|>\n"
        f"{example['input']}<|eot_id|>"
        f"<|start_header_id|>assistant<|end_header_id|>\n"
        f"{example['output']}<|eot_id|>"
    )
    return {"text": text}


def run_finetune(data_path: str, output_dir: str, epochs: int, max_samples: int):
    try:
        from unsloth import FastLanguageModel
        import torch
        from trl import SFTTrainer
        from transformers import TrainingArguments
    except ImportError:
        print("Missing dependencies. Run:")
        print("  pip install unsloth torch transformers datasets trl")
        return

    print(f"Loading llama3 with LoRA (4-bit quantized)...")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name="unsloth/Meta-Llama-3-8B-Instruct-bnb-4bit",
        max_seq_length=2048,
        load_in_4bit=True,
    )

    model = FastLanguageModel.get_peft_model(
        model,
        r=16,                        # LoRA rank
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        lora_alpha=16,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
    )

    dataset = load_dataset(data_path)
    if max_samples and len(dataset) > max_samples:
        dataset = dataset.select(range(max_samples))
    dataset = dataset.map(format_prompt)

    print(f"Training on {len(dataset)} samples for {epochs} epochs...")
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=dataset,
        dataset_text_field="text",
        max_seq_length=2048,
        args=TrainingArguments(
            per_device_train_batch_size=2,
            gradient_accumulation_steps=4,
            warmup_steps=5,
            num_train_epochs=epochs,
            learning_rate=2e-4,
            fp16=not torch.cuda.is_bf16_supported(),
            bf16=torch.cuda.is_bf16_supported(),
            logging_steps=10,
            output_dir=output_dir,
            optim="adamw_8bit",
            save_strategy="epoch",
        ),
    )
    trainer.train()

    print(f"\nSaving LoRA adapter to {output_dir}...")
    model.save_pretrained(output_dir)
    tokenizer.save_pretrained(output_dir)

    # Also save merged model for Ollama
    merged_dir = os.path.join(output_dir, "merged")
    print(f"Merging and saving full model to {merged_dir}...")
    model.save_pretrained_merged(merged_dir, tokenizer, save_method="merged_16bit")
    print(f"\n✅  Fine-tuning complete!")
    print(f"   LoRA adapter : {output_dir}")
    print(f"   Merged model : {merged_dir}")
    print(f"\nNext step: create Ollama model with:")
    print(f"   ollama create trading-llm -f ../Modelfile")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="training_data.jsonl")
    parser.add_argument("--output", default="./lora_model")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--max-samples", type=int, default=0, help="Cap training samples (0 = all)")
    args = parser.parse_args()

    if not os.path.exists(args.data):
        print(f"Training data not found: {args.data}")
        print("Run export_training_data.py first.")
    else:
        run_finetune(args.data, args.output, args.epochs, args.max_samples)
