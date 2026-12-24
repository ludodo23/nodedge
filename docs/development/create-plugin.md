# Your first plugin

Use Nodedge 0.8.0 or later. A function, a decorator and a namespace are enough for a scalar block. This file is a complete example.

```python
from nodedge.sdk import Plugin

plugin = Plugin("mechanics")


@plugin.block(units={"mass": "kg"}, bounds={"mass": (0, None)})
def force(acceleration, mass=10.0):
    """Multiply acceleration by mass."""
    return acceleration * mass
```

Save it as `mechanics.py`. Run `nodedge --plugin-file mechanics.py` for one session. Only use files you trust. To work entirely in the GUI, start with the example below.

## Create and run without a terminal

1. Open the model editor and select **View → Plugin Manager → Create plugin…**.
2. Enter `mechanics`, then choose a parent directory. Nodedge creates a new folder called `nodedge-mechanics`. Existing directories are left untouched.
3. Choose **Save selection**, confirm trust and restart Nodedge. Open a new model and find the **mechanics** library.
4. Connect **Source** to **Gain** and choose **Simulation → Evaluate all nodes**. The result is 6. Change the factor to 4 and evaluate again to get 12.
5. Edit `nodedge_mechanics.py` to add your functions. For example, copy the decorator and function above below the existing Gain function. To authorize the edited file, check it again in Plugin Manager and save. Use the session flag during development to skip persistent configuration.

## Create from a terminal

Run these commands in the environment where Nodedge is installed. In a PDM checkout, prefix each command with `pdm run`. The console command also works as `python -m nodedge`.

```sh
nodedge plugin create mechanics
cd nodedge-mechanics
python nodedge_mechanics.py
nodedge plugin check nodedge_mechanics.py
nodedge --plugin-file nodedge_mechanics.py
```

The Python command runs the generated example assertion. The check command executes trusted module initialization and lists registered descriptors without starting Qt. It does not evaluate arbitrary inputs or guarantee that a custom widget renders.

## Function conventions

| Python | Editor |
|---|---|
| Function name | Stable ID within the namespace, e.g. `mechanics.force` |
| Docstring | Tooltip |
| Required argument | Input port, up to two |
| Argument with a default | Editable parameter |
| Return value | One output that supports multiple connections |

Supported scalar types are `float`, `int`, `bool` and `str`. Unannotated inputs and results default to float. Parameter types default to the type of the default value, so use `2.0` for a floating-point control. Units and inclusive bounds apply to parameters only. Use `@plugin.block(title="Force", output="force", version="2")` to override presentation, port name and descriptor version. Increment the descriptor version for incompatible changes. The decorated function remains callable in ordinary Python tests.

For a read-only panel widget, add a factory to the same module. Keep Qt imports inside the factory.

```python
@plugin.widget("number", "integer")
def display(parent):
    from PySide6.QtWidgets import QLCDNumber

    class Display(QLCDNumber):
        def setValue(self, value):
            self.display(value)

    return Display(12, parent)
```

Use the [full SDK](plugin-lifecycle.md) for plugin lifecycle hooks, vector types and advanced executors. See [Panel Designer](panel-designer.md) for the widget interface.

## Share a plugin

Commit the generated folder to its own repository. The generated `pyproject.toml` declares the entry point, package version and minimum host version. Update its dependencies if you use other libraries. Build a wheel with `python -m pip wheel --no-deps .` or install the folder directly. For installed packages use `--trust-plugin nodedge_mechanics` in the GUI or headless runtime. Avoid loading the same plugin twice from a file and an installed distribution.

## Trust and installation

Plugin Manager lists installed entry points without importing their modules. Install a folder, a wheel, or a GitHub repository using `owner/repository@tag` or preferably a full commit ID. Basic and Numerics shortcuts use the fork's v0.7.0 sources. GitHub installations require Git and repository access. Installation requires a virtual environment with pip or uv. It can execute build code and change installed files. Only install trusted software.

The manager installs with `--no-deps` and runs a dependency check. Missing dependencies and conflicts appear in the log. Resolve them in the same environment before enabling the plugin. A failed check does not undo installation. Disabling a plugin removes its automatic activation and leaves the package installed.

Selections apply after restarting the desktop app. The per-environment file under `~/.nodedge/<environment-id>/plugins.lock` pins installed distribution names, versions and entry points, or a local file's absolute path and SHA-256 digest. Changed pins require review. The lock does not verify installed package contents or imported dependencies, and does not restore an environment. It is local user configuration. Projects never grant trust. Command-line trust applies only to that launch. Plugins execute in process with your permissions.
