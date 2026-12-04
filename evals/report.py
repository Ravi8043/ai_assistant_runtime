"""Build RESULTS.md from the stored results. This never calls the model."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from coding import FOLDER, RESULTS, create_project, load_tasks

REPORT = FOLDER / "RESULTS.md"
TEMPLATE = """\
# Jarvis coding results

`evals/report.py` builds this page from [coding_results.json](coding_results.json), so don't edit it by hand.

✅ solved · ❌ not solved · ⏳ not run yet

## Score

| | New loop | Old loop |
| --- | --- | --- |
{score}

## The {count} tasks

Jarvis gets each task in its own folder. A task counts as solved only if its test passes afterwards. Each result shows the tokens used and the model.

| Type | Task | What Jarvis has to do | Lines in largest file | New loop | Old loop |
| --- | --- | --- | --- | --- | --- |
{tasks}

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
| 3-line file | {short} | ❌ 3 requests |
| 363-line file | {long} | ❌ 18 requests, about 27,300 tokens, 216 s |
"""


def _lines(task: dict[str, Any]) -> int:
    with tempfile.TemporaryDirectory() as folder:
        create_project({**task, "hidden": True}, Path(folder))
        return max(len(file.read_text(encoding="utf-8").splitlines()) for file in Path(folder).iterdir())


def _short(model: str) -> str:
    return model.split("/")[-1]


def _cell(row: dict[str, Any] | None) -> str:
    return f"{'✅' if row['solved'] else '❌'} {row['tokens']:,} ({_short(row['model'])})" if row else "⏳"


def _detail(row: dict[str, Any] | None) -> str:
    if not row:
        return "⏳"
    return f"{'✅' if row['solved'] else '❌'} {row['requests']} requests, {row['tokens']:,} tokens, {row['seconds']:.0f} s"


def build_report(tasks: list[dict[str, Any]], stored: dict[str, dict[str, Any]]) -> str:
    new, old = ({t["id"]: stored.get(loop, {}).get(t["id"]) for t in tasks} for loop in ("tools", "planner"))

    def score(results: dict[str, Any]) -> list[str]:
        done = [row for row in results.values() if row]
        solved = sum(row["solved"] for row in done)
        bar = "🟩" * solved + "🟥" * (len(done) - solved) + "⬜" * (len(tasks) - len(done))
        if not done:
            return [bar, "Not run yet", "–", str(len(tasks)), "–", "–", "–"]
        models = []
        for model in dict.fromkeys(row["model"] for row in done):
            rows = [row["solved"] for row in done if row["model"] == model]
            models.append(f"{_short(model)}: {sum(rows)} of {len(rows)}")
        return [
            bar, f"**{solved} of {len(done)} tried**", str(len(done) - solved), str(len(tasks) - len(done)),
            f"{sum(row['tokens'] for row in done) / len(done):,.0f}",
            f"{sum(row['seconds'] for row in done) / len(done):.1f} s",
            "<br>".join(models),
        ]

    labels = ["Progress", "Solved", "Not solved", "Not run yet", "Average tokens per task", "Average time per task", "Solved by model"]
    return TEMPLATE.format(
        count=len(tasks),
        score="\n".join(f"| {a} | {b} | {c} |" for a, b, c in zip(labels, score(new), score(old))),
        tasks="\n".join(
            f"| {t['kind']} | `{t['id']}` | {t['about']} | {_lines(t)} | {_cell(new[t['id']])} | {_cell(old[t['id']])} |"
            for t in tasks
        ),
        short=_detail(new["average"]),
        long=_detail(new["long_file_bug"]),
    )


def write_report() -> None:
    stored = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    REPORT.write_text(build_report(load_tasks(), stored), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_report()
