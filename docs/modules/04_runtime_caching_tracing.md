# Module 04: Context, Cache, Tracing, and Runtime Services

**Path:** `src/assist_runtime/runtime/` and `src/assist_runtime/services/`

`ContextManager` applies a shared token budget and builds separate planner, router, executor, reflection, and responder context. It combines the maintained conversation summary, a bounded recent window, the execution ledger, and selectively retrieved history. Token counts use `tiktoken` when available and a conservative character estimate otherwise. Compression retains decisions, pending work, failures, and artifact references.

Large payloads live outside graph state in `RuntimeCache`. Cache artifacts are JSON validated, written atomically, addressed by stable opaque references, and cleaned by age/size policy. The graph stores bounded summaries and references rather than repeated full tool output.

`WorkflowTracer` serializes workflow metadata safely, redacts credentials and sensitive values, attaches run IDs and timestamps, and writes structured JSONL records. Application logging uses rotation and private local paths. Tracing is local and telemetry is disabled by default.

`RepositoryService` scans within configured roots, rejects secret files and symlink escapes, and stores scan metadata by reference. `SummarizationService` consumes the established repository scan and cache interfaces, applies content-aware cache keys, and returns validated summary structures. Keep workflow payloads and LLM output out of trace metadata.

```mermaid
graph TD
    ChatService --> ContextManager
    ContextManager -->|compact context| Graph
    Graph -->|large output| RuntimeCache
    RuntimeCache -->|opaque artifact ref| Graph
    Graph --> WorkflowTracer
    WorkflowTracer --> RedactedJSONL
```

The application runtime owns client and checkpointer lifetimes. Completed checkpoint threads are removed after durable conversation writes; interrupted approvals retain their checkpoint for explicit resume.
