package com.hackathon.retail.service;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/** Playing-phase pacing used by the local Simulation Dashboard; inert defaults must equal production behaviour. */
class SimulationClockTest {
    @Test
    void defaultsLeaveTheGameUntouched() {
        SimulationClock clock = new SimulationClock();
        assertTrue(clock.admitTick());
        assertEquals(1000, clock.intervalMs(1000));
        assertEquals(500, clock.intervalMs(500));
    }

    @Test
    void pausedClockAdmitsExactlyTheQueuedSteps() {
        SimulationClock clock = new SimulationClock();
        clock.setPaused(true);
        assertFalse(clock.admitTick());
        clock.step(2);
        assertTrue(clock.admitTick());
        assertTrue(clock.admitTick());
        assertFalse(clock.admitTick());
        assertEquals(SimulationClock.PAUSED_POLL_MS, clock.intervalMs(1000));
    }

    @Test
    void stepRequiresPauseAndResumeDropsLeftoverSteps() {
        SimulationClock clock = new SimulationClock();
        assertThrows(IllegalStateException.class, () -> clock.step(1));
        clock.setPaused(true);
        clock.step(5);
        clock.setPaused(false);
        clock.setPaused(true);
        assertFalse(clock.admitTick());
    }

    @Test
    void pauseAtPlayStopsBeforeTheFirstTickOnly() {
        SimulationClock clock = new SimulationClock();
        clock.setPauseAtPlay(true);
        assertFalse(clock.isPaused(), "the auction keeps running until play starts");
        assertFalse(clock.admitTick());
        assertTrue(clock.isPaused());
        clock.step(1);
        assertTrue(clock.admitTick());
        assertFalse(clock.admitTick());
    }

    @Test
    void auctionRoundsScaleWithSpeed() {
        SimulationClock clock = new SimulationClock();
        assertEquals(10_000, clock.roundMs(10));
        clock.setSpeed(0.5);
        assertEquals(20_000, clock.roundMs(10));
        clock.setSpeed(4);
        assertEquals(1_000, clock.roundMs(2), "never below one second");
        // fast simulations: ticks speed up fully, auction rounds at most 2x (bots must still bid in time)
        assertEquals(5_000, clock.roundMs(10));
        clock.setSpeed(50);
        assertEquals(5_000, clock.roundMs(10), "auction speed capped at MAX_AUCTION_SPEED");
        assertEquals(40, clock.intervalMs(2000), "ticks still run 50x");
    }

    @Test
    void speedScalesTheIntervalWithinBounds() {
        SimulationClock clock = new SimulationClock();
        clock.setSpeed(0.5);
        assertEquals(2000, clock.intervalMs(1000));
        clock.setSpeed(4);
        assertEquals(250, clock.intervalMs(1000));
        clock.setSpeed(1000);
        assertEquals(SimulationClock.MAX_SPEED, clock.getSpeed());
        assertEquals(SimulationClock.MIN_INTERVAL_MS, clock.intervalMs(500));
        assertThrows(IllegalArgumentException.class, () -> clock.setSpeed(Double.NaN));
        clock.reset();
        assertEquals(1.0, clock.getSpeed());
    }
}
