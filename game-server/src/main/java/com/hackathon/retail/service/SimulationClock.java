package com.hackathon.retail.service;

import org.springframework.stereotype.Component;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Game pacing for the local Simulation Dashboard. Inert by default (running, 1x): the engine then ticks exactly every
 * {@code tickIntervalMs}, as in production. Only the local Simulation Dashboard changes it
 * (pause, single steps, speed), through the local-profile {@code SimulatorController}.
 * Pause also freezes the auction (open rounds keep their remaining time). Speed scales the PLAYING ticks fully but
 * auction rounds only up to {@link #MAX_AUCTION_SPEED}: at 10x-100x a 10 s round became 1 s, too short for the
 * bots' last-second bid (500 ms cooldown, 250 ms broadcast, latency margin), so nobody bought a store.
 */
@Component
public class SimulationClock {
    public static final double MIN_SPEED = 0.1, MAX_SPEED = 50;
    /** Auction rounds never run faster than this (a 10 s round lasts >= 5 s): every bot can still bid in time. */
    public static final double MAX_AUCTION_SPEED = 2.0;
    static final long MIN_INTERVAL_MS = 25, PAUSED_POLL_MS = 100;   // 40x on 2 s ticks = 50 ms

    private volatile boolean paused;
    private volatile double speed = 1.0;
    private volatile boolean pauseAtPlay;   // pause right before the first playing tick (the auction still runs)
    private final AtomicInteger pendingSteps = new AtomicInteger();

    /** Called by the tick task: true if this scheduled tick may advance the game. */
    public boolean admitTick() {
        if (pauseAtPlay) { pauseAtPlay = false; paused = true; return false; }   // "step by step": stop before tick 1
        if (!paused) return true;
        return pendingSteps.getAndUpdate(n -> n > 0 ? n - 1 : 0) > 0;
    }

    /** Delay before the next tick task run, for a game configured with {@code baseMs}. */
    public long intervalMs(long baseMs) {
        if (paused) return PAUSED_POLL_MS;
        return Math.max(MIN_INTERVAL_MS, Math.round(baseMs / speed));
    }

    public void setPaused(boolean value) { paused = value; if (!value) pendingSteps.set(0); }

    /** Auction round length at the current speed (slower speed = longer rounds; applies to rounds opened from now on). */
    public long roundMs(int configuredSeconds) {
        return Math.max(1000, Math.round(configuredSeconds * 1000 / Math.min(speed, MAX_AUCTION_SPEED)));
    }
    public void setSpeed(double value) {
        if (!Double.isFinite(value)) throw new IllegalArgumentException("speed must be a number");
        speed = Math.max(MIN_SPEED, Math.min(MAX_SPEED, value));
    }
    /** Queue single ticks; only meaningful while paused. */
    public void step(int ticks) {
        if (!paused) throw new IllegalStateException("pause the simulation before stepping");
        pendingSteps.addAndGet(Math.max(1, Math.min(100, ticks)));
    }
    public void reset() { paused = false; speed = 1.0; pendingSteps.set(0); pauseAtPlay = false; }
    public void setPauseAtPlay(boolean value) { pauseAtPlay = value; }

    public boolean isPaused() { return paused; }
    public double getSpeed() { return speed; }

    public Map<String, Object> describe() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("paused", paused);
        out.put("speed", speed);
        out.put("pendingSteps", pendingSteps.get());
        out.put("pauseAtPlay", pauseAtPlay);
        return out;
    }
}
