package com.hackathon.retail.api;

import com.hackathon.retail.domain.ContractStatus;
import com.hackathon.retail.domain.ShelfInventory;
import com.hackathon.retail.domain.Store;
import com.hackathon.retail.domain.StorePricing;
import com.hackathon.retail.domain.SupplierContract;
import com.hackathon.retail.repository.ShelfInventoryRepository;
import com.hackathon.retail.repository.StorePricingRepository;
import com.hackathon.retail.service.GameScopeService;
import com.hackathon.retail.service.GameStateService;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Read-only observability for the local Simulation Dashboard (/simulator/). One call returns what the
 * public SSE stream does not carry for every team: shelf inventory and prices of all stores, all
 * active/queued/recent contracts and supplier capacity use. It exists only in the {@code local} profile,
 * sits under /admin/ (AdminSecretFilter) and re-checks the admin secret, so production never exposes it.
 */
@RestController
@Profile("local")
public class SimulatorController {
    private final GameScopeService scope;
    private final GameStateService gameState;
    private final ShelfInventoryRepository inventoryRepo;
    private final StorePricingRepository pricingRepo;
    private final String adminSecret;
    private final com.hackathon.retail.service.SimulationClock clock;
    private final com.hackathon.retail.service.BotLauncher bots;

    public SimulatorController(GameScopeService scope, GameStateService gameState,
                               ShelfInventoryRepository inventoryRepo, StorePricingRepository pricingRepo,
                               @Value("${admin.secret}") String adminSecret,
                               com.hackathon.retail.service.SimulationClock clock, com.hackathon.retail.service.BotLauncher bots) {
        this.clock = clock;
        this.bots = bots;
        this.scope = scope;
        this.gameState = gameState;
        this.inventoryRepo = inventoryRepo;
        this.pricingRepo = pricingRepo;
        this.adminSecret = adminSecret;
    }

    @GetMapping("/admin/simulator/snapshot")
    @Transactional(readOnly = true)
    public ResponseEntity<Map<String, Object>> snapshot(HttpServletRequest request) {
        if (adminSecret == null || adminSecret.isBlank() || !adminSecret.equals(request.getHeader("X-Admin-Secret")))
            throw new SecurityException("Invalid admin secret");
        List<Store> stores = scope.stores();
        List<Long> ids = stores.stream().map(Store::getId).toList();
        Map<Long, Integer> stock = new HashMap<>();
        for (ShelfInventory item : inventoryRepo.findByStoreIdIn(ids))
            stock.merge(item.getStore().getId(), item.getQuantity(), Integer::sum);
        List<Map<String, Object>> storeRows = new ArrayList<>();
        for (Store s : stores) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", s.getId());
            m.put("name", s.getName());
            m.put("owner", s.getOwner() != null ? s.getOwner().getName() : null);
            m.put("rating", s.getCurrentRating());
            m.put("shelfCapacity", s.getShelfCapacity());
            m.put("inventory", stock.getOrDefault(s.getId(), 0));
            List<Long> prices = new ArrayList<>();
            for (StorePricing p : pricingRepo.findByStoreId(s.getId())) prices.add(p.getPrice());
            m.put("prices", prices);
            storeRows.add(m);
        }
        List<Map<String, Object>> contracts = new ArrayList<>();
        for (SupplierContract c : scope.contracts(null, List.of(ContractStatus.values()))) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", c.getId());
            m.put("team", c.getTeam().getName());
            m.put("supplierId", c.getSupplier().getId());
            m.put("supplierName", c.getSupplier().getName());
            m.put("storeId", c.getStore().getId());
            m.put("storeName", c.getStore().getName());
            m.put("quantityPerTick", c.getQuantityPerTick());
            m.put("offeredPrice", c.getOfferedPrice());
            m.put("durationTicks", c.getDurationTicks());
            m.put("submittedTick", c.getSubmittedTick());
            m.put("startTick", c.getStartTick());
            m.put("endTick", c.getEndTick());
            m.put("cancelledTick", c.getCancelledTick());
            m.put("status", c.getStatus().name());
            contracts.add(m);
        }
        List<Map<String, Object>> suppliers = scope.suppliers().stream().map(s -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", s.getId());
            m.put("name", s.getName());
            m.put("pricePerUnit", s.getPricePerUnit());
            m.put("capacityPerTick", s.getCapacityPerTick());
            m.put("usedCapacity", s.getUsedCapacity());
            return m;
        }).toList();
        // Zone membership is public map data (zone-stats carries it too), needed before the first tick.
        List<Map<String, Object>> zones = scope.zones().stream().map(z -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", z.getId());
            m.put("name", z.getName());
            m.put("population", z.getPopulation());
            m.put("stores", z.getStores().stream().map(Store::getName).toList());
            return m;
        }).toList();
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("gameId", scope.current().gameId());
        result.put("zones", zones);
        result.put("phase", gameState.getPhase());
        result.put("tick", gameState.getCurrentTick());
        result.put("completedTick", gameState.getCompletedTick());
        result.put("stores", storeRows);
        result.put("contracts", contracts);
        result.put("suppliers", suppliers);
        result.put("clock", clock.describe());
        result.put("bots", bots.list());
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(result);
    }
}
