# SMP projects and Cadence

## Run the reference scenario

Build [Cadence 0.7.0](https://github.com/ludodo23/cadence/tree/91504a44541be9830f00742db6a7b35db38148d1) with its telemetry example and [Clé 0.8.0](https://github.com/ludodo23/cle). Make their shared libraries available to the OS loader. The Linux reference run used GCC 14, the bundled ECSS interfaces and the Clé sources required by the telemetry example. Native binaries are supplied separately.

From the Nodedge checkout in an environment with its dependencies installed, adjust both absolute paths below.

```sh
python -m pip install . ./plugins/nodedge-smp ./plugins/nodedge-runtime-smp ./plugins/nodedge-runtime-cadence
export NODEDGE_CADENCE=/opt/cadence/bin/cadence
export NODEDGE_CADENCE_MODULES='{"telemetry":"/opt/cadence/lib/libtelemetry.so"}'
python -m nodedge --trust-plugin nodedge_runtime_cadence
```

Open **View → Simulation Studio**, choose **Cadence SMP**, browse to `examples/smp/telemetry.json` and start. Select `/Counter/Samples` to inspect the dimensionless signal. **Edit configuration** opens the same tool as `nodedge-smp`. The latter runs independently of the launcher.

Only trust reviewed native code and scenarios. Each module name in the project selects an installed library from the environment mapping. All entries in that mapping are available to projects. The launcher runs with your permissions in a temporary directory. The thread backend reads its CSV output. No host solver or dynamics plugin is required.

```sh
python -m nodedge.core simulate --runtime smp.cadence --backend thread \
  --configuration examples/smp/telemetry.json --trust-plugin nodedge_runtime_cadence
NODEDGE_TEST_CADENCE=1 python -m pytest tests/smp_test.py
```

The optional integration test runs the launcher directly with the exported schedule and compares its CSV to `examples/smp/expected.json` (nanoseconds, count), then runs the adapter. Sensor normally samples at 1, 2 and 3 ms. An extra trigger at 500000 ns brings the third count forward to 2 ms. Cadence records the 0.5 ms reading twice during task dispatch. Studio keeps the final value per channel at each instant, giving counts 0, 1, 2, 3 at 0, 0.5, 1, 2 ms.

## Edit and export

1. Open a JSON project or import a UTF-8 catalogue such as `examples/smp/telemetry.smpcat`. Review the descriptors and warnings. Saving embeds the catalogue in the JSON file.
2. Enter symbolic module names in load order. Add each instance, its catalogue type name and either `existing` for components supplied at module initialization or `factory` for a new model. The telemetry module registers both Sensor and Counter. A factory must be registered under the model name.
3. Link output to input or event source to sink with `Instance.Member` paths. Fields require identical type references and units. Each target has at most one source in this profile.
4. Schedule entry points using integer simulation nanoseconds. Repeats count additional calls and require a positive cycle. Enter zero for cycle and repeats for a single call. Cadence decides when to dispatch.
5. Add recorded fields as `/Instance/Field` and copy the catalogue unit (empty if unspecified). Validate, then save the project for Studio or export into an empty folder for inspection. Export emits one .smpasb per factory instance followed by optional .smplnk and .smpsed files. Existing components need no assembly file.

## Coverage and limits

The profile targets [ECSS-E-ST-40-07C Rev.1 Level 1](https://ecss.nl/standard/ecss-e-st-40-07c-rev-1-simulation-modelling-platform-level-1-5-august-2025/) and [ECSS-E-ST-40-08C Level 2](https://ecss.nl/standard/ecss-e-st-40-08c-simulation-modelling-platform-level-2-5-august-2025/), 5 August 2025. See [Cadence coverage](https://github.com/ludodo23/cadence/blob/91504a44541be9830f00742db6a7b35db38148d1/COVERAGE.md), especially 1640154–1640157. Validation checks the supported profile only. No XSD or ECSS conformance certification is implied.

* Import accepts the 2025 Catalogue namespace with unqualified children, model and service types, fields, entry points, events, references and containers. Type links are opaque identifiers. Flat names must be unique. Unsupported child constructs produce warnings. External documents, inheritance resolution, nested assembly, interface wiring, field overrides (.smpcfg), mission and wall-clock scheduling are outside this version. Runtime publication and factory availability are checked by Cadence.
* Cadence 0.7 supports launch and termination. Stop terminates the child and may lose buffered output. A suspension ends the launcher session. Resume, pause, step and deterministic replay are unavailable. CSV buffering can delay display until exit. The reader limits records to 4096 bytes and holds one instant of up to 256 channels. Temporary recording disk usage depends on run length. Studio stores floating-point seconds, so very large times may lose nanosecond precision. Incomplete frames and non-increasing converted instants fail validation.
* XSMP is a candidate for a separate adapter. Verify catalogue edition, package loading, scheduler control and telemetry with its own reference test first. [SiMPhonie](https://github.com/seeduvax/simphonie) is a third-party partial implementation for training and prototyping. Its document support, lifecycle and telemetry remain unverified here. Neither target is advertised as executable in M6.

## Interactive session (M6.1)

Build [Cadence 0.8 and the example modules](https://github.com/ludodo23/cadence/pull/2) with the Clé examples enabled. Install the three Python packages above. Build the Nodedge host with a C++20 toolchain matching the kernel ABI. CMake needs the cadence and nlohmann_json config packages. For Conan 2, once cadence/0.8.0 and ecss-smp/2025.3.0 are in the local cache, run these commands from the Nodedge checkout.

```sh
conan install --requires=cadence/0.8.0 --requires=nlohmann_json/3.12.0 -s compiler.cppstd=20 -g CMakeDeps -g CMakeToolchain -of build/smp --build=missing
cmake -S plugins/nodedge-runtime-smp -B build/smp -DCMAKE_TOOLCHAIN_FILE="$PWD/build/smp/conan_toolchain.cmake" -DCMAKE_BUILD_TYPE=Release
cmake --build build/smp --config Release
. build/smp/conanrun.sh
export NODEDGE_SMP_CADENCE_HOST="$PWD/build/smp/nodedge-smp-cadence"
export NODEDGE_CADENCE_MODULES='{"telemetry":"/opt/cadence/lib/libtelemetry.so","telemetry_manual":"/opt/cadence/lib/libtelemetry_manual.so"}'
python -m nodedge --trust-plugin nodedge_runtime_cadence
```

Adapt paths for the installed modules and loader. The manual module leaves scheduling to the host. The ordinary telemetry module schedules itself. The live session does not use NODEDGE_CADENCE, which remains the batch launcher path.

1. Select **Cadence SMP** in Simulation Studio, browse to `examples/smp/interactive.json` and choose **Interactive session**. The kernel waits after connecting. Select `/Sensor/Reading` from the signal list.
2. Enter 2 for `/Sensor/Gain` and click **Write input**. Select the Sample job and set its cycle to `500 Hz`. The first outstanding deadline stays at 1 ms. The subsequent deadlines become 3 and 5 ms.
3. **Step instant** once. **Advance by** `2 ms` then **Play / Resume**. Expect readings 2, 4 and 6. **Pause** stops requesting events after any outstanding dispatch. The demo ends very quickly, so use Step to inspect each change. **Stop** ends the child, with forced termination after 1.5 s if necessary. **Reset** starts a fresh process after Stop.
4. To reproduce the native regression tests set both `NODEDGE_TEST_INTERACTIVE=1` and `NODEDGE_TEST_CADENCE=1` before running pytest on tests/smp_test.py. The regular CI suite can run without native modules.

Nodedge owns the local NODEDGE-SMP/1 protocol and child process. The Cadence adapter provides createSimulatorL2(). The common host loads assemblies and links through ISimulatorL2, connects, resolves entry points and registers project schedule rows through IScheduler. It retains only the returned event identifiers. It never loads the same schedule twice. Only those recurring project events can be retimed. Private model events still execute.

**Step instant** schedules a one-shot IEntryPoint at the next simulation deadline and calls Run. That callback requests Hold(false), allowing simultaneous events to finish. An earlier immediate hold stops playback. A model requesting a deferred hold at the same instant is indistinguishable from the host hold. Play requests another instant 40 ms after each response for display pacing. Pause stops requests after the current instant. Advance by drains deadlines through the target without inserting synthetic time steps. Use simulation-time scenarios without Zulu events or unbounded zero-time loops.

The live plot keeps 4096 instants. Use batch mode for recorded run manifests. Only published Float64 inputs are writable. Changes are session-local. Stop ends the child, with forced termination after 1.5 s if needed. Other kernels require a compatible factory, loading profile and separate validation.

### Graphical configuration

In **Edit configuration → Assembly**, drag a catalogue type to the canvas and name the instance. Click an output then a compatible input. The Instances and Links tables share the same data and allow corrections or deletion. The canvas uses temporary positions. Mark self-registered models as existing in Instances. Creating a factory model requires a native factory, which the telemetry example does not register. Change topology before launching the session. Cycle cells accept ns, ms, s or Hz, rounded to the nearest nanosecond. Use 0 for a single call.
