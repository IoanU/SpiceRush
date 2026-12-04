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
}
