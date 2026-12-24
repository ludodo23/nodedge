from dataclasses import replace

import pytest

from nodedge.core import TypeDescriptor, TypeRegistry


def scientific_types():
    types = TypeRegistry()
    types.register(TypeDescriptor("m", unit="m", dimension="length"))
    types.register(TypeDescriptor("km", unit="km", dimension="length"))
    types.register(TypeDescriptor("s", unit="s", dimension="time"))
    return types


def test_units_require_explicit_conversion_and_dimension_agrees():
    types = scientific_types()
    assert not types.compatible("km", "m")
    with pytest.raises(ValueError, match="No explicit conversion"):
        types.convert(2, "km", "m")
    types.register_conversion("km", "m", lambda value: value * 1000)
    assert types.convert(2, "km", "m") == 2000
    assert not types.compatible("km", "m")  # links never insert conversions
    with pytest.raises(ValueError, match="dimension"):
        types.register_conversion("m", "s", lambda value: value)


@pytest.mark.parametrize(
    "metadata",
    [{"shape": (3,), "kind": "array"}, {"frame": "ICRF"}, {"epoch": "J2000"}],
)
def test_scientific_metadata_is_part_of_compatibility(metadata):
    types = TypeRegistry()
    first = TypeDescriptor("first", **metadata)
    second = replace(first, id="second")
    types.register(first)
    types.register(second)
    assert types.compatible("first", "second")
    assert not types.compatible("first", "float")


def test_frame_and_epoch_conversion_is_explicit_and_checks_result():
    types = TypeRegistry()
    types.register(TypeDescriptor("local", frame="local", epoch="now"))
    types.register(TypeDescriptor("global", frame="global", epoch="J2000"))
    with pytest.raises(ValueError, match="explicit conversion"):
        types.convert(2, "local", "global")
    types.register_conversion("local", "global", lambda value: value + 1)
    assert types.convert(2, "local", "global") == 3
    types.register_conversion("global", "local", lambda value: "bad")
    with pytest.raises(ValueError, match="float"):
        types.convert(2, "global", "local")


def test_array_record_and_scalar_value_validation():
    types = TypeRegistry()
    types.register(TypeDescriptor("vector", kind="array", shape=(2, 3)))
    types.register(
        TypeDescriptor("state", kind="record", fields=(("position", "vector"),))
    )
    types.validate_value("state", {"position": [[1, 2, 3], [4, 5, 6]]})
    for bad in ([[1, 2]], [[1, 2, 3], [4, 5, "x"]], True):
        with pytest.raises(ValueError):
            types.validate_value("vector", bad)
    for bad in ({}, {"position": [], "extra": 1}):
        with pytest.raises(ValueError):
            types.validate_value("state", bad)
    for type_id, bad in (
        ("int", True),
        ("float", True),
        ("float", float("nan")),
        ("bool", 1),
        ("str", 3),
    ):
        with pytest.raises(ValueError):
            types.validate_value(type_id, bad)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"unit": "m"},
        {"kind": "unknown"},
        {"shape": (3,)},
        {"kind": "array"},
        {"kind": "array", "shape": (-2,)},
        {"fields": (("x", "float"),)},
    ],
)
def test_invalid_type_descriptor(kwargs):
    with pytest.raises(ValueError):
        TypeDescriptor("bad", **kwargs)


def test_duplicate_unknown_and_recursive_types_are_diagnostic():
    types = TypeRegistry()
    with pytest.raises(ValueError, match="already registered"):
        types.register(TypeDescriptor("float"))
    with pytest.raises(ValueError, match="Unknown type"):
        types.compatible("missing", "float")
    types.register(
        TypeDescriptor("recursive", kind="record", fields=(("self", "recursive"),))
    )
    with pytest.raises(ValueError, match="Recursive"):
        types.validate_value("recursive", {"self": {}})
