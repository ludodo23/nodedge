"""Run the reference example or migrate an inherited scene without Qt."""

import argparse
from dataclasses import asdict
import json

from .execution import ExecutorRegistry, ReactiveDataflow, RunPlan, run_workflow
from .migration import migrate_legacy
from .persistence import load_project, save_project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    from . import simulation_cli

    simulation_cli.arguments(commands)
    run = commands.add_parser("run")
    run.add_argument("project", help="Versioned project file")
    run.add_argument("--mode", choices=("dataflow", "workflow"), default="dataflow")
    run.add_argument("--trust-plugin", action="append", default=[])
    migrate = commands.add_parser("migrate")
    migrate.add_argument("source")
    migrate.add_argument("destination")
    args = parser.parse_args()
    try:
        if args.command in ("simulate", "replay"):
            return simulation_cli.execute(args)
        if args.command == "migrate":
            with open(args.source, encoding="utf-8") as stream:
                migration = migrate_legacy(json.load(stream))
            save_project(migration.project, args.destination)
            print(json.dumps([asdict(d) for d in migration.diagnostics], indent=2))
            return 0
        project = load_project(args.project)
        graph = project.graph
        types = project.types
        executors = ExecutorRegistry()
        from .plugins import PluginSession, collect_components, discover_plugins

        session = PluginSession()
        errors = discover_plugins(session, set(args.trust_plugin))
        if errors:
            session.close()
            raise ValueError(f"Plugin loading failed: {errors}")
        try:
            contributions = collect_components(session)
            for descriptor in contributions.types:
                try:
                    existing = types.get(descriptor.id)
                except ValueError:
                    types.register(descriptor)
                else:
                    if existing != descriptor:
                        raise ValueError(f"Incompatible plugin type: {descriptor.id}")
            for descriptor, executor in contributions.components:
                if (
                    args.mode == "dataflow"
                    and "reactive" not in descriptor.capabilities
                ):
                    raise ValueError(
                        f"{descriptor.id} does not support reactive execution"
                    )
                if (
                    args.mode == "workflow"
                    and "workflow" not in descriptor.capabilities
                ):
                    raise ValueError(
                        f"{descriptor.id} does not support workflow execution"
                    )

                def checked(
                    inputs, params, context, _descriptor=descriptor, _executor=executor
                ):
                    values = dict(params)
                    if values.pop("__component_version__", None) != _descriptor.version:
                        raise ValueError(
                            f"{_descriptor.id}: incompatible or missing component version"
                        )
                    return _executor(inputs, _descriptor.configure(values), context)

                for node in graph.nodes.values():
                    if node.descriptor_id == descriptor.id:
                        descriptor.validate_node(node)
                executors.register(descriptor.id, checked)
            result = (
                ReactiveDataflow(graph, executors, types).evaluate()
                if args.mode == "dataflow"
                else run_workflow(graph, RunPlan.for_graph(graph), executors, types)
            )
        finally:
            cleanup_errors = session.close()
            if cleanup_errors:
                raise ValueError(f"Plugin cleanup failed: {cleanup_errors}")
        print(json.dumps(asdict(result), indent=2))
        return 0 if result.status == "completed" else 1
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
