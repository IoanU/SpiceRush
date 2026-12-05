"""World-model and SSE-parsing tests using payload shapes taken from the server DTOs
(TickEvent, MarketEvent, ContractsEvent, AuctionEvent, ZoneStatsEvent)."""

from spicebot.sse import parse_sse_lines
from spicebot.state import WorldState


def test_sse_frame_parsing_spring_format():
    # Spring's SseEmitter writes "event:name" / "data:json" without a space.
    assert parse_sse_lines(["event:tick", 'data:{"tick":1}']) == ("tick", '{"tick":1}')
    assert parse_sse_lines(["event: tick", "data: {}"]) == ("tick", "{}")
    assert parse_sse_lines([":comment"]) is None
    assert parse_sse_lines(["data:a", "data:b"]) == ("message", "a\nb")


def _state() -> WorldState:
    s = WorldState(team_name="Team Alpha")
    s.apply_game_state({
        "phase": "LOBBY", "tick": 0,
        "auctionSettings": {"maxStoresPerTeam": 2, "bidCooldownMs": 500},
        "lobbyTeams": [{"name": "Team Alpha"}, {"name": "Team Beta"}],
        "stores": [{"id": 1, "name": "A", "rating": 3.0, "owner": None},
                   {"id": 2, "name": "B", "rating": 3.0, "owner": None}],
        "zones": [{"id": 10, "name": "Z1", "population": 100}, {"id": 11, "name": "Z2", "population": 50}],
    })
    return s


def test_auction_events_teach_topology_and_close():
    s = _state()
    assert s.n_teams == 2
    s.apply_event("auction", {"roundId": 7, "storeName": "B", "shelfCapacity": 300, "currentHighBid": 5,
                              "currentLeader": "Team Beta", "endsAtEpochMs": 1, "restricted": False,
                              "status": "OPEN", "zoneNames": ["Z1", "Z2"], "winOutcome": None})
    assert s.auctions[7].high_bid == 5
    assert s.stores[2].zones == {"Z1", "Z2"} and s.stores[2].shelf_capacity == 300
    assert s.zones["Z1"].store_ids == {2}
    s.apply_event("auction", {"roundId": 7, "storeName": "B", "shelfCapacity": 300, "currentHighBid": 9,
                              "currentLeader": "Team Alpha", "endsAtEpochMs": 1, "restricted": False,
                              "status": "CLOSED", "zoneNames": ["Z1", "Z2"], "winOutcome": "HIGH_BIDDER"})
    assert 7 not in s.auctions and s.closed_auctions[7].win_outcome == "HIGH_BIDDER"


def test_playing_events():
    s = _state()
    s.apply_event("tick", {"tick": 3, "phase": "PLAYING", "leaderboard": [
        {"teamName": "Team Alpha", "score": 101, "balance": 90, "totalRevenue": 5},
        {"teamName": "Team Beta", "score": 99, "balance": 99, "totalRevenue": 0}]})
    assert (s.tick, s.phase, s.balance, s.n_teams, s.my_score()) == (3, "PLAYING", 90, 2, 101)
    s.apply_event("market", {"stores": [{"storeId": 1, "storeName": "A", "rating": 3.1, "shelfCapacity": 400,
                                         "usedShelfSpace": 12, "inventory": []}]})
    assert [st.id for st in s.my_stores()] == [1] and s.stores[1].inventory == 12
    s.apply_event("contracts", {"contracts": [
        {"contractId": 5, "supplierId": 2, "supplierName": "x", "storeId": 1, "quantityPerTick": 10,
         "offeredPrice": 18, "durationTicks": 5, "startTick": None, "endTick": 8, "status": "QUEUED"}]})
    assert s.contracts[5].start_tick is None and s.live_contracts_for(1)[0].qty == 10
    s.apply_event("contracts", {"contracts": [], "cancelled": [5]})
    assert not s.contracts and 5 in s.terminal_contract_ids
    s.apply_event("zone-stats", {"zones": [
        {"zoneId": 10, "zoneName": "Z1", "population": 100, "stores": [
            {"storeId": 1, "storeName": "A", "rating": 3.1, "ownerTeam": "Team Alpha"},
            {"storeId": 2, "storeName": "B", "rating": 2.9, "ownerTeam": "Team Beta"}]}]})
    assert s.topology_complete and s.zones["Z1"].store_ids == {1, 2} and s.stores[2].owner == "Team Beta"


def test_zone_stats_with_empty_store_entries_never_creates_a_phantom_store():
    # defensive: {} entries were seen in records of C++ bots hit by heap corruption (httplib thread_local)
    s = WorldState()
    s.apply_event("auction", {"roundId": 7, "status": "CLOSED", "storeName": "C", "zoneNames": ["Z1", "Z2"],
                              "currentHighBid": 0, "currentLeader": None, "endsAtEpochMs": 1, "shelfCapacity": 390})
    s.apply_event("zone-stats", {"zones": [
        {"zoneId": 10, "zoneName": "Z1", "population": 100,
         "stores": [{}, {"storeId": 1, "storeName": "A", "rating": 3.1, "ownerTeam": "Team Alpha"}]},
        {"zoneId": 11, "zoneName": "Z2", "population": 200,
         "stores": [{"storeId": 1, "storeName": "A", "rating": 3.1, "ownerTeam": "Team Alpha"}, {}]}]})
    s.apply_event("market", {"stores": [{}, {"storeId": 1, "storeName": "A", "rating": 3.0, "shelfCapacity": 400,
                                             "usedShelfSpace": 0, "inventory": []}]})
    assert 0 not in s.stores and all(sid > 0 for sid in s.stores)
    assert 1 in s.zones["Z1"].store_ids and 1 in s.zones["Z2"].store_ids


def test_zones_store_ids_give_full_topology_from_game_state():
    # organizers' API change 2026-12-04: zones[].storeIds in GET /game/state; a store may serve several zones
    s = WorldState(team_name="Team Alpha")
    s.apply_game_state({
        "phase": "AUCTION", "tick": 0,
        "stores": [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}, {"id": 3, "name": "C"}],
        "zones": [{"id": 10, "name": "Z1", "population": 100, "storeIds": [1, 2]},
                  {"id": 11, "name": "Z2", "population": 50, "storeIds": [2, 3, 99]}],
    })
    assert s.zones["Z1"].store_ids == {1, 2}
    assert s.zones["Z2"].store_ids == {2, 3}  # unknown id 99 ignored
    assert s.stores[2].zones == {"Z1", "Z2"}
    assert s.topology_complete
    # older server shape (no storeIds) keeps the event-based path
    old = _state()
    assert not old.topology_complete and old.zones["Z1"].store_ids == set()
