"""Translate recorded simulation time and units to native Dats MDF channels."""

from itertools import islice
import json
from pathlib import Path

from asammdf import MDF, Signal
import numpy as np


def export_mdf(folder):
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest["protocol"] != 1 or manifest["status"] not in ("completed", "stopped"):
        raise ValueError("Run has no finalized dataset")
    units = manifest["units"]
    with MDF() as log, (folder / "samples.jsonl").open(encoding="utf-8") as stream:

        def rows():
            for line in stream:
                t, values = json.loads(line)
                yield (t, *(values[k] for k in units))

        iterator = rows()
        count = 0
        last = -np.inf
        while chunk := list(islice(iterator, 8192)):
            values = np.asarray(chunk, dtype=np.float64)
            if (
                not np.isfinite(values).all()
                or values[0, 0] <= last
                or np.any(np.diff(values[:, 0]) <= 0)
            ):
                raise ValueError("Invalid recorded time series")
            if count == 0:
                signals = [
                    Signal(
                        samples=values[:, i], timestamps=values[:, 0], name=k, unit=unit
                    )
                    for i, (k, unit) in enumerate(units.items(), 1)
                ]
                log.append(signals, common_timebase=True)
            else:
                log.extend(0, [(column, None) for column in values.T])
            count += len(values)
            last = values[-1, 0]
        expected = (
            manifest["samples_recorded"]
            if "samples_recorded" in manifest
            else manifest["steps_recorded"] + 1
        )
        if count != expected or not count:
            raise ValueError("Incomplete recording")
        return log.save(folder / f"simulation-{folder.name}.mf4", overwrite=True)
