# Offline Model Directory

Place your local/offline model files here (e.g. GGUF models for llama.cpp, Ollama models, etc.).

## Example structure

```
desktop/models/
  llama-3.1-8b.Q4_K_M.gguf
  codellama-7b.Q4_K_M.gguf
```

## Configuration

The backend is configured to use an **OpenAI-compatible local endpoint** (e.g. Ollama) by default:

- **Enabled:** `LOCAL_MODEL_ENABLED=true` (in `backend/app/core/config.py`)
- **Base URL:** `http://localhost:11434/v1`
- **Default model:** `llama3`

If you're using Ollama, install it and pull a model:

```bash
# Install Ollama: https://ollama.com
ollama pull llama3
```

Then start Ollama (`ollama serve`) and the app will connect to it automatically. If Ollama isn't running, the app falls back to the mock responder.

If you're using a local GGUF file directly, point a local inference server (e.g. `llama.cpp` server, `text-generation-inference`, or Ollama) at the model file in this folder and set `LOCAL_MODEL_BASE_URL` to that server's endpoint.
