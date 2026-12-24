# Nodedge basic components

This standalone distribution supplies `basic.constant`, `basic.add`, `basic.subtract`, `basic.multiply` and `basic.divide` as scalar plugin components. Nodedge itself starts without computational blocks. Each component is registered through the public SDK when the caller explicitly trusts the `nodedge_basic` entry point.

Install the host and this package into the same environment. With the PDM development setup from the repository root, an example session is

```bash
pdm run python -m ensurepip --upgrade
pdm run python -m pip install --no-deps ./plugins/nodedge-basic
pdm run python -m nodedge.core run plugins/nodedge-basic/examples/addition.project.json --mode workflow --trust-plugin nodedge_basic
pdm run python -m nodedge --trust-plugin nodedge_basic
```

The example project computes 2 + 3. In the editor, add two Constant blocks and an Add block from the Basic category, set their values in the inspector and connect them. Select **Simulation → Evaluate all nodes** to compute the displayed result. Plugins execute with the application's permissions. Install and trust code only from sources you accept.

Only finite scalar values are supported in this initial package. The [numerics plugin](../nodedge-numerics/README.md) provides stateless NumPy operations on scalars and vectors. Multidimensional arrays and the legacy Python block are not included. Stateful integration and transfer-function components are tracked in [#82](https://github.com/ludodo23/nodedge/issues/82). The old model format is not supported by this package. The inherited Python code generator cannot represent plugin components. Use the headless workflow instead.
