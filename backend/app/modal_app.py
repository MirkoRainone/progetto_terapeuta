import json
import modal

# 1. Immagine con CUDA reale e llama-cpp-python compilato per GPU (T4 = arch 75)
image = (
    modal.Image.from_registry("nvidia/cuda:12.4.0-runtime-ubuntu22.04", add_python="3.11")
    .apt_install("libgomp1")
    .pip_install(
        "llama-cpp-python",
        "huggingface_hub",
        "pydantic",
        "fastapi[standard]",
        extra_index_url="https://abetlen.github.io/llama-cpp-python/whl/cu124",
    )
)

app = modal.App("terapeuta-llm-service")

# Volume persistente: il modello si scarica una sola volta
volume = modal.Volume.from_name("model-cache", create_if_missing=True)

from pydantic import BaseModel
from typing import List, Dict


class GenerationRequest(BaseModel):
    system_prompt: str
    messages_history: List[Dict[str, str]]
    user_message: str


MAX_HISTORY_MESSAGES = 6  # ultimi N messaggi: meno prompt = risposta piu' rapida e completa


@app.cls(
    gpu="T4",
    image=image,
    volumes={"/cache": volume},
    timeout=600,
    scaledown_window=120,  # 2 min di attesa dopo l'ultima richiesta (poi si spegne e non paghi)
)
class TerapeutaModel:
    @modal.enter()
    def load_model(self):
        import os
        from huggingface_hub import hf_hub_download
        from llama_cpp import Llama

        repo_id = "Kokkino11/terapeuta-llama3-gguf"
        filename = "terapeuta.gguf"
        model_dir = "/cache/models"

        os.makedirs(model_dir, exist_ok=True)
        model_path = os.path.join(model_dir, filename)

        if not os.path.exists(model_path):
            print("Scaricamento del GGUF da Hugging Face...")
            hf_hub_download(repo_id=repo_id, filename=filename, local_dir=model_dir)
            volume.commit()  # rende persistente il file nel Volume
            print("Scaricamento completato")

        self.llm = Llama(
            model_path=model_path,
            n_ctx=4096,
            n_gpu_layers=-1,
            n_batch=512,
            flash_attn=True,
            chat_format="llama-3",  # template esplicito: evita che usi quello sbagliato e non si fermi mai
            verbose=True,  # al primo deploy controlla nei log "offloaded ... layers to GPU"; poi metti False
        )
        print("Modello pronto")

    @modal.fastapi_endpoint(method="POST")
    def generate(self, req: GenerationRequest):
        from fastapi.responses import StreamingResponse

        messages = [{"role": "system", "content": req.system_prompt}]
        messages.extend(req.messages_history[-MAX_HISTORY_MESSAGES:])
        messages.append({"role": "user", "content": req.user_message})

        def event_stream():
            for chunk in self.llm.create_chat_completion(
                messages=messages,
                temperature=0.7,
                top_p=0.9,
                repeat_penalty=1.15,
                stop=["<|eot_id|>"],
                max_tokens=1536,
                stream=True,
            ):
                delta = chunk["choices"][0]["delta"].get("content")
                if delta:
                    yield f"data: {json.dumps({'token': delta})}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )