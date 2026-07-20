"""Command line entry points."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from ontoloop.config import settings
from ontoloop.graph import case_to_graph
from ontoloop.llm import OllamaError, health
from ontoloop.loop import run_case
from ontoloop.models import Case
from ontoloop.trace import append, run_directory, summarise, write_graph
from ontoloop.verify import validate_graph, violations_by_constraint

app = typer.Typer(add_completion=False, help="Extract safety-report graphs and repair them "
                                            "against SHACL until they validate.")


@app.command()
def check() -> None:
    """Confirm Ollama is reachable and the configured models are installed."""
    try:
        installed = health()
    except OllamaError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(1) from exc

    typer.echo(f"ollama at {settings.ollama_host}: {len(installed)} models")
    missing = [m for m in (settings.extract_model, settings.repair_model) if m not in installed]
    for model in (settings.extract_model, settings.repair_model):
        mark = "missing" if model in missing else "ok"
        typer.echo(f"  {model:24s} {mark}")
    if missing:
        typer.secho(f"pull them with: ollama pull {' && ollama pull '.join(missing)}",
                    fg=typer.colors.YELLOW)
        raise typer.Exit(1)


@app.command()
def validate(path: Path = typer.Argument(..., help="JSON file holding a case record")) -> None:
    """Validate an existing record without calling any model."""
    payload = json.loads(path.read_text())
    record = payload.get("truth", payload)
    conforms, violations = validate_graph(case_to_graph(Case(**record)))

    if conforms:
        typer.secho("conforms", fg=typer.colors.GREEN)
        return
    typer.secho(f"{len(violations)} violations", fg=typer.colors.RED)
    for violation in violations:
        typer.echo(f"  {violation.constraint}: {violation.message}")
    raise typer.Exit(1)


@app.command()
def run(
    cases: Path = typer.Option(Path("data/cases"), help="Directory of case files"),
    limit: int = typer.Option(0, help="Stop after this many cases; 0 means all"),
    max_rounds: int = typer.Option(0, help="Override the repair budget"),
    extract_model: str = typer.Option("", help="Override the extraction model"),
    repair_model: str = typer.Option("", help="Override the repair model"),
) -> None:
    """Run the loop over a directory of narratives."""
    files = sorted(cases.glob("CASE-*.json"))
    if limit:
        files = files[:limit]
    if not files:
        typer.secho(f"no cases found in {cases}", fg=typer.colors.RED)
        raise typer.Exit(1)

    directory = run_directory()
    results = []

    for position, path in enumerate(files, start=1):
        payload = json.loads(path.read_text())
        number = int(payload["case_id"].split("-")[1])

        result = run_case(
            payload["narrative"],
            number,
            max_rounds=max_rounds or None,
            extract_model=extract_model or None,
            repair_model=repair_model or None,
        )
        append(directory, result)
        write_graph(directory, result)
        results.append(result)

        colour = typer.colors.GREEN if result.conforms else typer.colors.RED
        typer.secho(
            f"[{position}/{len(files)}] {result.case_id} {result.stop_reason:18s} "
            f"first-pass={result.first_pass_violations} final={len(result.best_violations)} "
            f"calls={result.llm_calls} {result.total_seconds}s",
            fg=colour,
        )

    stats = summarise(results)
    (directory / "summary.json").write_text(json.dumps(stats, indent=2) + "\n")

    typer.echo("")
    for key, value in stats.items():
        typer.echo(f"  {key:22s} {value}")
    typer.echo(f"\ntrace written to {directory}")

    failures = [r for r in results if not r.conforms]
    if failures:
        counts: dict[str, int] = {}
        for result in failures:
            for constraint, count in violations_by_constraint(result.best_violations).items():
                counts[constraint] = counts.get(constraint, 0) + count
        typer.echo("\nunresolved constraints:")
        for constraint, count in sorted(counts.items(), key=lambda kv: -kv[1]):
            typer.echo(f"  {count:3d}  {constraint}")


if __name__ == "__main__":
    app()
