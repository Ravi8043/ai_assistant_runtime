# Module 06: Batch Workflows and Artifacts

**Path:** `src/assist_runtime/workflows/`

The primary chat graph handles open-ended turns. These workflows provide fixed paths for repository analysis, document summarization, and repository Q&A. They reuse runtime services, prompt construction, loaders, retrieval, and artifact writing rather than embedding infrastructure inside graph nodes.

```mermaid
graph TD
    RepoAnalysis --> Scan --> Summarize --> Artifact
    DocumentSummary --> Load --> Chunk --> SummarizeChunks --> Synthesize --> Artifact
    RepositoryQA --> Index --> Retrieve --> GroundedAnswer --> Artifact
```

`SequentialWorkflow` and `GraphWorkflow` provide lifecycle tracing and consistent invocation. Workflow state is typed and carries references or bounded summaries where possible. Repository analysis uses the repository scanner and summary service contracts; repository Q&A uses the same hybrid index as the CLI.

`ArtifactWriter` confines output to the workspace, normalizes names, writes atomically, and uses collision-safe run-scoped filenames. Callers receive the final artifact path. Errors propagate with run context rather than being logged and swallowed.

Use the existing `jarvis analyze`, `jarvis summarize`, and `jarvis ask` commands for these workflows. Keep deterministic file handling in services and orchestration in workflow nodes.
