# Project instructions (persistent)

## Standing rules
- **Never build anything the user has not explicitly asked for.** Do not add features, files, endpoints, or UI beyond the current request.
- Do not delete the API keys or the Qwen `.gguf` model.

## Aura — current build spec (as given by the user)
- Backend uses **llama-cpp-python** for the local `.gguf` model.
- The local model is **NOT loaded at startup** — loaded lazily only when needed.
- Chat UI follows the provided `aura.html` design.
- A chat message is sent to **one model at a time**.
- If that model fails (e.g. free-tier/rate limit), the message is sent to the **next** online model, and so on.
- If there is no wifi / all online models fail, fall back to the local **Qwen `.gguf`** model.