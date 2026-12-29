# AMBROSE — Your Personal Intelligence

> *"Good morning, Sir. AMBROSE is online. How may I assist you today?"*

AMBROSE is an elite personal autonomous AI assistant inspired by JARVIS from Marvel's Iron Man. Designed specifically for Windows 11 with dedicated NVIDIA GPU acceleration, AMBROSE provides sophisticated, conversational intelligence with an unwavering commitment to local privacy and security.

---

## 1. System Architecture

AMBROSE employs a hybrid, privacy-first architecture with an explicit model router:

```
┌─────────────────────────────────────────────────────────────┐
│                       AMBROSE UI                            │
│    Next.js 16 Web Dashboard  /  Tauri 2 Windows Desktop     │
└──────────────────────────────┬──────────────────────────────┘
                               │ HTTP / JSON
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                    FastAPI Backend (127.0.0.1)              │
│  - AmbroseAgent Orchestration & SQLite Session Memory       │
│  - Personality Engine (JARVIS Gentleman Demeanor)           │
│  - Phase 1 Security Boundary & Secret Redaction             │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                     Explicit Model Router                   │
│  • Local First: Ollama is the default & preferred engine    │
│  • Privacy Lock: Sensitive data NEVER dispatched to Cloud   │
│  • No Silent Switching: Fallback disabled by default        │
└──────────────┬──────────────────────────────┬───────────────┘
               │                              │
               ▼                              ▼
    ┌──────────────────────┐      ┌──────────────────────┐
    │     Local Ollama     │      │     Cloud OpenAI     │
    │  (127.0.0.1:11434)   │      │ (Explicit Consent)   │
    │  RTX 4050 6GB VRAM   │      │ Backend-only Secrets │
    └──────────────────────┘      └──────────────────────┘
```

---

## 2. Hardware Inspection & Local AI Optimization

- **Detected GPU**: `NVIDIA GeForce RTX 4050 Laptop GPU`
- **Total Dedicated VRAM**: `6141 MiB` (~6.0 GB)
- **Available VRAM**: `~5921 MiB`
- **Driver Version**: `581.86`

### Model Recommendations for 6GB VRAM:

In accordance with Phase 1 protocols, models are not automatically downloaded. Once you confirm your preference, download your chosen model in PowerShell:

| Model | Parameters | Required VRAM | Status | PowerShell Command |
|---|---|---|---|---|
| **Llama 3.2** | 3.2B | ~2.1 GB | **Recommended (Snappy)** | `ollama run llama3.2:3b` |
| **Qwen 2.5** | 7.6B | ~4.7 GB | **Recommended (Deep Reasoning)** | `ollama run qwen2.5:7b` |
| **Phi-3.5** | 3.8B | ~2.4 GB | **Recommended (Math & Logic)** | `ollama run phi3.5:3.8b` |
| **Llama 3.1** | 8.0B (Q4) | ~5.1 GB | Fits (High VRAM load) | `ollama run llama3.1:8b` |
| **Mixtral** | 46.7B | ~26 GB | Exceeds VRAM (CPU offload required) | N/A |

---

## 3. Technology Stack

- **Backend**: Python 3.12, FastAPI, OpenAI Agents SDK, Pydantic, SQLite (aiosqlite), uv dependency manager
- **Local AI**: Ollama (127.0.0.1:11434)
- **Cloud AI**: OpenAI API (isolated strictly to backend environment variables)
- **Frontend**: Next.js 16, React 19, TypeScript, Tailwind CSS
- **Desktop**: Tauri 2 Windows shell
- **Code Quality**: pytest, Ruff, TypeScript compiler

---

## 4. Security & Privacy Guarantees (Phase 1)

1. **Network Boundary**: Backend is strictly bound to `127.0.0.1`.
2. **Privacy Guard**: User messages containing API keys, passwords, bearer tokens, or sensitive patterns are prevented from reaching cloud providers and automatically locked to local Ollama.
3. **No Silent Switching**: If local Ollama is offline, AMBROSE returns a polite, informative diagnostic rather than quietly routing private data to third-party cloud servers.
4. **Phase 1 Prohibitions**: Arbitrary shell execution, unrestricted file deletion, SSH/remote execution, self-modifying code, and credential dumping are strictly disabled.

---

## 5. Quickstart Guide

### Prerequisites
- Windows 11
- Ollama installed (`ollama.exe`)
- Python 3.12 (managed via `uv`)
- Node.js v24+ and `pnpm`

### 1. Start Local Intelligence (Ollama)
Ensure the Ollama service is active. To pull the recommended 3B model:
```powershell
ollama run llama3.2:3b
```

### 2. Launch Backend (FastAPI)
```powershell
cd backend
# Virtual environment is already pre-configured with Python 3.12 via uv
.venv\Scripts\activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
API Health Check: `http://127.0.0.1:8000/api/health`

### 3. Launch Frontend (Next.js Dashboard)
In a new terminal:
```powershell
cd frontend
pnpm dev
```
Open [http://localhost:3000](http://localhost:3000) in your browser.

### 4. Running Desktop Shell (Tauri 2)
```powershell
cd desktop
pnpm tauri dev
```
*(Requires the Rust toolchain `rustup` for native compilation).*

---

## 6. Running Tests & Code Verification

### Backend Tests (pytest)
```powershell
& "backend\.venv\Scripts\pytest.exe" backend/tests -v
```

### Linter (Ruff)
```powershell
& "backend\.venv\Scripts\ruff.exe" check backend
```

### Frontend Build & Type Check
```powershell
cd frontend
pnpm build
```

