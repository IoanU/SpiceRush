package com.hackathon.retail.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;

/**
 * Local-only bot runner for the Simulation Dashboard: starts the repository's own bots (C++ live bot with
 * the champion / zoo / baseline policies, the reference Go playbot, the Python bot) as child processes.
 * Only a fixed catalog can be started — no command text ever comes from the browser. Team keys are freshly
 * generated for each launch, passed only on the child's command line (as arena.match does) and never logged
 * or returned. Output goes to runs/simulator/&lt;timestamp&gt;/&lt;team&gt;.log.
 */
@Component
@Profile("local")
public class BotLauncher {
    private static final Logger log = LoggerFactory.getLogger(BotLauncher.class);
    private static final boolean WINDOWS = System.getProperty("os.name", "").toLowerCase().contains("win");
    private static final ObjectMapper JSON = new ObjectMapper();

    public record BotType(String id, String label, String group, String description, boolean available, String missing,
                          String warning) {}

    private record Spec(String id, String label, String group, String description, Function<String, Command> command) {}
    private record Command(List<String> args, Path cwd, Path requires) {}

    public record Running(long teamId, String teamName, String bot, String label, long pid, boolean alive,
                          Integer exitCode, String startedAt, String logFile) {}

    private record Proc(long teamId, String teamName, Spec spec, Process process, Path log, String startedAt) {}

    private final Path repo;
    private final Map<Long, Proc> running = new ConcurrentHashMap<>();
    private Path runDir;

    public BotLauncher(@Value("${simulator.repo-root:}") String configuredRoot) {
        this.repo = configuredRoot == null || configuredRoot.isBlank() ? findRepo() : Path.of(configuredRoot).toAbsolutePath().normalize();
    }

    private static Path findRepo() {
        Path p = Path.of("").toAbsolutePath();
        for (Path cur = p; cur != null; cur = cur.getParent())
            if (Files.isDirectory(cur.resolve("engine")) && Files.isDirectory(cur.resolve("bots"))) return cur;
        return p;
    }

    public Path repo() { return repo; }

    private Path cppBot() { return repo.resolve("engine/build/" + (WINDOWS ? "spicebot_cpp.exe" : "spicebot_cpp")); }
    private Path goBot() { return repo.resolve("playbot/" + (WINDOWS ? "bot.exe" : "bot")); }
    private Path python() { return repo.resolve(WINDOWS ? "bots/.venv/Scripts/python.exe" : "bots/.venv/bin/python"); }

    private Command cpp(String policy, String params) {
        List<String> args = new ArrayList<>(List.of(cppBot().toString(), "--policy", policy));
        // Windows: the child's C runtime strips bare double quotes from argv, so JSON quotes must be escaped.
        if (params != null) { args.add("--params"); args.add(WINDOWS ? params.replace("\"", "\\\"") : params); }
        return new Command(args, repo.resolve("bots"), cppBot());
    }

    private List<Spec> specs() {
        List<Spec> out = new ArrayList<>();
        out.add(new Spec("champion", "Champion", "Ours", "Current champion (workflow/champion.json), C++ live bot",
                server -> champion()));
        // every workflow/candidates/<id>.json = one entry (id = file name, label/description from the file)
        Path candDir = repo.resolve("workflow/candidates");
        if (Files.isDirectory(candDir)) {
            try (var files = Files.list(candDir)) {
                for (Path f : files.filter(x -> x.toString().endsWith(".json")).sorted().toList()) {
                    String id = f.getFileName().toString().replaceFirst("\\.json$", "");
                    String label = id, desc = "Candidate " + id + " (champion params + workflow/candidates/" + id + ".json)";
                    try {
                        JsonNode c = JSON.readTree(f.toFile());
                        label = c.path("label").asText(label);
                        desc = c.path("description").asText(desc);
                    } catch (IOException ignored) {
                    }
                    String rel = "workflow/candidates/" + id + ".json";
                    out.add(new Spec(id, label, "Candidates", desc, server -> candidate(rel)));
                }
            } catch (IOException ignored) {
            }
        }
        out.add(new Spec("cpp_baseline", "C++ baseline", "Ours", "C++ live bot, baseline policy", s -> cpp("baseline", null)));
        out.add(new Spec("py_baseline", "Python baseline", "Ours", "Python spicebot, baseline strategy",
                s -> new Command(List.of(python().toString(), "-m", "spicebot", "--strategy", "baseline"), repo.resolve("bots"), python())));
        for (String z : List.of("aggressive", "passive", "undercut", "premium", "go", "random"))
            out.add(new Spec("zoo_" + z, "Zoo " + z, "Zoo", "Rival-zoo policy zoo_" + z + " (C++ live bot)", s -> cpp("zoo_" + z, null)));
        out.add(new Spec("go_reference", "Go reference", "Reference", "Organizers' reference Go playbot",
                s -> new Command(List.of(goBot().toString()), repo.resolve("bots"), goBot())));
        return out;
    }

    private Command champion() {
        Path file = repo.resolve("workflow/champion.json");
        try {
            JsonNode c = JSON.readTree(file.toFile());
            String strategy = c.path("strategy").asText("baseline");
            JsonNode params = c.path("params");
            return cpp(strategy, params.isObject() ? JSON.writeValueAsString(params) : null);
        } catch (IOException e) {
            return new Command(List.of(), repo, file);   // reported as unavailable
        }
    }

