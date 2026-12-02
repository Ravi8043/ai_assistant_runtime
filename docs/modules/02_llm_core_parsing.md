# Module 02: LLM Providers and Structured Parsing

**Path:** `src/assist_runtime/llm/`

`UnifiedLLMClient` keeps the existing `generate(prompt) -> str` API and adds typed `generate_result` responses, streaming, timeout handling, transient-only retries, and optional provider fallback. Provider choice, models, retry count, and timeout come from validated `RuntimeSettings`.

```mermaid
graph LR
    Caller --> UnifiedLLMClient
    UnifiedLLMClient --> Primary[Groq or Ollama]
    Primary -->|transient failure| Fallback[Optional other provider]
    UnifiedLLMClient --> StructuredOutputParser
```

Groq remains the default and reads `GROQ_API_KEY` from the environment. Ollama uses the configured host or its local default. Fallback is attempted only for transient failures. Streaming retries/falls back before the first token; after output starts, errors propagate to avoid silently duplicating partial text. Non-streaming providers still work through `stream()` by yielding their completed response.

`LLMResponse` carries text, provider, model, and optional usage metadata. `retry_async` uses capped exponential backoff with jitter and does not retry permanent validation/authentication failures. `with_timeout` bounds each request. `StructuredOutputParser` removes reasoning blocks, parses fenced or raw JSON, and validates results against caller-supplied Pydantic schemas where used.

```python
client = UnifiedLLMClient(settings=settings)
result = await client.generate_result("...", temperature=0.2)
text = result.content
await client.aclose()
```

Always close the client at the application lifecycle boundary. Keep API keys out of logs and prompts. Offline resilience tests mock provider calls; live provider checks are opt-in.
