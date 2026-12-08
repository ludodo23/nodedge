# PDM development workflow (migration candidate)

Use Python 3.11 as the initial baseline; Python 3.10–3.12 are candidate versions, not validated support claims. Existing frozen direct dependencies are retained to isolate packaging changes. PDM manages dependencies and scripts; setuptools remains the transitional build backend to preserve MANIFEST.in behavior.

## Windows PowerShell

```powershell
py -3.11 -m pip install --user pdm
pdm use 3.11
pdm lock
pdm sync -G:all
pdm run test
pdm run lint
pdm run typecheck
pdm build
pdm run start
```

Commit the generated pdm.lock after resolution and review. Subsequent installs should use pdm sync rather than regenerate the lock. On Linux install Qt system libraries and Xvfb as needed (see existing test workflow). Run GUI smoke tests from a desktop session.

## Regression gates

Before merging: resolve the lock, run the inherited suite, record failures separately from migration regressions, inspect wheel contents and install the wheel in a fresh environment. Check GUI startup, QSS/icons, logging configuration, example loading and Dats. Compare wheel contents with a legacy build where possible. Existing requirements and Tox are retained until parity is established. Ruff and mypy are initially diagnostic, not new mandatory gates.

## Follow-up

CI migration (#3), contributor instructions (#5), license inventory (#4), version bump configuration, release automation and resource paths require review. Do not publish this fork to the upstream PyPI package. No lock or test results are claimed by this initial change.
