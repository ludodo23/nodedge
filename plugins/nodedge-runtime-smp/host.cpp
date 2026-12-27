#include <Smp/IComposite.h>
#include <Smp/IContainer.h>
#include <Smp/IComponent.h>
#include <Smp/IEntryPoint.h>
#include <Smp/ISimpleField.h>
#include <Smp/ISimulator.h>
#include <Smp/Services/IResolver.h>
#include <Smp/Services/IScheduler.h>
#include <Smp/Services/ITimeKeeper.h>
#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <nlohmann/json.hpp>
#include <stdexcept>

namespace {
using namespace Smp;
using Json = nlohmann::json;

class Boundary final : public IEntryPoint {
  ISimulator &sim;
public:
  mutable bool reached = false;
  explicit Boundary(ISimulator &s) : sim(s) {}
  String8 GetName() const override { return "NodedgeBoundary"; }
  String8 GetDescription() const override { return "Hold after this simulation instant"; }
  IObject *GetParent() const override { return &sim; }
  IObject *GetChild(String8) const override { return nullptr; }
  void Execute() const override {
    reached = true;
    sim.Hold(false);
  }
};

using Components = std::map<std::string, IComponent *>;
void collect(IComposite &root, const std::string &prefix, Components &result) {
  for (auto container : *root.GetContainers())
    for (auto component : *container->GetComponents()) {
      auto path = prefix + "/" + component->GetName();
      result.emplace(path, component);
      if (auto nested = dynamic_cast<IComposite *>(component))
        collect(*nested, path, result);
    }
}

Int64 number(const Json &value) {
  if (!value.is_number_integer() || value.get<Int64>() < 0)
    throw std::invalid_argument("Expected non-negative integer");
  return value.get<Int64>();
}

struct Job {
  std::string path;
  Int64 period, deadline, repeats;
};
} // namespace

void serve(Smp::ISimulator &sim) {
  using namespace Smp;
  auto scheduler = sim.GetScheduler();
  auto clock = sim.GetTimeKeeper();
  std::map<Services::EventId, Job> jobs;
  std::ifstream input("schedule.json");
  auto schedule = Json::parse(input);
  for (auto &row : schedule) {
    auto path = "/" + row.at(0).get<std::string>();
    auto ep = dynamic_cast<IEntryPoint *>(sim.GetResolver()->ResolveAbsolute(path.c_str()));
    if (!ep)
      throw std::invalid_argument("Unknown entry point " + path);
    auto start = number(row.at(1)), cycle = number(row.at(2)), repeat = number(row.at(3));
    if (repeat && (!cycle || repeat > (INT64_MAX - start) / cycle))
      throw std::invalid_argument("Invalid schedule");
    auto id = scheduler->AddSimulationTimeEvent(ep, start, cycle, repeat);
    if (repeat)
      jobs.emplace(id, Job{path, cycle, start, repeat});
  }

  using Kind = PrimitiveTypeKind;
  auto inputs = [](const Components &components) {
    std::map<std::string, ISimpleField *> fields;
    for (auto &[name, component] : components)
      if (auto published = component->GetFields())
        for (auto field : *published)
          if (auto scalar = dynamic_cast<ISimpleField *>(field))
            if (scalar->GetPrimitiveTypeKind() != Kind::PTK_String8)
              fields.emplace(name + "/" + field->GetName(), scalar);
    return fields;
  };
  auto writable = [](ISimpleField *field) {
    return field->IsInput() && field->GetPrimitiveTypeKind() == Kind::PTK_Float64;
  };
  auto report = [&](bool held) {
    Components components;
    collect(sim, "", components);
    Json state = {{"time_ns", clock->GetSimulationTime()},
                  {"next_ns", scheduler->GetNextScheduledEventTime()},
                  {"held", held}, {"fields", Json::object()},
                  {"components", Json::array()}, {"jobs", Json::array()}};
    for (auto &[name, component] : components)
      state["components"].push_back(name);
    for (auto &[path, field] : inputs(components))
      state["fields"][path] = {{"value", static_cast<double>(field->GetValue())},
                              {"writable", writable(field)}};
    for (auto &[id, job] : jobs)
      if (job.repeats && scheduler->IsEventScheduled(id))
        state["jobs"].push_back({{"id", id}, {"period_ns", job.period},
                                 {"path", job.path}});
    return state;
  };
  auto send = [](const Json &reply) {
    std::cout << "NODEDGE-SMP/1 " << reply.dump() << std::endl;
  };
  send(report(false));
  char line[8192];
  while (std::cin.getline(line, sizeof line)) {
    bool held = false;
    bool executing = false;
    try {
      auto request = Json::parse(line);
      auto op = request.at("op").get<std::string>();
      if (op == "stop")
        return;
      if (op == "step") {
        if (scheduler->GetNextScheduledEventTime() == INT64_MAX)
          throw std::invalid_argument("No simulation event pending");
        executing = true;
        Boundary boundary(sim);
        auto delay = scheduler->GetNextScheduledEventTime() - clock->GetSimulationTime();
        auto id = scheduler->AddSimulationTimeEvent(&boundary, delay, 0, 0);
        sim.Run();
        if (scheduler->IsEventScheduled(id))
          scheduler->RemoveEvent(id);
        for (auto &[key, job] : jobs)
          if (job.repeats && job.deadline == clock->GetSimulationTime() &&
              scheduler->IsEventScheduled(key)) {
            job.deadline += job.period;
            --job.repeats;
          }
        held = !boundary.reached || scheduler->GetNextScheduledEventTime() == INT64_MAX;
      } else if (op == "period") {
        auto id = number(request.at("id"));
        auto period = number(request.at("period_ns"));
        auto &job = jobs.at(id);
        if (!period || !job.repeats || !scheduler->IsEventScheduled(id) ||
            job.repeats > (INT64_MAX - job.deadline) / period)
          throw std::invalid_argument("Invalid periodic event");
        scheduler->SetEventCycleTime(id, period);
        job.period = period;
      } else if (op == "write") {
        Components components;
        collect(sim, "", components);
        auto field = inputs(components).at(request.at("path").get<std::string>());
        auto value = request.at("value").get<double>();
        if (!writable(field) || !std::isfinite(value))
          throw std::invalid_argument("Expected a finite Float64 input");
        field->SetValue(AnySimple(Kind::PTK_Float64, value));
      } else if (op != "inspect") {
        throw std::invalid_argument("Unknown operation");
      }
      send(report(held));
    } catch (const std::exception &error) {
      if (executing)
        throw;
      send({{"error", error.what()}});
    }
  }
}