    /** A candidate = the champion's strategy and params with the candidate file's params on top ("base": "champion"). */
    Command candidate(String rel) {
        Path file = repo.resolve(rel);
        Path champ = repo.resolve("workflow/champion.json");
        try {
            JsonNode cand = JSON.readTree(file.toFile());
            JsonNode c = JSON.readTree(champ.toFile());
            String strategy = cand.path("strategy").asText(c.path("strategy").asText("baseline"));
            var params = JSON.createObjectNode();
            if (c.path("params").isObject() && !"none".equals(cand.path("base").asText("champion")))
                params.setAll((com.fasterxml.jackson.databind.node.ObjectNode) c.path("params"));
            if (cand.path("params").isObject())
                params.setAll((com.fasterxml.jackson.databind.node.ObjectNode) cand.path("params"));
            return cpp(strategy, JSON.writeValueAsString(params));
        } catch (IOException e) {
            return new Command(List.of(), repo, file);   // reported as unavailable
        }
    }

    /** Test hook: the argv a catalog entry would start (empty when unavailable). */
    List<String> commandFor(String id) {
        return specs().stream().filter(s -> s.id().equals(id)).findFirst().orElseThrow().command().apply("").args();
    }

    public List<BotType> catalog() {
        final String stale = cppBuildIsStale() ? "built before the latest C++ source changes: run cmake --build engine/build" : null;
        return specs().stream().map(s -> {
            Command c = s.command().apply("");
            boolean ok = c.requires() != null && Files.isRegularFile(c.requires()) && !c.args().isEmpty();
            return new BotType(s.id(), s.label(), s.group(), s.description(), ok,
                    ok ? null : "missing " + repo.relativize(c.requires()).toString().replace('\\', '/'),
                    ok && cppBot().equals(c.requires()) ? stale : null);
        }).toList();
    }

    /** True when a C++ source under engine/ is newer than the built live bot (a stale build already hid a fixed crash). */
    boolean cppBuildIsStale() {
        Path bin = cppBot();
        if (!Files.isRegularFile(bin)) return false;
        try {
            long built = Files.getLastModifiedTime(bin).toMillis();
            for (String dir : List.of("engine/bot", "engine/policies", "engine/src", "engine/include", "engine/third_party")) {
                Path root = repo.resolve(dir);
                if (!Files.isDirectory(root)) continue;
                try (var files = Files.walk(root)) {
                    if (files.filter(Files::isRegularFile)
                            .filter(f -> f.toString().matches(".*\\.(cpp|hpp|h|cc|in)$"))
                            .anyMatch(f -> { try { return Files.getLastModifiedTime(f).toMillis() > built; } catch (IOException e) { return false; } }))
                        return true;
                }
            }
        } catch (IOException e) {
            return false;
        }
        return false;
    }

    /** Start {@code bot} for a team. {@code apiKey} is the team's freshly reset key. */
    public synchronized Running launch(long teamId, String teamName, String bot, String apiKey, String serverUrl) throws IOException {
        Spec spec = specs().stream().filter(s -> s.id().equals(bot)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("unknown bot type: " + bot));
        Command c = spec.command().apply(serverUrl);
        if (c.args().isEmpty() || !Files.isRegularFile(c.requires()))
            throw new IllegalStateException(spec.label() + " is not built (" + c.requires() + ")");
        stop(teamId);
        if (runDir == null || running.isEmpty())
            runDir = repo.resolve("runs/simulator/" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss")));
        Files.createDirectories(runDir);
        Path logFile = runDir.resolve(teamName.replaceAll("[^A-Za-z0-9_-]", "_") + ".log");
        List<String> args = new ArrayList<>(c.args());
        args.addAll(List.of("--server", serverUrl, "--api-key", apiKey));
        ProcessBuilder pb = new ProcessBuilder(args).directory(c.cwd().toFile())
                .redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.appendTo(logFile.toFile()));
        pb.environment().put("PYTHONUNBUFFERED", "1");
        Process process = pb.start();
        String started = LocalDateTime.now().toString();
        running.put(teamId, new Proc(teamId, teamName, spec, process, logFile, started));
        log.info("simulator bot started: team={} bot={} pid={} log={}", teamName, bot, process.pid(), logFile);
        return describe(running.get(teamId));
    }

    public synchronized void stop(long teamId) {
        Proc p = running.remove(teamId);
        if (p != null) kill(p);
    }

    @PreDestroy
    public synchronized void stopAll() {
        for (Proc p : running.values()) kill(p);
        running.clear();
    }

    private static void kill(Proc p) {
        p.process().descendants().forEach(ProcessHandle::destroy);
        p.process().destroy();
        log.info("simulator bot stopped: team={} bot={}", p.teamName(), p.spec().id());
    }

    public List<Running> list() {
        return running.values().stream().sorted((a, b) -> Long.compare(a.teamId(), b.teamId())).map(this::describe).toList();
    }

    private Running describe(Proc p) {
        boolean alive = p.process().isAlive();
        return new Running(p.teamId(), p.teamName(), p.spec().id(), p.spec().label(), p.process().pid(), alive,
                alive ? null : p.process().exitValue(), p.startedAt(),
                repo.relativize(p.log()).toString().replace('\\', '/'));
    }

    /** Last {@code maxBytes} of a running bot's log, with anything that looks like the key removed. */
    public String logTail(long teamId, int maxBytes) throws IOException {
        Proc p = running.get(teamId);
        if (p == null || !Files.exists(p.log())) return "";
        try (RandomAccessFile f = new RandomAccessFile(p.log().toFile(), "r")) {
            long start = Math.max(0, f.length() - maxBytes);
            f.seek(start);
            byte[] buf = new byte[(int) (f.length() - start)];
            f.readFully(buf);
            return new String(buf, StandardCharsets.UTF_8).replaceAll("(?i)(api[-_ ]?key\\W{0,3})\\S+", "$1<redacted>");
        }
    }

    public Map<Long, String> botsByTeam() {
        Map<Long, String> out = new LinkedHashMap<>();
        running.forEach((id, p) -> out.put(id, p.spec().label()));
        return out;
    }
}
