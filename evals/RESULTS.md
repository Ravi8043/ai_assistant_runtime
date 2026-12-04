# Jarvis coding results

`evals/report.py` builds this page from [coding_results.json](coding_results.json), so don't edit it by hand.

✅ solved · ❌ not solved · ⏳ not run yet

## Score

| | New loop | Old loop |
| --- | --- | --- |
| Progress | 🟩🟩🟩🟩🟩🟩🟩🟩🟩🟩🟩🟩⬜⬜⬜⬜ | ⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜ |
| Solved | **12 of 12 tried** | Not run yet |
| Not solved | 0 | – |
| Not run yet | 4 | 16 |
| Average tokens per task | 6,736 | – |
| Average time per task | 6.2 s | – |

## The 16 tasks

Jarvis gets each task in its own folder. A task counts as solved only if its test passes afterwards. Tokens are shown next to each result.

| Type | Task | What Jarvis has to do | Lines in largest file | New loop | Old loop |
| --- | --- | --- | --- | --- | --- |
| Bug fix | `average` | An average divides by the wrong number | 3 | ✅ 5,294 | ⏳ |
| Bug fix | `last_page` | A page count is one too high | 3 | ✅ 5,869 | ⏳ |
| Bug fix | `shared_list` | New shopping carts share each other's items | 6 | ✅ 7,698 | ⏳ |
| Bug fix | `unique_order` | Removing duplicates loses the original order | 2 | ✅ 7,064 | ⏳ |
| Bug fix | `bug_in_helper` | An invoice total is wrong because of a bug in another file | 6 | ✅ 7,137 | ⏳ |
| Bug fix | `nested_defaults` | Changing one setting loses the other defaults | 6 | ✅ 6,974 | ⏳ |
| Bug fix | `swallowed_error` | A retry helper hides the final error | 6 | ✅ 7,311 | ⏳ |
| Bug fix | `text_numbers` | A CSV total returns the wrong result | 8 | ✅ 5,362 | ⏳ |
| Long file | `long_file_bug` | Find and fix a wrong discount | 363 | ✅ 7,211 | ⏳ |
| Long file | `long_file_feature` | Make shipping free for large orders | 362 | ✅ 7,976 | ⏳ |
| New feature | `new_file` | Create a Roman numeral converter in a new file | 1 | ✅ 6,572 | ⏳ |
| New feature | `new_option` | Add a command-line option | 12 | ✅ 6,358 | ⏳ |
| New feature | `validation` | Refuse invalid bank withdrawals | 7 | ⏳ | ⏳ |
| New feature | `use_existing_helper` | Add a function that reuses existing code | 3 | ⏳ | ⏳ |
| Careful change | `rename` | Rename a function across three files | 5 | ⏳ | ⏳ |
| Careful change | `keep_comments` | Add a shape without losing the comments | 11 | ⏳ | ⏳ |

## How the two loops work

**New loop:** one model decides each step after seeing the last result.

```mermaid
graph LR
    A[Request] --> B[Model picks a tool]
    B --> C[You approve if risky]
    C --> D[Tool runs]
    D -->|result or error| B
    B -->|done| E[Check edits were tested]
    E --> F[Answer]
```

**Old loop:** the plan comes first, and separate model calls judge the work and write the answer.

```mermaid
graph LR
    A[Request] --> B[Model writes a plan]
    B --> C[You approve if risky]
    C --> D[Tool runs]
    D --> E[Model judges the result]
    E -->|not done| B
    E -->|done| F[Model writes the answer]
```

| | New loop | Old loop |
| --- | --- | --- |
| When it decides what to do | After each result | Before reading any file, then revises the plan |
| Usual model calls for a request that needs 3 tools | 4 | 7 |
| How much of a tool result it sees | Up to 6,000 characters | Up to 1,600 characters |
| You decline an action | It can try another way | The turn ends |
| A tool name or input is wrong | It is told why and can try again | The turn ends |
| Edits without testing them | It is reminded to test | No reminder |

## Earlier test of both loops

Before the new loop was built, the old loop tried a one-line bug in a short and a long file. The new loop's results are for similar tasks, not the same files, and each was run once. Treat this as a first impression until both loops have run the tasks above.

| | New loop | Old loop |
| --- | --- | --- |
| 3-line file | ✅ 6 requests, 5,294 tokens, 7 s | ❌ 3 requests |
| 363-line file | ✅ 6 requests, 7,211 tokens, 5 s | ❌ 18 requests, about 27,300 tokens, 216 s |
