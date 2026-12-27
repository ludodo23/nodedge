# Nodedge SMP host

This package provides the Qt session and the native host sources. Build the executable from the repository with CMake and an installed SMP kernel. The example target uses the Cadence factory in the sibling adapter. See docs/development/smp.md for setup and limits.

The host loads trusted modules and Level 2 documents, connects once and registers project events with IScheduler. It exchanges NODEDGE-SMP/1 JSON lines with the Qt client over private pipes. Only the child accesses the simulator. Every operation runs on the simulator thread. The protocol is internal to Nodedge.
