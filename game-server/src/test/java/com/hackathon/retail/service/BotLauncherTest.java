package com.hackathon.retail.service;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;

import static org.junit.jupiter.api.Assertions.*;

/** The dashboard warns when the C++ live bot is older than its sources (a stale build hid an already-fixed crash). */
class BotLauncherTest {
    private static final boolean WINDOWS = System.getProperty("os.name", "").toLowerCase().contains("win");

    @Test
    void flagsACppBuildOlderThanItsSources(@TempDir Path repo) throws Exception {
        Path bin = repo.resolve("engine/build/" + (WINDOWS ? "spicebot_cpp.exe" : "spicebot_cpp"));
        Path src = repo.resolve("engine/bot/state.cpp");
        Files.createDirectories(bin.getParent());
        Files.createDirectories(src.getParent());
        Files.writeString(bin, "bin");
        Files.writeString(src, "src");
        BotLauncher launcher = new BotLauncher(repo.toString());

        Files.setLastModifiedTime(src, FileTime.fromMillis(1_000_000));
        Files.setLastModifiedTime(bin, FileTime.fromMillis(2_000_000));
        assertFalse(launcher.cppBuildIsStale());
        assertNull(launcher.catalog().stream().filter(b -> b.id().equals("cpp_baseline")).findFirst().orElseThrow().warning());

        Files.setLastModifiedTime(src, FileTime.fromMillis(3_000_000));
        assertTrue(launcher.cppBuildIsStale());
        var baseline = launcher.catalog().stream().filter(b -> b.id().equals("cpp_baseline")).findFirst().orElseThrow();
        assertTrue(baseline.available());
        assertNotNull(baseline.warning());
        assertNull(launcher.catalog().stream().filter(b -> b.id().equals("go_reference")).findFirst().orElseThrow().warning(),
                "only C++ bots carry the warning");
    }

    @Test
    void biddingCandidateIsChampionParamsWithTheCandidateOnTop(@TempDir Path repo) throws Exception {
        Files.createDirectories(repo.resolve("workflow/candidates"));
        Files.writeString(repo.resolve("workflow/champion.json"),
                "{\"strategy\": \"auction_a1\", \"params\": {\"a1_haircut\": 0.2, \"reserve_cash\": 36474}}");
        Files.writeString(repo.resolve("workflow/candidates/bidding.json"),
                "{\"base\": \"champion\", \"params\": {\"value_bid\": true, \"reserve_cash\": 1}}");
        BotLauncher launcher = new BotLauncher(repo.toString());
        var args = launcher.commandFor("bidding");
        assertEquals("auction_a1", args.get(args.indexOf("--policy") + 1));
        String params = args.get(args.indexOf("--params") + 1).replace("\\\"", "\"");
        assertTrue(params.contains("\"a1_haircut\":0.2"), params);
        assertTrue(params.contains("\"value_bid\":true"), params);
        assertTrue(params.contains("\"reserve_cash\":1"), "candidate overrides the champion: " + params);
        assertTrue(launcher.catalog().stream().anyMatch(b -> b.id().equals("bidding")));
        Files.writeString(repo.resolve("workflow/candidates/bid_top2.json"),
                "{\"label\": \"Bid M3 top 2\", \"params\": {\"bid_model\": 3}}");
        var top2 = new BotLauncher(repo.toString()).catalog().stream().filter(b -> b.id().equals("bid_top2")).findFirst().orElseThrow();
        assertEquals("Bid M3 top 2", top2.label());
        assertTrue(new BotLauncher(repo.toString()).commandFor("bid_top2").stream().anyMatch(a -> a.contains("bid_model")));
    }
}
