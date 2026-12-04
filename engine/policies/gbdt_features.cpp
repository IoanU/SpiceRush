// F_STORE features (bots/learn/surrogate.py) computed from an AuctionObs, exactly as
// bots/learn/datagen.py store_features() computes them from the map + public settings.
#include <algorithm>
#include <map>

#include "gbdt.hpp"

namespace spice::gbdt {
std::array<double, kNumFeatures> store_features(const AuctionObs& o, int si) {
  const MapSpec& m = *o.map;
  std::map<int, double> pop;
  double total_pop = 0;
  for (const auto& z : m.zones) {
    pop[z.id] = z.population;
    total_pop += z.population;
  }
  std::map<int, int> members;
  int n_zone_stores = 0;
  for (const auto& s : m.stores) {
    for (int z : s.zones) ++members[z];
    if (!s.zones.empty()) ++n_zone_stores;
  }
  double psum = 0, pmax = 0, share = 0, msum = 0, mmax = 0;
  int nz = 0, nm = 0;
  for (int z : m.stores[si].zones) {
    auto p = pop.find(z);
    if (p != pop.end()) {
      psum += p->second;
      pmax = std::max(pmax, p->second);
      ++nz;
    }
    auto mm = members.find(z);
    if (mm != members.end()) {
      msum += mm->second;
      mmax = std::max<double>(mmax, mm->second);
      ++nm;
      if (p != pop.end()) share += p->second / mm->second;
    }
  }
  double wsum = 0, wmin = 0, caps = 0;
  for (size_t k = 0; k < m.suppliers.size(); ++k) {
    wsum += m.suppliers[k].price;
    wmin = k == 0 ? m.suppliers[k].price : std::min<double>(wmin, m.suppliers[k].price);
    caps += m.suppliers[k].capacity;
  }
  int closed = 0;
  for (int w : o.closed_winner) closed += w != -2;
  const double shelf = m.stores[si].shelf_capacity;
  const double nzs = std::max(1, n_zone_stores);
  return {shelf,
          static_cast<double>(nz),
          psum,
          pmax,
          nm ? msum / nm : 0.0,
          mmax,
          share,
          shelf / std::max(1.0, share),
          static_cast<double>(m.stores.size()),
          static_cast<double>(n_zone_stores),
          static_cast<double>(m.zones.size()),
          total_pop,
          static_cast<double>(o.n_teams),
          static_cast<double>(o.max_stores_per_team),
          o.n_teams * o.max_stores_per_team / nzs,
          m.suppliers.empty() ? 0.0 : wsum / m.suppliers.size(),
          wmin,
          caps / std::max(1.0, total_pop),
          o.open_rounds.empty() ? 0.0 : 1.0,
          closed / std::max(1.0, nzs - 1)};
}
}  // namespace spice::gbdt
