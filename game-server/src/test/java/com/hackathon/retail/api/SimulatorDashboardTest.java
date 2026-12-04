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
                "\"shelfCapacity\"", "\"inventory\"", "\"population\""})
            assertTrue(body.contains(key), key);
        assertTrue(response.headers().firstValue("Cache-Control").orElse("").contains("no-store"));
    }

    @Test
    void publicGameEndpointsStillNeedCredentials() throws Exception {
        assertEquals(401, get("/game/state", null).statusCode());
    }

    @Test
    void snapshotEndpointExistsOnlyInTheLocalProfile() {
        Profile profile = SimulatorController.class.getAnnotation(Profile.class);
        assertNotNull(profile);
        assertArrayEquals(new String[] {"local"}, profile.value());
    }
}
