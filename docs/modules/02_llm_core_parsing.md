# 02 LLM

Up: [Code map](../INDEX.md)

`src/assist_runtime/llm/` talks to the language model. Everything else calls `UnifiedLLMClient` and does not need to know which provider is in use.

## Files

| File | What it does |
| --- | --- |
| [client.py](../../src/assist_runtime/llm/client.py) | `UnifiedLLMClient`: timeouts, retries and the fallback provider |
| [providers/groq.py](../../src/assist_runtime/llm/providers/groq.py) | Groq. Default model: `qwen/qwen3.8-27b` |
| [providers/ollama.py](../../src/assist_runtime/llm/providers/ollama.py) | Ollama. Default model: `qwen3:8b` |
| [retry.py](../../src/assist_runtime/llm/retry.py) | Decides which errors are temporary, and waits between attempts |
| [streaming.py](../../src/assist_runtime/llm/streaming.py) | Puts a streamed reply back together. The terminal does not use it yet |
| [timeout.py](../../src/assist_runtime/llm/timeout.py) | Time limit for one call |
| [parsing/structured.py](../../src/assist_runtime/llm/parsing/structured.py) | `StructuredOutputParser` extracts JSON from a reply, even inside code fences or after `<think>` text |
| [core/base.py](../../src/assist_runtime/llm/core/base.py), [core/types.py](../../src/assist_runtime/llm/core/types.py) | Provider base class, and response types such as `LLMResponse` |

`prompts/system.py` and `prompts/templates.py` are empty. See [Change a prompt](../AGENT_GUIDE.md#change-a-prompt) for where prompts live.

## Client methods

| Method | Returns |
| --- | --- |
| `generate(prompt)` | The reply text |
| `generate_result(prompt)` | An `LLMResponse` with text, model and token usage |
| `chat(messages, tools)` | The model's next message, which may ask for tool calls. The agent loop uses this |
| `stream(prompt)` | Text pieces as they arrive. The CLI does not use this yet |
| `aclose()` | Nothing. Call it when you are finished |

## Retries

Timeouts, connection errors, rate limits and server errors are retried. Other errors fail at once, with one exception: Groq returns status 400 with code `tool_use_failed` when the model tries to call a tool nobody offered. The request itself is fine, so it is sent again. If that keeps failing, the agent loop tells the model why.

When a provider asks Jarvis to wait, the wait does not count as an attempt or towards the time limit. A single wait over 90 seconds is reported as an error.

The fallback provider is tried only after a temporary failure, and it uses its own default model.

## Add a provider

1. Subclass `BaseLLM` in `providers/`.
2. Add it to `_make_provider` in `client.py`.
3. Allow its name in `llm_provider` and `fallback_provider` in `config/settings.py`.

Tests: [test_llm_resilience.py](../../tests/test_llm_resilience.py)
