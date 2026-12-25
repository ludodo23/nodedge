"""Headless simulation and recorded trajectory verification."""

import json
from pathlib import Path
import time

from .persistence import load_project, project_to_dict
from .plugins import PluginSession, collect_components, discover_plugins
from .runtime import Runtime, TERMINAL, replay
from .simulation import RunConfig
from .providers import ExternalConfig


def arguments(commands):
    simulate = commands.add_parser(
        "simulate", help="Run a trusted simulation project or example"
    )
    source = simulate.add_mutually_exclusive_group(required=True)
    source.add_argument("--example")
    source.add_argument("--project")
    source.add_argument("--configuration", type=Path)
    simulate.add_argument("--runtime", default="nodedge.native")
    simulate.add_argument("--solver")
    simulate.add_argument("--steps", type=int)
    simulate.add_argument("--dt", type=float)
    simulate.add_argument("--seed", type=int)
    simulate.add_argument("--output", type=Path, default=Path("runs"))
    simulate.add_argument("--backend", choices=("process", "thread"))
    verify = commands.add_parser(
        "replay", help="Recompute a completed recording and verify every sample"
    )
    verify.add_argument("manifest", type=Path)
    for parser in (simulate, verify):
        parser.add_argument("--trust-plugin", action="append", default=[])


def execute(args):
    session = PluginSession()
    try:
        errors = discover_plugins(session, set(args.trust_plugin))
        if errors:
            raise ValueError(f"Plugin loading failed: {errors}")
        registry = collect_components(session).simulation
        if args.command == "replay":
            with args.manifest.with_name("samples.jsonl").open(
                encoding="utf-8"
            ) as file:
                for index, (row, line) in enumerate(
                    zip(replay(registry, args.manifest), file, strict=True)
                ):
                    if list(row) != json.loads(line):
                        raise ValueError(f"Replay differs at sample {index}")
            print("All recorded samples reproduced")
            return 0
        if args.runtime == "nodedge.native":
            if args.configuration or not args.solver:
                raise ValueError(
                    "Native simulation requires --solver and --project or --example"
                )
            project = (
                load_project(args.project)
                if args.project
                else registry.examples[args.example]()
            )
            config = RunConfig(
                project_to_dict(project),
                args.solver,
                0.01 if args.dt is None else args.dt,
                1000 if args.steps is None else args.steps,
                0 if args.seed is None else args.seed,
            )
            backend = args.backend or "thread"
        else:
            provider = registry.provider(args.runtime)
            if args.configuration is None or any(
                v is not None for v in (args.solver, args.dt, args.steps, args.seed)
            ):
                raise ValueError(
                    "Autonomous runtimes require --configuration and own solver, clock and seed"
                )
            config = ExternalConfig.read(provider.id, args.configuration)
            backend = args.backend or provider.backends[0]
        runner = Runtime(registry, args.output, backend)
        try:
            runner.initialize(config)
            while runner.poll() not in TERMINAL:
                if runner.status == "ready" and not runner.pending:
                    runner.command("start")
                time.sleep(0.01)
            if runner.status != "completed":
                raise ValueError(runner.error or runner.status)
            print(runner.folder / "manifest.json")
        finally:
            runner.close()
        return 0
    finally:
        session.close()
