package com.hackathon.retail.api;

import com.hackathon.retail.dto.MapSummaryResponse;
import com.hackathon.retail.dto.TeamNamedBulkCreateRequest;
import com.hackathon.retail.dto.TeamSummaryResponse;
import com.hackathon.retail.service.BotLauncher;
import com.hackathon.retail.service.GameService;
import com.hackathon.retail.service.MapUploadService;
import com.hackathon.retail.service.SimulationClock;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

/**
 * Local Simulation Dashboard controls: start the repository's bots, pace the playing phase
 * (pause / step / speed), seat up to 20 teams and import the competition-shape maps from workflow/maps.
 * Exists only in the {@code local} profile, sits under /admin/ and re-checks the admin secret.
 */
@RestController
@Profile("local")
@RequestMapping("/admin/simulator")
public class SimulatorControlController {
    static final List<String> SEAT_NAMES = List.of("Team Alpha", "Team Beta", "Team Gamma", "Team Delta", "Team Epsilon",
            "Team Zeta", "Team Eta", "Team Theta", "Team Iota", "Team Kappa", "Team Lambda", "Team Mu", "Team Nu",
            "Team Xi", "Team Omicron", "Team Pi", "Team Rho", "Team Sigma", "Team Tau", "Team Upsilon");

    private final GameService games;
    private final MapUploadService maps;
    private final BotLauncher bots;
    private final SimulationClock clock;
    private final String adminSecret;

    public SimulatorControlController(GameService games, MapUploadService maps, BotLauncher bots, SimulationClock clock,
                                      @Value("${admin.secret}") String adminSecret) {
        this.games = games;
        this.maps = maps;
        this.bots = bots;
        this.clock = clock;
        this.adminSecret = adminSecret;
    }

    private void guard(HttpServletRequest request) {
        if (adminSecret == null || adminSecret.isBlank() || !adminSecret.equals(request.getHeader("X-Admin-Secret")))
            throw new SecurityException("Invalid admin secret");
    }

