"""Local Jarvis CLI, persistent sessions and repository indexing."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.status import Status
from rich.table import Table
from rich.text import Text
from typer.core import TyperGroup

from assist_runtime.config.logging import setup_logging

setup_logging(debug_mode=os.getenv("JARVIS_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"})
logger = logging.getLogger(__name__)

class JarvisGroup(TyperGroup):
    """Route registered commands before the optional variadic chat prompt."""

    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        index = 0
        command_name = None
        while index < len(args):
            token = args[index]
            if token in {"--conversation-id", "-c"}:
                index += 2
                continue
            if token.startswith("-"):
                index += 1
                continue
            if token in self.commands:
                command_name = token
            break

        if command_name is None:
            return super().parse_args(ctx, args)

        # Click normally parses the group's variadic prompt before looking for
        # a subcommand, consuming `sessions`, `index`, and workflow names as chat
        # text. Omit that one parameter for a recognized command invocation.
        original_params = self.params
        self.params = [parameter for parameter in original_params if parameter.name != "prompt"]
        try:
            remaining = super().parse_args(ctx, args)
        finally:
            self.params = original_params
        ctx.params.setdefault("prompt", None)
        return remaining

#creating main application
app = typer.Typer(
    help="Local-first Jarvis assistant runtime",
    no_args_is_help=False,
    cls=JarvisGroup,
)

#adding sessions as subcommand group under jarvis
#this makes it possible for commands like jarvis sessions list etc
sessions_app = typer.Typer(help="Manage saved conversations")
app.add_typer(sessions_app, name="sessions")


console = Console()


_active_status: Status | None = None


class _Elapsed:
    """Spinner text that shows how long the work has taken so far."""

    def __init__(self, message: str) -> None:
        self.message = message
        self.started = time.monotonic()

    def __rich__(self) -> Text:
        minutes, seconds = divmod(int(time.monotonic() - self.started), 60)
        return Text(f"{self.message} {f'{minutes}m {seconds:02}s' if minutes else f'{seconds}s'}")


@contextmanager
def _working(message: str) -> Iterator[None]:
    """Show a spinner that ``_approve`` can pause while it waits for an answer."""
    global _active_status
    with console.status(_Elapsed(message), spinner="aesthetic") as status:
        _active_status = status
        try:
            yield
        finally:
            _active_status = None

#if a tool operation needed approval this fn displays text in a readable format
def _describe_operation(tool_input: object, limit: int = 4000) -> Text:
    """Render tool input literally; markup parsing would hide text such as ``a[i]``."""
    if isinstance(tool_input, dict):
        # Short fields (path, cwd) first so long content cannot push them out.
        fields = sorted(tool_input.items(), key=lambda item: len(str(item[1])))
        rendered = "\n".join(
            f"{key}:\n{value}" if "\n" in str(value) else f"{key}: {value}" for key, value in fields
        )
    else:
        rendered = str(tool_input)
    if len(rendered) > limit:
        rendered = f"{rendered[:limit]}\n… {len(rendered) - limit} more characters not shown"
    return Text(rendered)


def _approve(payload: dict[str, object]) -> bool:
    """Ask before risky actions; non-interactive use fails closed."""
    if not console.is_terminal:
        logger.warning("Denied an approval request because no interactive terminal is available")
        return False
    # A running spinner redraws its line continuously and erases the prompt,
    # which makes a pending approval look like a hang.
    status = _active_status
    if status is not None:
        status.stop()
    try:
        console.print(f"[yellow]Jarvis wants to run {payload.get('tool', 'a tool')}.[/yellow]")
        if payload.get("input"):
            console.print(Panel(_describe_operation(payload["input"]), title="Requested operation"))
        return typer.confirm("Allow this operation?", default=False)
    except typer.Abort:
        console.print("\n[yellow]Not approved.[/yellow]")
        return False
    finally:
        if status is not None:
            status.start()


async def _run_chat(prompt: str, conversation_id: str | None) -> tuple[str, str | None]:
    from assist_runtime.runtime.application import open_chat_runtime

    async with open_chat_runtime(approval_callback=_approve) as service:
        response = await service.chat(prompt, conversation_id=conversation_id)
        return response, service.last_conversation_id


async def _run_repl(conversation_id: str | None = None) -> None:
    from assist_runtime.runtime.application import open_chat_runtime

    async with open_chat_runtime(approval_callback=_approve) as service:
        if conversation_id:
            resumed = await service.resume_pending(conversation_id)
            for response in resumed:
                console.print(Panel.fit(Text(response), title="Recovered execution"))
        console.print("[bold red]Jarvis Runtime Started[/bold red]")
        console.print("[dim]Type 'exit' or 'quit' to stop[/dim]")
        while True:
            try:
                prompt = await asyncio.to_thread(console.input, "\n[bold cyan]> [/bold cyan]")
                prompt = prompt.strip()
                if not prompt:
                    continue
                if prompt.lower() in {"exit", "quit"}:
                    break
                with _working("Jarvis is on it…"):
                    response = await service.chat(prompt, conversation_id=conversation_id)
                conversation_id = service.last_conversation_id
                console.print(Panel.fit(Text(response), title="Jarvis"))
                if conversation_id:
                    console.print(f"[dim]Conversation: {conversation_id}[/dim]")
            except KeyboardInterrupt:
                break
            except Exception as error:
                logger.exception("REPL request failed")
                console.print(Text(f"Error: {error}", style="red"))
        console.print("[dim]Jarvis session closed.[/dim]")


@app.callback(invoke_without_command=True)
def jarvis(
    ctx: typer.Context,
    prompt: list[str] = typer.Argument(None, help="Request to send to Jarvis"),
    conversation_id: str | None = typer.Option(
        None, "--conversation-id", "-c", help="Continue an existing conversation"
    ),
    version: bool = typer.Option(False, "--version", help="Show version"),
) -> None:
    """Chat with Jarvis, or start an interactive REPL when no request is given."""
    if version:
        console.print("[bold green]Jarvis Runtime v0.2.0[/bold green]")
        raise typer.Exit()
    if ctx.invoked_subcommand:
        return
    if prompt:
        with _working("Jarvis is on it…"):
            response, used_id = asyncio.run(_run_chat(" ".join(prompt), conversation_id))
        if used_id:
            console.print(f"[dim]Conversation: {used_id}[/dim]")
        console.print(Panel.fit(Text(response), title="Jarvis"))
        return
    asyncio.run(_run_repl(conversation_id))


@sessions_app.command("list")
def list_sessions(limit: int = typer.Option(50, min=1, max=500)) -> None:
    """List saved conversations, newest first."""
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.services.conversation_store import SQLiteConversationStore

    store = SQLiteConversationStore(RuntimeSettings.from_environment().conversation_db)
    conversations = store.list(limit)
    table = Table("ID", "Title", "Messages", "Updated")
    for item in conversations:
        table.add_row(item.id, item.title, str(item.message_count), item.updated_at.astimezone().strftime("%Y-%m-%d %H:%M"))
    console.print(table if conversations else "No saved conversations.")


@sessions_app.command("show")
def show_session(conversation_id: str = typer.Argument(...)) -> None:
    """Show a conversation summary and its messages."""
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.services.conversation_store import SQLiteConversationStore

    store = SQLiteConversationStore(RuntimeSettings.from_environment().conversation_db)
    conversation = store.get(conversation_id)
    if not conversation:
        raise typer.BadParameter(f"Unknown conversation: {conversation_id}")
    console.print(Panel(Text(conversation.summary or "No summary yet."), title=Text(conversation.title)))
    for message in store.messages(conversation_id):
        console.print(Panel(Text(message.content), title=message.role.title(), subtitle=message.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")))


@sessions_app.command("resume")
def resume_session(conversation_id: str = typer.Argument(...)) -> None:
    """Continue a saved conversation in the interactive REPL."""
    asyncio.run(_run_repl(conversation_id))


@sessions_app.command("delete")
def delete_session(
    conversation_id: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes", help="Delete without confirmation"),
) -> None:
    """Delete a conversation and its execution checkpoints."""
    from assist_runtime.runtime.application import open_chat_runtime

    if not yes and not typer.confirm(f"Delete conversation {conversation_id}?", default=False):
        raise typer.Abort()

    async def delete() -> bool:
        async with open_chat_runtime(approval_callback=_approve) as service:
            return await service.delete_conversation(conversation_id)

    if asyncio.run(delete()):
        console.print("Conversation deleted.")
    else:
        raise typer.BadParameter(f"Unknown conversation: {conversation_id}")


def _repo_namespace(repo_path: str | Path) -> str:
    root = Path(repo_path).expanduser().resolve()
    return "repo_" + hashlib.sha256(str(root).encode()).hexdigest()[:20]


async def _index_repository(repo_path: str) -> dict[str, object]:
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.memory.embedders.factory import create_embedder
    from assist_runtime.memory.retrieval.indexing import RepositoryIndexer
    from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
    from assist_runtime.memory.exceptions import MemoryLoadError

    settings = RuntimeSettings.from_environment()
    namespace = _repo_namespace(repo_path)
    keyword_index = KeywordIndex(settings.index_dir / "repository_fts.sqlite3")
    vector_store = None
    embedder = None
    try:
        from assist_runtime.memory.vector_store.chroma import ChromaVectorStore

        vector_store = ChromaVectorStore(
            collection_name=namespace,
            persist_directory=settings.index_dir / "chroma",
        )
        embedder = create_embedder(settings)
    except (ImportError, MemoryLoadError) as error:
        console.print(f"[yellow]Semantic index unavailable; building lexical index only: {error}[/yellow]")
    indexer = RepositoryIndexer(
        embedder, vector_store, keyword_index,
    )
    return await indexer.index_repository(repo_path)


@app.command("index")
def index_repository(repo_path: str = typer.Argument(".", help="Repository directory to index")) -> None:
    """Incrementally index supported repository files for grounded Q&A."""
    try:
        with console.status("Scanning and indexing repository…", spinner="dots"):
            result = asyncio.run(_index_repository(repo_path))
    except Exception as error:
        logger.exception("Repository indexing failed")
        raise typer.BadParameter(str(error)) from error
    console.print(Panel.fit(
        f"Indexed: {result['indexed_files']}\nUnchanged: {result['unchanged_files']}\nDeleted: {result['deleted_files']}\nSemantic failures: {result.get('semantic_failures', 0)}\nNamespace: {result['namespace']}",
        title="Repository index updated",
    ))


@app.command()
def analyze(repo_path: str = typer.Argument(".", help="Path to repository to analyze")) -> None:
    """Run the repository analysis workflow."""
    from assist_runtime.llm.client import UnifiedLLMClient
    from assist_runtime.workflows.repo_analysis.workflow import RepoAnalysisWorkflow
    from assist_runtime.workflows.state import WorkflowState

    workflow = RepoAnalysisWorkflow()
    state = WorkflowState(
        workflow_name="repo_analysis",
        metadata={"repo_path": str(Path(repo_path).resolve()), "llm_client": UnifiedLLMClient()},
    )
    with console.status("Analyzing repository…", spinner="dots"):
        result = asyncio.run(workflow.run(state))
    if result.success:
        console.print(f"[green]Success.[/green] Artifacts: {', '.join(map(str, result.artifacts)) or 'none'}")
    else:
        raise typer.Exit(code=1)


@app.command()
def summarize(files: list[str] = typer.Argument(..., help="Files to summarize")) -> None:
    """Summarize one or more documents."""
    from assist_runtime.llm.client import UnifiedLLMClient
    from assist_runtime.workflows.document_summary.workflow import DocumentSummaryWorkflow
    from assist_runtime.workflows.state import WorkflowState

    workflow = DocumentSummaryWorkflow()
    state = WorkflowState(
        workflow_name="document_summary",
        metadata={"file_paths": files, "llm_client": UnifiedLLMClient()},
    )
    with console.status("Summarizing documents…", spinner="dots"):
        result = asyncio.run(workflow.run(state))
    if result.success:
        console.print(f"[green]Success.[/green] Artifacts: {', '.join(map(str, result.artifacts)) or 'none'}")
    else:
        raise typer.Exit(code=1)


@app.command()
def ask(
    question: str = typer.Argument(..., help="Question to ask"),
    repo_path: str = typer.Option(".", help="Repository context path"),
) -> None:
    """Answer a repository question from indexed source evidence."""
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.llm.client import UnifiedLLMClient
    from assist_runtime.memory.embedders.factory import create_embedder
    from assist_runtime.memory.retrieval.indexing import RepositoryIndexer
    from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
    from assist_runtime.memory.retrieval.retriever import Retriever
    from assist_runtime.memory.exceptions import MemoryLoadError
    from assist_runtime.workflows.repo_qa.workflow import RepoQAWorkflow
    from assist_runtime.workflows.state import WorkflowState

    settings = RuntimeSettings.from_environment()
    namespace = _repo_namespace(repo_path)
    embedder = None
    vector_store = None
    keyword_index = KeywordIndex(settings.index_dir / "repository_fts.sqlite3")
    try:
        from assist_runtime.memory.vector_store.chroma import ChromaVectorStore

        vector_store = ChromaVectorStore(
            collection_name=namespace,
            persist_directory=settings.index_dir / "chroma",
        )
        embedder = create_embedder(settings)
    except (ImportError, MemoryLoadError) as error:
        console.print(f"[yellow]Semantic index unavailable; using lexical retrieval: {error}[/yellow]")
    try:
        if settings.auto_index_repositories:
            indexer = RepositoryIndexer(embedder, vector_store, keyword_index)
            index_result = asyncio.run(indexer.index_repository(repo_path))
            console.print(f"[dim]Repository index: {index_result['indexed_files']} changed, {index_result['unchanged_files']} unchanged[/dim]")
    except Exception as error:
        logger.exception("Could not update repository index")
        raise typer.BadParameter(f"Repository indexing failed: {error}") from error

    retriever = Retriever(embedder, vector_store, keyword_index, namespace=namespace)
    workflow = RepoQAWorkflow()
    state = WorkflowState(
        workflow_name="repo_qa", goal=question,
        metadata={
            "repo_path": str(Path(repo_path).resolve()),
            "llm_client": UnifiedLLMClient(), "retriever": retriever,
            "context_budget_tokens": settings.context_budget_tokens,
        },
    )
    with console.status("Retrieving evidence and preparing an answer…", spinner="dots"):
        result = asyncio.run(workflow.run(state))
    if result.success:
        answer = result.state.step_outputs.get("answer", "No answer generated.")
        console.print(Panel(Text(str(answer)), title="Repository answer"))
        if result.artifacts:
            console.print(f"[dim]Saved: {', '.join(map(str, result.artifacts))}[/dim]")
    else:
        console.print(f"[red]Repository Q&A failed: {result.error}[/red]")
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
