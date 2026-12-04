// M5 — compiled GBDT models (generated arrays in gbdt_models.cpp by bots/learn/export_gbdt.py).
// Feature order = bots/learn/surrogate.py F_STORE; store_features() builds it from an AuctionObs.
#pragma once
#include <array>

#include "spice/api.hpp"

namespace spice::gbdt {
enum class ModelId { profit_per_tick = 0, price_q50 = 1, price_q90 = 2 };
constexpr int kNumFeatures = 20;
double predict(ModelId id, const double* x);
// F_STORE features of store si as the bot sees them at auction time
std::array<double, kNumFeatures> store_features(const AuctionObs& o, int si);
}  // namespace spice::gbdt
