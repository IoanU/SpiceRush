package com.hackathon.retail.api;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;
import org.springframework.test.context.ActiveProfiles;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Simulation Dashboard: static UI is public, its data endpoint needs the admin secret and exists only locally. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {"management.server.port=", "server.address=127.0.0.1"})
@ActiveProfiles("local")
class SimulatorDashboardTest {
    private static final String SECRET = "changeme-local";
    private final HttpClient http = HttpClient.newHttpClient();
    @Autowired private Environment env;

    private HttpResponse<String> get(String path, String secret) throws Exception {
        var builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + env.getProperty("local.server.port") + path));
        if (secret != null) builder.header("X-Admin-Secret", secret);
        return http.send(builder.GET().build(), HttpResponse.BodyHandlers.ofString());
    }

    @Test
    void dashboardPageAndModulesArePublicStaticFiles() throws Exception {
        for (String path : new String[] {"/simulator/index.html", "/simulator/simulator.css", "/simulator/js/app.mjs",
                "/simulator/js/controller.mjs", "/player/js/sse.mjs", "/map-renderer/renderer.mjs"})
            assertEquals(200, get(path, null).statusCode(), path);
    }

    @Test
    void snapshotRequiresTheAdminSecret() throws Exception {
        assertEquals(401, get("/admin/simulator/snapshot", null).statusCode());
        assertEquals(401, get("/admin/simulator/snapshot", "wrong-secret").statusCode());
    }

    @Test
    void snapshotReturnsAllTeamsMarketDataForTheAdmin() throws Exception {
        var response = get("/admin/simulator/snapshot", SECRET);
        assertEquals(200, response.statusCode());
        String body = response.body();
        for (String key : new String[] {"\"phase\"", "\"stores\"", "\"zones\"", "\"contracts\"", "\"suppliers\"",
                "\"shelfCapacity\"", "\"inventory\"", "\"population\"", "\"auctionRounds\"", "\"clock\""})
            assertTrue(body.contains(key), key);
        assertTrue(response.headers().firstValue("Cache-Control").orElse("").contains("no-store"));
    }

    @Test
    void publicGameEndpointsStillNeedCredentials() throws Exception {
        assertEquals(401, get("/game/state", null).statusCode());
    }

    @Test
    void snapshotEndpointExistsOnlyInTheLocalProfile() {
        for (Class<?> local : new Class<?>[] {SimulatorController.class, SimulatorControlController.class,
                com.hackathon.retail.service.BotLauncher.class}) {
            Profile profile = local.getAnnotation(Profile.class);
            assertNotNull(profile, local.getSimpleName());
            assertArrayEquals(new String[] {"local"}, profile.value(), local.getSimpleName());
        }
    }

    private HttpResponse<String> post(String path, String json) throws Exception {
        var request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + env.getProperty("local.server.port") + path))
                .header("X-Admin-Secret", SECRET).header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json)).build();
        return http.send(request, HttpResponse.BodyHandlers.ofString());
    }

    @Test
    void controlEndpointsNeedTheAdminSecret() throws Exception {
        for (String path : new String[] {"/admin/simulator/clock", "/admin/simulator/bots", "/admin/simulator/bots/catalog"})
            assertEquals(401, get(path, null).statusCode(), path);
    }

    @Test
    void clockPausesStepsAndRejectsStepsWhileRunning() throws Exception {
        try {
            assertEquals(400, post("/admin/simulator/clock", "{\"step\":1}").statusCode());
            var paused = post("/admin/simulator/clock", "{\"paused\":true,\"speed\":0.5}");
            assertEquals(200, paused.statusCode());
            assertTrue(paused.body().contains("\"paused\":true") && paused.body().contains("\"speed\":0.5"), paused.body());
            assertTrue(post("/admin/simulator/clock", "{\"step\":3}").body().contains("\"pendingSteps\":3"));
        } finally {
            post("/admin/simulator/clock", "{\"paused\":false,\"speed\":1}");
        }
    }

    @Test
    void catalogListsOnlyTheFixedBotTypesWithoutCommands() throws Exception {
        String body = get("/admin/simulator/bots/catalog", SECRET).body();
        for (String id : new String[] {"champion", "cpp_baseline", "py_baseline", "zoo_aggressive", "zoo_random", "go_reference"})
            assertTrue(body.contains("\"id\":\"" + id + "\""), id);
        assertTrue(!body.contains("--api-key") && !body.contains("--policy") && !body.contains("--server"), "no command lines are exposed");
    }

    @Test
    void launchRejectsUnknownBotTypes() throws Exception {
        assertEquals(400, post("/admin/simulator/bots/launch", "{\"seats\":[{\"teamId\":1,\"bot\":\"rm -rf\"}]}").statusCode());
    }

    @Test
    void seatsCreatesTheMissingCompetitionTeams() throws Exception {
        var response = post("/admin/simulator/seats", "{\"count\":10}");
        assertEquals(200, response.statusCode());
        assertTrue(response.body().contains("Team Kappa"), response.body());
        assertEquals(400, post("/admin/simulator/seats", "{\"count\":21}").statusCode());
    }
}
