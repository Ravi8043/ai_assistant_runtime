# Module 02: LLM Integration, Providers & Structured Parsing

**Path**: `src/assist_runtime/llm/`  
**Purpose**: Encapsulates model communication, provider interfaces (Groq, Ollama), retry resilience with exponential backoff, timeout enforcement, and robust JSON extraction that handles reasoning models emitting `<think>` blocks.

---

## Architecture Diagram

```mermaid
graph LR
    Caller[Graph Node / Workflow] --> UnifiedLLMClient
    UnifiedLLMClient --> retry_async[retry_async loop]
    retry_async --> with_timeout[asyncio.wait_for timeout]
    with_timeout --> Provider["Provider (GroqClient | OllamaClient)"]
    Provider --> API["External API / Local Server"]
    API --> RawOutput[Raw Text Output]
    RawOutput --> StructuredOutputParser
    StructuredOutputParser --> CleanJSON[Validated Dictionary]
```

---

## File Breakdown

### 1. `src/assist_runtime/llm/client.py`
- **Purpose**: Unified entry point for all LLM calls across the agent graph and workflows.
- **Key Classes**:
  - `UnifiedLLMClient`: Wraps a configured provider (defaults to `GroqClient()`) with automatic timeout protection (`timeout=300`s) and exponential backoff retry logic (`retries=3`).
  - **Method**:
    - `async def generate(self, prompt: str, timeout: int = 300, retries: int = 3) -> str`: Executes the prompt through `retry_async` wrapping `with_timeout`.
- **Dependencies**: `assist_runtime.llm.providers.groq`, `assist_runtime.llm.providers.ollama`, `assist_runtime.llm.retry`, `assist_runtime.llm.timeout`.
- **Gotchas**: Defaults to `GroqClient`. To use local models without cloud APIs, instantiate or swap with `OllamaClient()`.

---

### 2. `src/assist_runtime/llm/core/base.py`
- **Purpose**: Defines the abstract base class that every LLM provider must satisfy.
- **Key Classes**:
  - `BaseLLM(ABC)`:
    - `@abstractmethod async def generate(self, prompt: str, **kwargs) -> str`: Standard async method signature for raw text generation.
- **Dependencies**: `abc`.

---

### 3. `src/assist_runtime/llm/core/types.py`
- **Status**: **Current stub (0 bytes)**.
- **Intended Purpose**: Placeholder for shared LLM typing (e.g. `LLMMessage`, `LLMResponse`, `ModelParameters`, token usage metrics). Currently, providers pass raw strings directly, and message structures are typed via LangChain's `HumanMessage` / `AIMessage`.

---

### 4. `src/assist_runtime/llm/providers/groq.py`
- **Purpose**: Cloud provider integration using Groq's high-speed inference engine.
- **Key Classes**:
  - `GroqClient(BaseLLM)`:
    - Initialized with `model="openai/gpt-oss-120b"` (or override via constructor).
    - Uses `langchain_groq.ChatGroq`.
    - Automatically calls `load_dotenv()` on module import to read `GROQ_API_KEY`.
    - `async def generate(self, prompt: str, temperature: float = 0.7, **kwargs) -> str`: Calls `client.ainvoke(prompt, temperature=temperature)` and extracts string content.
- **Dependencies**: `dotenv`, `langchain_groq`, `assist_runtime.llm.core.base`.
- **Gotchas**: Requires `GROQ_API_KEY` in environment variables or `.env`.

---

### 5. `src/assist_runtime/llm/providers/ollama.py`
- **Purpose**: Fully local, offline LLM provider using Ollama's native async Python client.
- **Key Classes**:
  - `OllamaClient(BaseLLM)`:
    - Initialized with `model="qwen3:8b"` (or local equivalent).
    - Uses `ollama.AsyncClient()`.
    - `async def generate(self, prompt: str, temperature: float = 0.7, **kwargs) -> str`: Calls `client.chat()` sending a single user message with `options={"temperature": temperature}` and returns `response["message"]["content"]`.
- **Dependencies**: `ollama`, `assist_runtime.llm.core.base`.
- **Gotchas**: Requires Ollama running locally (`localhost:11434`) and the specified model pulled beforehand (`ollama pull qwen3:8b`).

---

### 6. `src/assist_runtime/llm/retry.py`
- **Purpose**: Async exponential backoff retry utility for fault tolerance.
- **Key Functions**:
  - `async def retry_async(fn, retries: int = 3, backoff: float = 0.5)`:
    - Attempts execution of async callable `fn()`.
    - On failure, sleeps for `backoff * (2 ** attempt)` seconds.
    - If all attempts fail, re-raises the last caught exception.
- **Dependencies**: `asyncio`.

---

### 7. `src/assist_runtime/llm/timeout.py`
- **Purpose**: Async execution deadline guard.
- **Key Functions**:
  - `async def with_timeout(coro, timeout: int)`:
    - Wraps coroutine execution in `asyncio.wait_for(coro, timeout=timeout)`.
    - Prevents hanging connections or indefinite deadlocks on network calls.
- **Dependencies**: `asyncio`.

---

### 8. `src/assist_runtime/llm/parsing/structured.py`
- **Purpose**: Robust JSON extraction from LLM outputs, specifically hardened for reasoning models.
- **Key Classes**:
  - `StructuredOutputParser`:
    - `parse(text: str) -> dict | list | None`:
      1. **Strips `<think>...</think>` tags**: Reasoning models (e.g., DeepSeek R1, Qwen 2.5) emit internal reasoning tokens inside `<think>` blocks before their JSON payload. These are purged via regex `re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)`.
      2. **Extracts Markdown blocks**: Finds fenced code blocks matching ```(?:json)?\s*(\{.*?\})\s*```.
      3. **Raw `json.loads` fallback**: Attempts direct parsing of the raw string.
      4. **Delimited bracket fallback**: Locates the first `{` and last `}` and attempts parsing the sliced substring.
      5. Returns `None` if all four strategies fail.
- **Dependencies**: `json`, `re`.

---

### 9. `src/assist_runtime/llm/prompts/system.py` & `templates.py`
- **Status**: **Current stubs (0 bytes)**.
- **Context & Architecture Note**: While originally designated for prompt constants, system prompts were centralized into:
  - `assist_runtime.runtime.prompt_builder.PromptBuilder` (for workflows and repository summarization).
  - Node-local constants in `assist_runtime.graph.nodes.planner` (`_INITIAL_PLAN_PROMPT`, `_REPLAN_PROMPT`), `reflection.py` (`_REFLECTION_PROMPT`), and `responder.py` (`_RESPONDER_PROMPT`).
