# Astro integration audit (#22)

Review target [Astro fe4db7c](https://github.com/ludodo23/astro/tree/fe4db7cfb702be57b6b81ebc26aa93a5566dae0c), version 0.1.0. Linux x86-64, GCC 14.2, CMake 3.31.10, Ninja, Conan 2.35.0, fresh Conan home and the default public ConanCenter remote. No changes were made to Astro. The remote main branch was rechecked on 2026-12-23 and still points to this revision.

## Reproduction from the Astro checkout

```bash
cmake -S . -B build/default -G Ninja
cmake --build build/default
cmake -S . -B build/tests -G Ninja -DASTRO_BUILD_TESTS=ON
g++ -std=c++20 -Iinclude -fsyntax-only -x c++ include/propagators/kepler_propagator.hpp
conan profile detect
conan graph info .
git grep -n KeplerPropagator -- include src
```

| Check | Observation | Consequence for bindings |
|---|---|---|
| Default CMake | Configuration succeeds. Ninja reports no work. The astro target is INTERFACE with source files attached as usage requirements. | No compiled library is produced. Conan advertises a library named astro and looks for binaries under the source tree. Its package does not provide those interface source files. |
| CMake tests | Configuration fails at add_subdirectory(tests). There is no tests directory. | No reference numerical suite at this revision. |
| Kepler header | The compiler cannot resolve astro/propagators/propagator.hpp with the declared include root. Headers are directly under include/core, include/trajectory and include/propagators. Several headers also reference frame_registry.hpp while the file is frames_registry.hpp. | A downstream translation unit cannot consume the public API as declared. |
| Conan graph | The Eigen recipe resolves. ConanCenter cannot resolve orbit/0.1.0. The graph stops there. | See the local recipe exports below for resolution of the full dependency graph. |
| CMake dependencies | The recipe emits CMakeDeps and CMakeToolchain. The build references conanbuildinfo.cmake and provides no find_package calls for its imported targets. The frames comment mentions 0.3.0 and the recipe requires 0.1.0. | Validate imported target names and versions in a clean consumer project. |
| Symbols | The Kepler constructor and propagate method have declarations only. The base class is declared under astro::propagation and defined under astro::propagators. Trajectory definitions use astro while the header declares astro::trajectory. | Resolving dependencies alone cannot yield a linkable Kepler propagation. |

## Follow-up with project recipes

The default ConanCenter configuration cannot discover all project recipes. The following source revisions exported into an isolated Conan home with the exact requirements. Check out the referenced commits in sibling folders. The default branches of frames and interpolation currently declare newer versions.

| Local checkout | Reference | Recipe |
|---|---|---|
| orbit | [ebad6f6](https://github.com/ludodo23/orbit/tree/ebad6f6331833c603fa5631fd44fc071b69f169e) | orbit/0.1.0 |
| times | [6db6d91](https://github.com/ludodo23/times/tree/6db6d919361beeb7758be607284c47dad52fa16c) | times/0.1.0 |
| frames | [v0.1.0](https://github.com/ludodo23/frames/tree/6559ef824228d3323a6e9c711be80d78716ddc19) | frames/0.1.0 |
| interpolation | [v0.2.0](https://github.com/ludodo23/interpolation/tree/eb72cdd18b9710b4608d811a03c5e3c99b3dfb94) | interpolation/0.2.0, required by frames |

From Astro, use trusted recipes only. The first graph command contacts ConanCenter and populates the recipe cache. The second checks the offline build plan.

```bash
export CONAN_HOME="$PWD/../astro-conan-home"
conan profile detect
for recipe in orbit times frames interpolation
do
  conan export "../$recipe"
done
conan graph info . -s compiler.cppstd=20
conan graph info . -s compiler.cppstd=20 --build=missing --no-remote
```

With those exports, ConanCenter resolved the remaining recipes, including mp-units/2.4.0 and calceph/3.5.5. Several binary packages were unavailable for this profile. The offline source build plan succeeded. Actual package builds, header compatibility and linking remain unverified. These checks do not resolve the missing Kepler implementation.

## Integration decision

Defer #23–28 until Astro supplies a linkable propagator and a numerical reference. Its [ADR 0015](https://github.com/ludodo23/astro/blob/fe4db7cfb702be57b6b81ebc26aa93a5566dae0c/docs/adr/0015-python-bindings.md) proposes optional bindings with an independent Python lifecycle. No orbit algorithm belongs in the Nodedge GUI.

The visible declarations suggest a Cartesian initial state, an epoch and a frame, a propagation interval and an owned trajectory queried at absolute times. They cannot establish supported units, time scales, gravitational parameter selection or numerical tolerance. Obtain those conventions and an independent reference case upstream. Then validate an installed C++ consumer, optional pybind11 wheel with owned trajectory arrays, GIL and error handling tests, and a separately installed Nodedge plugin. Verify propagation parity, units, frame and epoch metadata before exposing a reference scenario.

## M3 dependency status

The full M3 acceptance requires a separately installable native binding, a Nodedge plugin, numerical parity against an independent reference, and headless and graphical reference scenarios. The current declaration is not a callable implementation, and a successful empty CMake build does not provide a native library. Relevant upstream work includes [Astro #12](https://github.com/ludodo23/astro/issues/12) for the propagator audit and [Astro #32](https://github.com/ludodo23/astro/issues/32) for numerical references. There is no claim of propagation support or numerical accuracy at this revision.

The integration requires the Astro project to expose a compiled and tested propagation API with explicit unit, frame, epoch and gravitational-parameter conventions. Once available, pin that revision and validate a clean native consumer before implementing the binding and independent plugin. Keep the M3 issues open until their individual acceptance checks pass.
