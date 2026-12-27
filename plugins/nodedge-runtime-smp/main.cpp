#include <Smp/ISimulatorL2.h>
#include <iostream>
#include <memory>
#include <string>

// Implemented by the selected kernel adapter.
std::unique_ptr<Smp::ISimulatorL2> createKernel();
void serve(Smp::ISimulator &sim);

int main(int argc, char **argv) try {
  auto kernel = createKernel();
  for (int i = 1; i < argc; ++i) {
    std::string path = argv[i];
    if (path.ends_with(".smpasb"))
      kernel->LoadAssembly(argv[i], "", "", "");
    else if (path.ends_with(".smpcfg"))
      kernel->LoadConfiguration(argv[i], "");
    else if (path.ends_with(".smplnk"))
      kernel->LoadLinkBase(argv[i], "");
    else
      kernel->LoadLibrary(argv[i]);
  }
  kernel->Connect();
  serve(*kernel);
  kernel->Exit();
  return 0;
} catch (const std::exception &error) {
  std::cerr << error.what() << '\n';
  return 1;
}
