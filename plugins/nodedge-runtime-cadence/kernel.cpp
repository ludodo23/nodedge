#include <cadence/runtime.hpp>

std::unique_ptr<Smp::ISimulatorL2> createKernel() {
  return cadence::createSimulatorL2();
}
