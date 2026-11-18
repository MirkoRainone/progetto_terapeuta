"""
Fine-tuning Llama 3.1 8B (Unsloth + LoRA) su GPU Modal, con salvataggio su Hugging Face.

Uso:
  modal run modal_train.py --dataset dataset_1000.jsonl --smoke
      # prova veloce (5 step) con export GGUF, SENZA push su HF
  modal run modal_train.py --dataset dataset_1000.jsonl --smoke --push-smoke
      # come sopra, ma carica anche su HF (utile per verificare il token)
  modal run --detach modal_train.py --dataset dataset_1000.jsonl
      # addestramento completo + push su HF
  modal run --detach modal_train.py --dataset dataset_1000.jsonl --no-push
      # addestramento completo, solo volume Modal

Cosa finisce su HF (repo HF_REPO_ID):
  - terapeuta.gguf        -> modello quantizzato q4_k_m per llama-cpp-python
  - lora_terapeuta/       -> adapter LoRA + tokenizer
L'adapter viene caricato subito dopo il training, PRIMA dell'export GGUF:
se l'export fallisce non perdi il lavoro.
"""
import modal

APP_NAME = "terapeuta-train"
GPU = "A10G"              # alternative: "L4" (più economica), "L40S" / "A100" (più veloci)
VOLUME_NAME = "terapeuta-vol"
HF_SECRET_NAME = "huggingface-secret"   # deve contenere HF_TOKEN con permesso di SCRITTURA
HF_REPO_ID = "Kokkino11/terapeuta-llama3-gguf"
HF_PRIVATE = True         # metti False se vuoi il repo pubblico

app = modal.App(APP_NAME)
vol = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "build-essential", "cmake", "curl", "libcurl4-openssl-dev")
    .pip_install(
        "unsloth",
        "huggingface_hub>=0.34.0,<1.0",
        "hf_transfer",
    )
    .env({"HF_HOME": "/vol/hf_cache", "HF_HUB_ENABLE_HF_TRANSFER": "1"})
)


