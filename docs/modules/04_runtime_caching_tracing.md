# 04 Chat service and runtime

Up: [Code map](../INDEX.md)

`src/assist_runtime/services/` runs chat turns and saves conversations. `src/assist_runtime/runtime/` provides what they need: startup, prompt context, cache and traces.

## Files

| File | What it does |
| --- | --- |
| [services/chat_service.py](../../src/assist_runtime/services/chat_service.py) | `ChatService` runs a turn, handles approvals, resumes unfinished turns and refreshes summaries |
| [services/conversation_store.py](../../src/assist_runtime/services/conversation_store.py) | `SQLiteConversationStore` saves conversations, messages and the status of each turn |
| [runtime/application.py](../../src/assist_runtime/runtime/application.py) | `open_chat_runtime` creates everything a chat needs, picks the agent loop, and closes it all afterwards. **Start here to see how the parts fit together** |
| [runtime/context.py](../../src/assist_runtime/runtime/context.py) | `ContextManager` chooses what goes into each prompt and keeps it within the token budget |
| [runtime/cache.py](../../src/assist_runtime/runtime/cache.py) | `RuntimeCache` saves large data as JSON files and returns a reference |
| [runtime/tracer.py](../../src/assist_runtime/runtime/tracer.py) | `WorkflowTracer` logs workflow steps. Chat turns are not traced |
| [runtime/prompt_builder.py](../../src/assist_runtime/runtime/prompt_builder.py) | Prompts for the workflows |
| [runtime/services/repository_service.py](../../src/assist_runtime/runtime/services/repository_service.py), [runtime/services/summarization_service.py](../../src/assist_runtime/runtime/services/summarization_service.py) | File scan and summaries for `jarvis analyze` |

## Saved data

Everything is under `JARVIS_DATA_DIR`:

| Path | Contents |
| --- | --- |
| `conversations.sqlite3` | Conversations, messages, summaries and turn status |
| `checkpoints.sqlite3` | Progress of unfinished turns |
| `cache/` | Tool results and prompt context. Deleted after 7 days or past 512 MB |
| `indexes/` | Search indexes |
| `logs/` | `jarvis.log` and `workflow_traces.jsonl` |

To change the conversation tables, add a new `user_version` step in `SQLiteConversationStore.initialize`. Do not edit the existing steps.

## What the model remembers

Each turn gets the conversation summary, up to 8 recent messages, and up to 5 related passages from earlier messages. The summary is rewritten when the message count reaches a multiple of `JARVIS_SUMMARY_AFTER_MESSAGES`.

When a prompt is too long, `ContextManager` keeps the most important sections and shortens or drops the rest. To give a node more information, add a section to its `for_...` method.

Tests: [test_conversation_store.py](../../tests/test_conversation_store.py), [test_runtime_persistence.py](../../tests/test_runtime_persistence.py), [test_context_and_rag.py](../../tests/test_context_and_rag.py)