    private static <T> ResponseEntity<T> ok(T body) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(body);
    }

    // --- clock ---

    @GetMapping("/clock")
    public ResponseEntity<Map<String, Object>> clock(HttpServletRequest request) {
        guard(request);
        return ok(clock.describe());
    }

    public record ClockRequest(Boolean paused, Double speed, Integer step, Boolean pauseAtPlay) {}

    @PostMapping("/clock")
    public ResponseEntity<Map<String, Object>> setClock(@RequestBody ClockRequest body, HttpServletRequest request) {
        guard(request);
        if (body.paused() != null) clock.setPaused(body.paused());
        if (body.speed() != null) clock.setSpeed(body.speed());
        if (body.pauseAtPlay() != null) clock.setPauseAtPlay(body.pauseAtPlay());
        if (body.step() != null) {
            try { clock.step(body.step()); }
            catch (IllegalStateException e) { throw new IllegalArgumentException(e.getMessage()); }
        }
        return ok(clock.describe());
    }

    // --- teams ---

    public record SeatsRequest(int count) {}
    public record Seat(long id, String name) {}

    /** The first {@code count} seats (Team Alpha … Team Upsilon), creating the missing local teams. */
    @PostMapping("/seats")
    public ResponseEntity<List<Seat>> seats(@RequestBody SeatsRequest body, HttpServletRequest request) {
        guard(request);
        if (body.count() < 1 || body.count() > SEAT_NAMES.size())
            throw new IllegalArgumentException("seats must be between 1 and " + SEAT_NAMES.size());
        List<String> wanted = SEAT_NAMES.subList(0, body.count());
        Set<String> existing = new HashSet<>();
        for (TeamSummaryResponse t : games.listTeams()) existing.add(t.name());
        List<String> missing = wanted.stream().filter(n -> !existing.contains(n)).toList();
        if (!missing.isEmpty()) games.createNamedTeams(new TeamNamedBulkCreateRequest(missing));
        Map<String, Long> ids = new HashMap<>();
        for (TeamSummaryResponse t : games.listTeams()) ids.put(t.name(), t.id());
        return ok(wanted.stream().map(n -> new Seat(ids.get(n), n)).toList());
    }

    // --- bots ---

    @GetMapping("/bots/catalog")
    public ResponseEntity<List<BotLauncher.BotType>> catalog(HttpServletRequest request) {
        guard(request);
        return ok(bots.catalog());
    }

    @GetMapping("/bots")
    public ResponseEntity<List<BotLauncher.Running>> running(HttpServletRequest request) {
        guard(request);
        return ok(bots.list());
    }

    public record LaunchSeat(long teamId, String bot) {}
    public record LaunchRequest(List<LaunchSeat> seats) {}

    /** Re-keys each team (the key goes only to the child process) and starts the chosen bot for it. */
    @PostMapping("/bots/launch")
    public ResponseEntity<List<BotLauncher.Running>> launch(@RequestBody LaunchRequest body, HttpServletRequest request)
            throws IOException {
        guard(request);
        if (body.seats() == null || body.seats().isEmpty() || body.seats().size() > SEAT_NAMES.size())
            throw new IllegalArgumentException("between 1 and " + SEAT_NAMES.size() + " seats");
        Set<String> known = new HashSet<>();
        for (BotLauncher.BotType t : bots.catalog()) if (t.available()) known.add(t.id());
        for (LaunchSeat s : body.seats())
            if (!known.contains(s.bot())) throw new IllegalArgumentException("bot not available: " + s.bot());
        String server = "http://127.0.0.1:" + request.getLocalPort();
        List<BotLauncher.Running> out = new ArrayList<>();
        for (LaunchSeat s : body.seats()) {
            var credentials = games.resetTeamApiKey(s.teamId());
            out.add(bots.launch(s.teamId(), credentials.name(), s.bot(), credentials.apiKey(), server));
        }
        return ok(out);
    }

    @PostMapping("/bots/stop")
    public ResponseEntity<List<BotLauncher.Running>> stop(HttpServletRequest request) {
        guard(request);
        bots.stopAll();
        return ok(bots.list());
    }

    @GetMapping("/bots/{teamId}/log")
    public ResponseEntity<Map<String, String>> log(@PathVariable long teamId, HttpServletRequest request) throws IOException {
        guard(request);
        return ok(Map.of("log", bots.logTail(teamId, 6000)));
    }

    // --- maps ---

    /** Uploads workflow/maps/*.zip (competition-shape maps) that are not on the server yet. */
    @PostMapping("/maps/import")
    public ResponseEntity<Map<String, Object>> importMaps(HttpServletRequest request) throws IOException {
        guard(request);
        Path dir = bots.repo().resolve("workflow/maps");
        Set<String> names = new HashSet<>();
        for (MapSummaryResponse m : maps.listMaps()) names.add(m.name());
        List<String> imported = new ArrayList<>(), skipped = new ArrayList<>();
        if (Files.isDirectory(dir)) {
            try (DirectoryStream<Path> zips = Files.newDirectoryStream(dir, "*.zip")) {
                for (Path zip : zips) {
                    String stem = zip.getFileName().toString().replaceFirst("\\.zip$", "");
                    if (names.contains(stem)) { skipped.add(stem); continue; }
                    try { imported.add(maps.uploadMap(new BytesFile(zip.getFileName().toString(), Files.readAllBytes(zip))).getName()); }
                    catch (RuntimeException e) { skipped.add(stem); }
                }
            }
        }
        return ok(Map.of("imported", imported, "skipped", skipped));
    }

    /** Minimal in-memory MultipartFile so a repository zip goes through the same validated upload path. */
    private record BytesFile(String filename, byte[] bytes) implements MultipartFile {
        @Override public String getName() { return "file"; }
        @Override public String getOriginalFilename() { return filename; }
        @Override public String getContentType() { return "application/zip"; }
        @Override public boolean isEmpty() { return bytes.length == 0; }
        @Override public long getSize() { return bytes.length; }
        @Override public byte[] getBytes() { return bytes.clone(); }
        @Override public InputStream getInputStream() { return new ByteArrayInputStream(bytes); }
        @Override public void transferTo(File dest) throws IOException { Files.write(dest.toPath(), bytes); }
    }
}