@app.function(
    gpu=GPU,
    image=image,
    volumes={"/vol": vol},
    secrets=[modal.Secret.from_name(HF_SECRET_NAME)],
    timeout=3 * 60 * 60,
)
def train(dataset_text: str, smoke: bool = False, export_gguf: bool = True, push_to_hub: bool = True):
    # unsloth va importato PRIMA di transformers/trl
    import os, glob, shutil, json, random
    from unsloth import FastLanguageModel
    from unsloth.chat_templates import train_on_responses_only

    import torch
    from datasets import load_dataset
    from trl import SFTTrainer, SFTConfig
    from transformers import EarlyStoppingCallback

    SEED = 3407
    random.seed(SEED)
    max_seq_length = 2048

    os.makedirs("/tmp/work", exist_ok=True)
    os.chdir("/tmp/work")

    # Stato del caricamento su HF (finisce nel risultato finale)
    hf = {"repo": HF_REPO_ID if push_to_hub else None, "adapter": False, "gguf": False, "errori": []}

    def hf_upload(label, fn):
        """Esegue un upload su HF senza far crollare il run se fallisce."""
        if not push_to_hub:
            return
        try:
            from huggingface_hub import HfApi
            api = HfApi(token=os.environ["HF_TOKEN"])
            api.create_repo(repo_id=HF_REPO_ID, exist_ok=True, private=HF_PRIVATE)
            fn(api)
            hf[label] = True
            print(f"[HF] {label} caricato su https://huggingface.co/{HF_REPO_ID}")
        except Exception as e:  # noqa: BLE001
            hf["errori"].append(f"{label}: {e}")
            print(f"[HF] ERRORE upload {label}: {e}")

    # ---------- Modello ----------
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name="unsloth/Meta-Llama-3.1-8B-Instruct-bnb-4bit",
        max_seq_length=max_seq_length,
        dtype=None,
        load_in_4bit=True,
    )
    model = FastLanguageModel.get_peft_model(
        model,
        r=32,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        lora_alpha=32,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=SEED,
    )

    # ---------- Dataset ----------
    with open("/tmp/work/dataset.jsonl", "w", encoding="utf-8") as f:
        f.write(dataset_text)
    dataset = load_dataset("json", data_files="/tmp/work/dataset.jsonl", split="train")

    def formatta(examples):
        # Il template Llama 3 inserisce già <|begin_of_text|>, il tokenizer ne aggiunge un altro:
        # lo togliamo qui per avere un solo BOS.
        return {"text": [
            tokenizer.apply_chat_template(m, tokenize=False, add_generation_prompt=False)
            .removeprefix(tokenizer.bos_token)
            for m in examples["messages"]
        ]}

    dataset = dataset.map(formatta, batched=True)
    dataset = dataset.filter(lambda ex: len(tokenizer(ex["text"]).input_ids) <= max_seq_length)
    split = dataset.train_test_split(test_size=0.1, seed=SEED)
    train_ds, eval_ds = split["train"], split["test"]
    print(f"Train: {len(train_ds)} | Validazione: {len(eval_ds)}")

    # ---------- Trainer ----------
    eval_every = 5 if smoke else 30
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        callbacks=[EarlyStoppingCallback(early_stopping_patience=3)],
        args=SFTConfig(
            dataset_text_field="text",
            max_seq_length=max_seq_length,
            dataset_num_proc=2,
            packing=False,
            per_device_train_batch_size=2,
            per_device_eval_batch_size=2,
            gradient_accumulation_steps=4,
            num_train_epochs=3,
            max_steps=5 if smoke else -1,
            learning_rate=1e-4,
            lr_scheduler_type="cosine",
            warmup_ratio=0.05,
            weight_decay=0.01,
            optim="adamw_8bit",
            fp16=not torch.cuda.is_bf16_supported(),
            bf16=torch.cuda.is_bf16_supported(),
            logging_steps=5,
            eval_strategy="steps",
            eval_steps=eval_every,
            save_strategy="steps",
            save_steps=eval_every,
            save_total_limit=2,
            load_best_model_at_end=True,
            metric_for_best_model="eval_loss",
            greater_is_better=False,
            seed=SEED,
            output_dir="/vol/outputs",
            report_to="none",
        ),
    )
    trainer = train_on_responses_only(
        trainer,
        instruction_part="<|start_header_id|>user<|end_header_id|>\n\n",
        response_part="<|start_header_id|>assistant<|end_header_id|>\n\n",
    )

    # ---------- Training ----------
    stats = trainer.train()
    eval_metrics = trainer.evaluate()
    print("Train:", stats.metrics)
    print("Eval:", eval_metrics)

    # ---------- Salvataggio adapter LoRA (volume + Hugging Face) ----------
    lora_dir = "/vol/lora_terapeuta"
    model.save_pretrained(lora_dir)
    tokenizer.save_pretrained(lora_dir)
    vol.commit()

    hf_upload("adapter", lambda api: api.upload_folder(
        folder_path=lora_dir, path_in_repo="lora_terapeuta", repo_id=HF_REPO_ID,
    ))

    # ---------- Test qualitativo ----------
    FastLanguageModel.for_inference(model)

    def genera(messages, max_new_tokens=300):
        inputs = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True,
            return_tensors="pt", return_dict=True,
        ).to("cuda")
        out = model.generate(
            **inputs, max_new_tokens=max_new_tokens, do_sample=True,
            temperature=0.7, top_p=0.9, repetition_penalty=1.1, use_cache=True,
        )
        return tokenizer.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)

    samples = []
    for i in range(min(3, len(eval_ds))):
        msgs = eval_ds[i]["messages"]
        samples.append({
            "utente": msgs[-2]["content"],
            "modello": genera(msgs[:-1]),
            "riferimento": msgs[-1]["content"],
        })
    for s in samples:
        print("\nUTENTE:", s["utente"], "\nMODELLO:", s["modello"], "\nRIFERIMENTO:", s["riferimento"])

    # ---------- Export GGUF (anche in modalità smoke, per testare la catena) ----------
    gguf_path = None
    if export_gguf:
        model.save_pretrained_gguf("gguf_out", tokenizer, quantization_method="q4_k_m")
        found = glob.glob("/tmp/work/**/*.gguf", recursive=True) + glob.glob("/tmp/unsloth_saves/**/*.gguf", recursive=True)
        q4 = [p for p in found if "q4_k_m" in p.lower()]
        chosen = (q4 or found or [None])[0]
        if chosen is None:
            raise FileNotFoundError("Nessun file .gguf generato.")
        gguf_path = "/vol/terapeuta.gguf"
        shutil.copy(chosen, gguf_path)
        print(f"GGUF salvato in {gguf_path} ({os.path.getsize(gguf_path) / 1024**3:.2f} GB)")
        vol.commit()

        hf_upload("gguf", lambda api: api.upload_file(
            path_or_fileobj=gguf_path, path_in_repo="terapeuta.gguf", repo_id=HF_REPO_ID,
        ))

    result = {
        "train": stats.metrics, "eval": eval_metrics, "samples": samples,
        "gguf": gguf_path, "hf": hf,
    }
    with open("/vol/last_run.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    vol.commit()
    return result


@app.local_entrypoint()
def main(
    dataset: str = "dataset_1000.jsonl",
    smoke: bool = False,
    no_gguf: bool = False,
    no_push: bool = False,
    push_smoke: bool = False,
):
    with open(dataset, "r", encoding="utf-8") as f:
        dataset_text = f.read()
    print(f"Dataset locale: {dataset} ({len(dataset_text.splitlines())} righe)")

    # Il push è attivo di default; in modalità smoke solo se lo chiedi con --push-smoke
    push = (not no_push) and (not smoke or push_smoke)

    result = train.remote(
        dataset_text=dataset_text,
        smoke=smoke,
        export_gguf=not no_gguf,
        push_to_hub=push,
    )
    print("\nEval loss finale:", result["eval"].get("eval_loss"))
    print("GGUF:", result["gguf"])
    hf = result["hf"]
    if hf["repo"]:
        print(f"HF: https://huggingface.co/{hf['repo']} | adapter={hf['adapter']} gguf={hf['gguf']}")
        for err in hf["errori"]:
            print("HF errore:", err)
    else:
        print("HF: nessun push (smoke o --no-push)")