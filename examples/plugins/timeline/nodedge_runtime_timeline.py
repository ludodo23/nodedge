"""Small autonomous data source for validating a host without numerical plugins."""

from nodedge.sdk import Plugin

plugin = Plugin("demo")


@plugin.runtime(
    "timeline",
    title="Recorded timeline",
    version="0.1.0",
    backends=("thread", "process"),
    controls=("pause", "resume", "step"),
    reproducible=True,
)
class Timeline:
    def __init__(self, config):
        self.units = config["units"]
        self.events = config["events"]

    def samples(self, cancel):
        for stamp, values in self.events:
            if cancel.is_set():
                break
            yield stamp, values

    def close(self):
        pass
