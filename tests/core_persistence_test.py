from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from uuid import UUID

import pytest

from nodedge.core import (
    NodeInstance,
    Project,
    TypeDescriptor,
    load_project,
    migrate_legacy,
    save_project,
)
from nodedge.core.persistence import project_from_dict, project_to_dict
from tests.reference_fixtures import reference_graph

ROOT = Path(__file__).resolve().parents[1]
LEGACY_EXAMPLES = sorted((ROOT / "examples").glob("**/*.json"))
LEGACY_EXAMPLES = [p for p in LEGACY_EXAMPLES if "nodes" in json.loads(p.read_text())]


def test_stable_ids_survive_save_load_edit_and_layout_changes(tmp_path):
    project = Project(
        reference_graph(),
        layout={"nodes": {"a": {"x": 1, "y": 2}}},
        metadata={"title": "Reference"},
    )
    generated = NodeInstance("unused")
    assert str(UUID(generated.id)) == generated.id
    project.graph.add_node(generated)
    project.types.register(
        TypeDescriptor(
            "position",
            kind="array",
            shape=(3,),
            unit="m",
            dimension="length",
            frame="ICRF",
            epoch="J2000",
        )
    )
    path = tmp_path / "project.json"
    save_project(project, path)
    before = json.loads(path.read_text(encoding="utf-8"))
    restored = load_project(path)
    assert restored.graph.nodes == project.graph.nodes
    assert restored.graph.connections == project.graph.connections
    assert restored.types.descriptors == project.types.descriptors
    restored.graph.replace_node(
        replace(restored.graph.nodes[generated.id], title="edited")
    )
    restored.layout["nodes"]["a"]["x"] = 100
    save_project(restored, path)
    assert load_project(path).graph.nodes[generated.id].title == "edited"
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["graph"]["connections"] == before["graph"]["connections"]
    assert "layout" not in after["graph"]


def test_failed_atomic_replace_preserves_original_and_cleans_temp(
    tmp_path, monkeypatch
):
    path = tmp_path / "project.json"
    project = Project(reference_graph())
    save_project(project, path)
    original = path.read_bytes()

    def fail(*args):
        raise OSError("replacement failed")

    monkeypatch.setattr("nodedge.core.persistence.os.replace", fail)
    with pytest.raises(OSError, match="replacement failed"):
        save_project(project, path)
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_unserializable_or_nonfinite_configuration_does_not_touch_destination(tmp_path):
    path = tmp_path / "project.json"
    project = Project(reference_graph())
    save_project(project, path)
    original = path.read_bytes()
    for bad in (object(), float("nan")):
        project.graph.nodes["a"].parameters["value"] = bad
        with pytest.raises((ValueError, TypeError)):
            save_project(project, path)
        assert path.read_bytes() == original


@pytest.mark.parametrize("version", [0, 2, True, "1", None])
def test_unknown_schema_is_rejected(version):
    document = project_to_dict(Project(reference_graph()))
    document["schema_version"] = version
    with pytest.raises(ValueError, match="schema version"):
        project_from_dict(document)


def test_duplicate_ids_dangling_links_and_redefined_types_fail():
    original = project_to_dict(Project(reference_graph()))
    for modify in (
        lambda d: d["graph"]["nodes"].append(deepcopy(d["graph"]["nodes"][0])),
        lambda d: d["graph"]["connections"][0].update(source_port_id="missing"),
        lambda d: d["types"][0].update(kind="scalar"),
        lambda d: d["types"].append(deepcopy(d["types"][0])),
    ):
        document = deepcopy(original)
        modify(document)
        with pytest.raises(ValueError):
            project_from_dict(document)


def test_duplicate_json_keys_are_rejected(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"format":"nodedge.project","format":"other"}')
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        load_project(path)


@pytest.mark.parametrize("fixture", LEGACY_EXAMPLES, ids=lambda p: p.parent.name)
def test_inherited_example_migrates_losslessly_with_diagnostics(fixture, tmp_path):
    raw = json.loads(fixture.read_text())
    result = migrate_legacy(raw)
    assert "legacy-migrated" in {d.code for d in result.diagnostics}
    assert len(result.project.graph.nodes) == len(raw["nodes"])
    assert len(result.project.graph.connections) == len(raw["edges"])
    path = tmp_path / "migrated.json"
    save_project(result.project, path)
    restored = load_project(path)
    assert restored.graph.nodes == result.project.graph.nodes
    assert restored.graph.connections == result.project.graph.connections
    assert restored.metadata["legacy_node_data"] == {
        f"legacy:node:{n['id']}": n for n in raw["nodes"]
    }
    assert restored.metadata["legacy"].get("simulator") == raw.get("simulator")
    assert migrate_legacy(raw).project.graph.nodes == restored.graph.nodes


def test_migration_reports_unfinished_edges_and_rejects_broken_complete_links():
    raw = json.loads((ROOT / "examples/calculator/calculator.json").read_text())
    raw["edges"].append({"id": "drag", "source": None, "target": None})
    result = migrate_legacy(raw)
    assert "unfinished-link" in {d.code for d in result.diagnostics}
    raw["edges"][-1].update(source="missing", target="missing")
    with pytest.raises(ValueError, match="Unknown port"):
        migrate_legacy(raw)


def test_legacy_reversed_connection_is_normalized():
    raw = json.loads((ROOT / "examples/calculator/calculator.json").read_text())
    expected = migrate_legacy(raw).project.graph.connections
    edge = raw["edges"][0]
    edge["source"], edge["target"] = edge["target"], edge["source"]
    assert migrate_legacy(raw).project.graph.connections == expected
