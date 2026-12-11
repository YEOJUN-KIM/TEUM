package dev.studypoc.m01;

import java.util.Collections;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.FutureTask;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

/**
 * The process-wide single Python worker with a bounded queue (pure Java, JVM-testable).
 * - init runs at most once per process, independent of any Activity; if the queue is saturated the attempt is simply
 *   retried on the next call (never an uncaught RejectedExecutionException).
 * - every Activity/page owns a {@link Scope}; abandoning it cancels its queued jobs AND removes them from the queue,
 *   so dead jobs do not occupy capacity for the next Activity.
 */
final class PyQueue {
    private static final int NONE = 0, QUEUED = 1, DONE = 2, FAILED = 3;

    private final ThreadPoolExecutor exec;
    private int initState = NONE;

    PyQueue(int capacity, ThreadFactory tf) {
        exec = new ThreadPoolExecutor(1, 1, 0L, TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(capacity), tf,
                new ThreadPoolExecutor.AbortPolicy());
    }

    /** Idempotent. Returns true when init is queued/done/failed (nothing more to do), false when it must be retried. */
    synchronized boolean ensureInit(Runnable init) {
        if (initState != NONE) return true;
        try {
            exec.execute(() -> {
                int result = FAILED;
                try { init.run(); result = DONE; } catch (Throwable t) { /* recorded as FAILED; never kill the worker */ }
                setInit(result);
            });
            initState = QUEUED;
            return true;
        } catch (RejectedExecutionException e) {
            return false;                                  // saturated: try again with the next request
        }
    }

    private synchronized void setInit(int s) { initState = s; }

    synchronized boolean initDone() { return initState == DONE; }

    int queued() { return exec.getQueue().size(); }

    void shutdownNowForTest() { exec.shutdownNow(); }

    Scope newScope() { return new Scope(); }

    final class Scope {
        private final Set<FutureTask<Void>> jobs = Collections.newSetFromMap(new ConcurrentHashMap<>());

        /** @throws RejectedExecutionException queue full: the job was definitely not queued. */
        void submit(Runnable r) {
            final FutureTask<?>[] self = new FutureTask<?>[1];
            FutureTask<Void> ft = new FutureTask<>(() -> {
                try { r.run(); } finally { jobs.remove(self[0]); }
            }, null);
            self[0] = ft;
            jobs.add(ft);
            try {
                exec.execute(ft);
            } catch (RejectedExecutionException e) {
                jobs.remove(ft);
                throw e;
            }
        }

        /** Cancel every not-yet-started job of this scope and drop it from the shared queue. A running job is not interrupted. */
        void cancelAll() {
            for (Object o : jobs.toArray()) {
                FutureTask<?> ft = (FutureTask<?>) o;
                ft.cancel(false);
                exec.remove(ft);
                jobs.remove(ft);
            }
        }

        int size() { return jobs.size(); }
    }
}
