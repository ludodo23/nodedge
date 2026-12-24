# Nodedge numerical components

This standalone distribution exposes the inherited stateless NumPy functions as explicitly trusted scalar and one-dimensional vector components. Install it into the same environment as Nodedge 0.6.0 and launch with `--trust-plugin nodedge_numerics`. The basic plugin supplies constants and arithmetic.

From the repository root, after the [host and basic plugin setup](../nodedge-basic/README.md), install and enable the numerics plugin explicitly.

```bash
pdm run python -m pip install --no-deps ./plugins/nodedge-numerics
pdm run python -m nodedge --trust-plugin nodedge_basic --trust-plugin nodedge_numerics
```

Inputs are finite, unitless scalars or one-dimensional vectors of finite numbers. The Vector Constant component accepts a JSON array, for example `[1, 4, 9]`. Vector binary operations require identical lengths and never broadcast implicitly. Comparisons produce booleans or boolean vectors. Domain and floating-point errors are propagated as component failures.

The plugin registers `numerics.vector` and `numerics.bool_vector` as dynamic one-dimensional types. A project created through the Python API must include the plugin type descriptors in its `TypeRegistry` before saving. The CLI verifies that saved descriptors agree with the installed trusted plugin. Shapes, physical dimensions, units, frames and epochs do not convert implicitly.

Multidimensional arrays, physical-unit arithmetic and transformations of frames or epochs are not implemented by this plugin. Stateful simulation components, including integration and transfer functions, are tracked in [#82](https://github.com/ludodo23/nodedge/issues/82). The legacy arbitrary Python block is not part of this package.
