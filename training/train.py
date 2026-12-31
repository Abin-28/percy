"""Step 2, on Google Colab: train Qwen3-1.7B with LoRA (called by percy_lora.ipynb).

LoRA leaves the model as it is and trains a small extra part. At the end, both are merged into one
model in the folder "merged".
"""
import argparse
import json

import torch
from peft import LoraConfig, get_peft_model
from transformers import (AutoModelForCausalLM, AutoTokenizer, DataCollatorForSeq2Seq, Trainer,
                          TrainingArguments, set_seed)

MAX_TOKENS = 4096   # Percy gives the model the same space
IGNORE = -100       # the model is not graded on these tokens


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Qwen/Qwen3-1.7B")
    parser.add_argument("--epochs", type=int, default=3, help="how often the model sees every mail")
    args = parser.parse_args()
    set_seed(42)

    has_gpu = torch.cuda.is_available()
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.float16 if has_gpu else torch.float32)
    model.config.use_cache = False
    model.enable_input_require_grads()  # needed to save memory with gradient_checkpointing
    model = get_peft_model(model, LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    model.print_trainable_parameters()

    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir="checkpoints", num_train_epochs=args.epochs, learning_rate=2e-4,
            per_device_train_batch_size=1, per_device_eval_batch_size=1,
            gradient_accumulation_steps=8,  # learn after every 8 mails
            gradient_checkpointing=True, fp16=has_gpu, warmup_steps=20, logging_steps=10,
            eval_strategy="epoch", save_strategy="epoch", save_total_limit=1,
            load_best_model_at_end=True,  # stop the model from learning the mails by heart
            prediction_loss_only=True, report_to="none"),
        train_dataset=read_examples("train.jsonl", tokenizer),
        eval_dataset=read_examples("validation.jsonl", tokenizer),
        data_collator=DataCollatorForSeq2Seq(tokenizer, label_pad_token_id=IGNORE))
    print("Before the training:", trainer.evaluate())
    trainer.train()
    print("Best validation loss:", trainer.state.best_metric)

    model.merge_and_unload().save_pretrained("merged")
    tokenizer.save_pretrained("merged")
    print('Saved in the folder "merged"')


def read_examples(file: str, tokenizer) -> list[dict]:
    """Turn questions and answers into tokens. Only the answer counts for the learning."""
    examples = []
    with open(file, encoding="utf-8") as lines:
        for line in lines:
            pair = json.loads(line)
            question = tokenizer(pair["question"], add_special_tokens=False)["input_ids"]
            answer = tokenizer(pair["answer"], add_special_tokens=False)["input_ids"]
            if len(question) + len(answer) > MAX_TOKENS:
                print("Skipped a mail that is too long")
                continue
            examples.append({"input_ids": question + answer,
                             "attention_mask": [1] * (len(question) + len(answer)),
                             "labels": [IGNORE] * len(question) + answer})
    print(f"{file}: {len(examples)} examples")
    return examples


if __name__ == "__main__":
    main()
