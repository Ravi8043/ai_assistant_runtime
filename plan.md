# Jarvis: next phase plan

**Status: Phases 1 and 2 are done, except measuring the old loop.** Phase 3 has started and is paused.

**Goal:** Jarvis reliably fixes bugs in real code, and someone else can install and use it.

**Starting point, before Phase 1:** 41 tests passed and 1 was skipped (Windows symlinks). Ruff and mypy were clean.

## Decisions made

1. **Keep the old loop until the new one has a Phase 2 score?** Yes, behind a setting. Phase 1 deleted no files and no comments.
2. **Which provider is the default?** Groq.

The reasons are in [Answers to the draft's questions](#answers-to-the-drafts-questions).

## Rules

- **Leave existing comments and docstrings exactly as they are.** Don't reword, move, reformat or delete them.
- If code has to be deleted or replaced, its comments would go too. List those files and get approval first.
- Follow the rules in [docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md), and update the docs it names.
- Keep the uncommitted changes in `apps/cli/main.py` and `src/assist_runtime/config/settings.py`.
- Don't commit. The owner makes the commits, so suggest a short commit message after each change.
- Build one phase at a time, and stop for review after each.

## Why the agent loop comes first

Jarvis and a small tool-calling prototype were given the same one-line bug, using Groq's `openai/gpt-oss-120b`. Each ran once per file, so treat the numbers as a guide. They come from the draft and were not rerun.

| | Jarvis today | Prototype |
| --- | --- | --- |
| 3-line file | Not fixed, 3 calls | Fixed, 5 calls, 4.5 s |
| 363-line file | Not fixed, 18 calls, 216 s, about 27,300 tokens | Fixed, 5 calls, 10 s, about 2,500 tokens |

The prototype had four tools (`read_file`, `grep`, `edit_file`, `run_tests`) and no approval prompts.

### Causes from the draft

All five match the code. Paths in this section are inside `src/assist_runtime/`.

| Problem | Where |
| --- | --- |
| Tool inputs are planned before any file is read, so the model invents values such as `<path_from_step_0>` | `graph/nodes/planner.py` |
| The planner sees only the first 1,600 characters of a tool result. So does reflection | `graph/nodes/tool_executor.py` |
| Files can only be replaced whole, which risks losing code the model never saw | `tools/filesystem/write_file.py` |
| Denying an approval ends the turn | `graph/nodes/tool_executor.py` |
| Each tool step usually needs two more model calls, one to reflect and one to replan | `graph/nodes/reflection.py`, `graph/nodes/planner.py` |

### Problems the draft missed

Each of these was confirmed by running the code, except where marked.

| Problem | Where |
| --- | --- |
| A wrong tool name or invalid tool input also ends the turn (found by reading) | `graph/nodes/tool_router.py` |
| Searching this repository for `def execute` finds nothing in `src/`. All 100 results come from `env003/` and `build/`. Virtual environments named `.venv` are searched too | `tools/filesystem/grep_search.py`, `find_file.py` |
| On Windows, quoted arguments break: `python -c "print(1)"` prints nothing | `parse_command` in `tools/filesystem/security.py` |
| On Windows, `write_file` changes every line ending in the file to CRLF | `tools/filesystem/write_file.py` |
| On Linux and macOS, `write_file` removes a script's permission to run (found by reading) | `tools/filesystem/write_file.py` |
| If Jarvis stops while an approved command is running, resuming asks for approval again and can run it twice. The docs say this cannot happen | `graph/nodes/tool_executor.py` |
| An answer containing text such as `[/path]` crashes the display, so the answer is never shown | `apps/cli/main.py` |

### Corrections to the draft

- **Rate limits:** the Groq library already waits as long as Groq asks, up to 60 seconds. That wait counts towards Jarvis's 120-second time limit, so a long wait can still fail. Phase 1 fixes this.
- **`generate()`** is also used for conversation summaries, not only by the workflows.

## Constraint: Groq rate limits

The current key allows **8,000 tokens per minute** and 1,000 requests (normally counted per day). Aim for about 5,000 tokens per request, including tool definitions and history.

## Phase 1: Make it fix code

### How the new loop works

```mermaid
graph TD
    START --> prepare_context
    prepare_context --> agent
    prepare_context -->|another requested tool is waiting| approval
    agent -->|wants a tool| approval
    agent -->|has an answer| check
    agent -->|model failed or tool limit reached| error_handler
    approval -->|allowed| run_tool
    approval -->|denied or invalid| prepare_context
    run_tool -->|result or error| prepare_context
    check -->|edited files but ran no command since| prepare_context
    check -->|done| END
    error_handler --> END
```

LangGraph runs this flow and handles approval pauses, saved progress and resuming. The core loop is the one Codex, Claude Code, Hermes and OpenClaw describe in their docs: the model calls a tool, sees the result, and repeats until it can answer.

| Step | What it does |
| --- | --- |
| `prepare_context` | Fits the conversation and tool results within the token limit |
| `agent` | Asks the model for the next tool call or the answer. No other step calls the model |
| `approval` | Checks the tool's input, then asks the user if the action is risky |
| `run_tool` | Runs one tool |
| `check` | Reminds the model, once per turn, to test its edits. This is plain code |
| `error_handler` | Ends the turn with a clear message. Reused from the old loop |

`prepare_context` cannot be called `context`, because `GraphState` already has a field with that name.

- **One tool call runs at a time.** If the model asks for several, the others wait their turn. LangGraph restarts a paused step from its beginning, so this stops earlier tools running twice.
- **Approval and running are separate steps.** This fixes the resume bug above.
- **Errors and denials go back to the model** as the tool's result, so it can try something else.
- **Each request stays near 5,000 tokens.** One tool result is limited to about 6,000 characters. When the request is still too long, the oldest results are replaced with a short note.

### Files to add

| File | Purpose |
| --- | --- |
| `src/assist_runtime/graph/agent.py` | The new loop: its prompt, steps, trimming and `build_agent_graph` |
| `src/assist_runtime/tools/filesystem/edit_file.py` | Replaces text that occurs exactly once |
| `src/assist_runtime/tools/filesystem/inputs.py` | The input each tool accepts, used to describe it to the model and to check its calls |
| `tests/test_agent_loop.py` | Tests for the new loop |

### Files to change

| File | Change |
| --- | --- |
| `tools/filesystem/read_file.py` | Return numbered lines, up to 200 at a time, with optional `start_line` and `end_line` |
| `tools/filesystem/write_file.py` | Keep line endings and file permissions |
| `tools/filesystem/grep_search.py`, `find_file.py` | Skip the folders that indexing already skips, and return shorter relative paths |
| `tools/filesystem/security.py` | Handle quoted arguments on Windows |
| `tools/filesystem/list_dir.py`, `run_command.py` | Declare their input |
| `tools/bootstrap.py` | Register `edit_file` |
| `llm/client.py`, `llm/providers/groq.py`, `llm/providers/ollama.py` | Add `chat(messages, tools)`. `generate()` keeps working as it does now |
| `llm/retry.py` | Wait as long as the provider asks, outside the time limit. If the wait is over 90 seconds, stop and say so |
| `config/settings.py` | Add `JARVIS_AGENT_LOOP` (`tools` or `planner`), `JARVIS_REQUEST_BUDGET_TOKENS` (5,000) and `JARVIS_OLLAMA_CONTEXT_TOKENS` (16,384). Raise the tool limit from 10 to 25 |
| `runtime/application.py` | Choose the loop from the setting |
| `services/chat_service.py` | When resuming, never rerun a tool the new loop was running when Jarvis stopped. The old loop keeps its resume bug until it is removed |
| `apps/cli/main.py` | Show answers as plain text, so brackets are safe |
| `tests/test_tools_safety.py`, `test_llm_resilience.py`, `test_cli.py` | Add tests. Existing ones stay as they are |
| `README.md`, `ORCHESTRATION.MD`, `docs/INDEX.md`, `docs/AGENT_GUIDE.md`, `docs/NEXT_PHASE_ROADMAP.md`, and module pages 01, 02, 04, 05 and 07 | Describe the new behavior |

Also changed while building: `tools/base.py` (tools can refuse a call before the user is asked) and `runtime/context.py` (conversation memory for the new loop).

### Files to delete

None, and no existing comments or docstrings change. The docstring in `graph/__init__.py` will describe only the old loop until that loop is removed.

### Order of work

Run the tests, ruff and mypy after every step.

- [x] **1. Fix the existing tools:** search, line endings, permissions and quoted arguments.
  *Test:* each bug above gets a test that fails before the fix. Commands outside the workspace must still need approval.
- [x] **2. Add `edit_file`, line ranges and tool inputs.**
  *Test:* text found zero times or more than once changes nothing. Also test CRLF files, secret files, paths outside the workspace and denied approval. An edit that cannot apply is refused before the user is asked.
- [x] **3. Add tool calling to the LLM client,** plus rate-limit waits and Ollama's context size.
  *Test:* fake providers cover a tool call, a malformed call, a short wait, a wait that is too long, and the fallback provider.
- [x] **4. Build the new loop.** The old one is still in use.
  *Test:* a fake model covers answering directly, read-edit-test, a failed tool, a denied approval, an unknown tool, several calls at once, the tool limit, trimming, and the reminder to test edits appearing only once. A saved turn must resume after a restart without running a tool twice.
- [x] **5. Switch to the new loop,** and fix the answer display.
  *Test:* the existing tests for the old loop still pass. An unfinished turn from the old loop is closed with a message.
- [x] **6. Update the docs.**
- [x] **7. Try it with Groq.** Fix one bug in a 3-line file and one in a 363-line file, in temporary folders, with a pause between runs. At most four runs in total.

  | Run | Result |
  | --- | --- |
  | 3-line file | Fixed. 10 requests, 8 s, 10,833 tokens |
  | 363-line file, first try | Not fixed. It ran out of retries while waiting for the rate limit. Now fixed |
  | 363-line file, second try | Not fixed. Groq rejected a tool call because of a limit in the tool's definition. Now fixed |
  | 363-line file, third try | Not fixed. 24 requests, 536 s, 67,918 tokens. The model misnamed the line range, so it kept getting the wrong lines. Now fixed |

  After the last fix, Jarvis fixed the 363-line file during Phase 2, using 7,211 tokens.

### Unfinished turns from the old loop

They are closed with the message "Execution ended without a recoverable checkpoint." No tool runs again. This was tested: the new loop ignores old saved turns as long as its steps have different names, so `tool_executor` must not be reused.

### Risks

| Risk | What we do about it |
| --- | --- |
| Without `tiktoken`, token counts are estimates, and Groq rejects a request over the limit | Estimate high, and compare with the usage Groq reports in step 7 |
| The model misquotes text, so edits fail | Return a clear error so it can read the file again |
| The quoted-argument fix touches the approval rules | Use the same parsing for the approval check and the command, and test both |
| Waiting for rate limits makes long tasks slow | Keep requests small. Phase 3 shows the wait |
| Both loops share the tools, so the old loop changes slightly | Accept it. The old loop is only for comparison |

**Done when:** Jarvis fixes the bug in both a 3-line and a 363-line file, the tests pass, and it stays within the rate limit.

## Phase 2: Measure it

- [x] Create 15–20 small coding tasks, each checked by its own tests.
- [x] Add a command that runs them in temporary folders and reports success rate, tokens and time.
- [x] Keep it out of CI, where tests never call a real model.
- [ ] Compare the two loops, then ask for approval to delete the old one.

**So far:** the new loop solved all 16 tasks, at about 6,800 tokens each. `gpt-oss-120b` ran 12 of them and `qwen3.8-27b`, the new default model, ran 4. [evals/RESULTS.md](evals/RESULTS.md) shows every task and compares the two loops.

**Waiting for the owner to say when to run this:**

- Measure the old loop, up to 128,000 tokens: `python evals/coding.py --loop planner --missing`

**Done when:** one command prints a score, and that score is saved as the baseline.

## Phase 3: Make it pleasant to use

**Where it stopped:** the code that streams replies and reports each tool and rate-limit wait is built and tested, but the terminal does not show any of it yet. Connect it in `apps/cli/main.py` next (pass `on_event` to `open_chat_runtime`). The spinner already shows the elapsed time.

- [ ] Stream answers, and show each tool as it runs.
- [ ] Show a diff before each edit.
- [ ] Add "always allow for this session" for chosen commands, such as running tests.
- [ ] Add undo for Jarvis's own edits.
- [ ] Make Ctrl+C stop the task instead of closing Jarvis.
- [ ] Show how long a rate-limit wait will take.
- [ ] Read project instructions from a `JARVIS.md` file, in `prepare_context`.
- [ ] Add an optional planning mode for big tasks: Jarvis reads the code, proposes a plan and waits for approval before editing.
- [ ] Load conversation memory in the background. It adds about 6 seconds to the first message, even in a new conversation.
- [ ] Run `npm` and similar commands on Windows, where they currently fail with "file not found".
- [ ] Fix the known bugs in [docs/NEXT_PHASE_ROADMAP.md](docs/NEXT_PHASE_ROADMAP.md).

**Done when:** the owner has used it for their own work for a week.

## Phase 4: Let others use it

- [ ] One-command install, with API key setup on first run.
- [ ] Support more model providers.
- [ ] Run commands in a Docker sandbox.
- [ ] Publish a short demo with the Phase 2 score.

**Done when:** someone else installs it and fixes a bug without help.

## Not in this phase

Cloud agents, sub-agents, voice, and more search features.

## Answers to the draft's questions

**1. Which existing files can be reused, and which would be replaced? What comments would be lost?**

Everything outside `graph/` is reused, along with `graph/state.py` and `graph/nodes/error_node.py`. The new loop replaces the files below. Phase 1 keeps them, so no comments are lost yet. Deleting them after Phase 2 would remove 74 comments and 22 docstrings, and needs your approval then.

| File in `src/assist_runtime/graph/` | Comments | Docstrings |
| --- | --- | --- |
| `nodes/planner.py` | 20 | 4 |
| `builder.py` | 20 | 2 |
| `nodes/reflection.py` | 14 | 3 |
| `nodes/tool_executor.py` | 8 | 3 |
| `nodes/responder.py` | 5 | 3 |
| `edges/conditions.py` | 5 | 4 |
| `nodes/tool_router.py` | 2 | 1 |
| `nodes/memory.py` | 0 | 2 |

**2. Should the old loop stay available until the new one scores better?**

Yes. Set `JARVIS_AGENT_LOOP=planner` to use it. It costs one setting, allows a fair comparison in Phase 2, and avoids deleting your comments now.

**3. Should the default provider be Groq or Ollama?**

Groq. On this computer `qwen3:8b` runs on the CPU and reads about 14 tokens per second. A 2,500-token request would take about 3 minutes, which is over the 120-second time limit. It did call a tool correctly, so Ollama remains a good private option on a faster computer.

The README and settings docs already say Groq. With `ollama` as the default, anyone who sets `JARVIS_LLM_FALLBACK_PROVIDER=ollama` without choosing a main provider gets an error at startup.
