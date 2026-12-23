import pytest

from nodedge.core.plugins import API_VERSION, Plugin, PluginSession


def make_plugin(name, active, stopped):
    return Plugin(name, API_VERSION, active, stopped)


def test_contract_validation():
    with pytest.raises(ValueError, match="namespaced"):
        make_plugin("scale", lambda ctx: None, lambda: None)
    with pytest.raises(ValueError, match="version"):
        Plugin("example.scale", 99, lambda ctx: None, lambda: None)
    with pytest.raises(ValueError, match="callbacks"):
        Plugin("example.scale", API_VERSION, None, lambda: None)


def test_activation_isolation_and_reverse_shutdown():
    events = []
    session = PluginSession()
    first = make_plugin("example.first", lambda ctx: events.append("first+"), lambda: events.append("first-"))
    second = make_plugin("example.second", lambda ctx: events.append("second+"), lambda: events.append("second-"))
    one = session.activate(first)
    two = session.activate(second)
    assert one.executors is not two.executors
    with pytest.raises(ValueError, match="already active"):
        session.activate(first)
    assert session.close() == ()
    assert events == ["first+", "second+", "second-", "first-"]
    assert session.active_ids == ()
    assert session.close() == ()
    with pytest.raises(RuntimeError, match="closed"):
        session.activate(first)


def test_failure_cleanup_and_shutdown_errors_do_not_block_other_plugins():
    events = []
    session = PluginSession()
    def fail(_):
        raise ValueError("activation failed")
    def fail_close():
        events.append("cleanup")
        raise RuntimeError("cleanup failed")
    with pytest.raises(ValueError, match="activation failed") as exc:
        session.activate(make_plugin("example.fail", fail, fail_close))
    assert isinstance(exc.value.__cause__, RuntimeError)
    assert session.active_ids == ()
    session.activate(make_plugin("example.good", lambda ctx: None, lambda: events.append("good")))
    session.activate(make_plugin("example.bad", lambda ctx: None, fail_close))
    errors = session.close()
    assert len(errors) == 1 and errors[0][0] == "example.bad"
    assert events == ["cleanup", "cleanup", "good"]
