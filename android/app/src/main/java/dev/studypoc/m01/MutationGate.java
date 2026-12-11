package dev.studypoc.m01;

/**
 * Process-wide native record of "a write may have happened whose result the page never reliably received".
 * It is deliberately static-lifetime (owned by the process, not an Activity or WebView), so Activity re-creation,
 * page reload and renderer loss cannot lose it. While it is set, no new POST is executed; it is cleared only by a
 * successful read-only request that was admitted AFTER the event (read-only reconciliation). There is never a retry.
 *
 * The Python executor is single-threaded, so a read that runs after a settled write observes the final state.
 */
final class MutationGate {
    private long epoch;          // monotonically increasing event counter
    private long dirtyEpoch;     // epoch of the latest unreconciled event
    private boolean dirty;

    /** Current epoch; a request records it at admission time. */
    synchronized long epoch() { return epoch; }

    /** A write has an indeterminate / undelivered outcome (error after start, page gone, renderer gone ...). */
    synchronized void markUnreconciled() {
        epoch++;
        dirtyEpoch = epoch;
        dirty = true;
    }

    synchronized boolean blocksWrites() { return dirty; }

    /** A read-only request admitted at {@code admittedEpoch} just succeeded. */
    synchronized void readSucceeded(long admittedEpoch) {
        if (dirty && admittedEpoch >= dirtyEpoch) dirty = false;
    }
}
