// spicesim CLI (X3).  spicesim batch <config.json> <out_dir>   — see batch.hpp for the config.
#include <cstdio>
#include <fstream>
#include <string>

#include "batch.hpp"
#include "json.hpp"

int main(int argc, char** argv) {
  if (argc != 4 || std::string(argv[1]) != "batch") {
    std::fprintf(stderr, "usage: spicesim batch <config.json> <out_dir>\n");
    return 2;
  }
  std::ifstream in(argv[2]);
  if (!in) {
    std::fprintf(stderr, "cannot read %s\n", argv[2]);
    return 2;
  }
  nlohmann::json cfg;
  try {
    cfg = nlohmann::json::parse(in);
  } catch (const std::exception& e) {
    std::fprintf(stderr, "bad config: %s\n", e.what());
    return 2;
  }
  std::string err;
  if (spice::run_batch(cfg, argv[3], &err) != 0) {
    std::fprintf(stderr, "batch failed: %s\n", err.c_str());
    return 1;
  }
  std::printf("done -> %s\n", argv[3]);
  return 0;
}
