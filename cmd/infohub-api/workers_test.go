package main

import (
	"context"
	"io"
	"log/slog"
	"sync/atomic"
	"testing"
	"time"
)

type fakeMaintStore struct {
	backupStarted chan struct{}
	// backup behavior: if release != nil the call ignores ctx until release is closed.
	release       chan struct{}
	ctxCancelSeen atomic.Bool
	backupDone    atomic.Bool
}

func newFakeMaintStore() *fakeMaintStore {
	return &fakeMaintStore{backupStarted: make(chan struct{}, 1)}
}

func (f *fakeMaintStore) RetainContext(ctx context.Context, _ time.Duration) (int64, error) {
	return 0, nil
}

func (f *fakeMaintStore) BackupNowContext(ctx context.Context, _ time.Time) error {
	defer f.backupDone.Store(true)
	f.backupStarted <- struct{}{}
	if f.release != nil {
		<-f.release
		return nil
	}
	select {
	case <-ctx.Done():
		f.ctxCancelSeen.Store(true)
		// Simulate cleanup (temp-file removal) that must finish before the store closes.
		time.Sleep(50 * time.Millisecond)
		return ctx.Err()
	case <-time.After(5 * time.Second):
		return nil
	}
}

func testWorkerConfig() workerConfig {
	return workerConfig{retainEvery: time.Hour, retainAge: time.Hour, backupEvery: 24 * time.Hour}
}

func quietLog() *slog.Logger {
	return slog.New(slog.NewTextHandler(io.Discard, nil))
}

func TestShutdownCancelsAndJoinsOverGraceBackup(t *testing.T) {
	st := newFakeMaintStore()
	sched, stop := context.WithCancel(context.Background())
	w := startWorkers(sched, st, quietLog(), testWorkerConfig())

	select {
	case <-st.backupStarted:
	case <-time.After(2 * time.Second):
		t.Fatal("backup did not start")
	}
	stop() // SIGTERM: stop scheduling; backup is still in flight.

	res := w.shutdown(quietLog(), 50*time.Millisecond, 2*time.Second)
	if res != shutdownForced {
		t.Fatalf("expected shutdownForced, got %v", res)
	}
	// At this point main would run st.Close(): the backup must already be fully finished.
	if !st.ctxCancelSeen.Load() {
		t.Fatal("in-flight backup was not cancelled when grace expired")
	}
	if !st.backupDone.Load() {
		t.Fatal("shutdown returned before the cancelled backup finished (store close would race it)")
	}
}

func TestShutdownCleanWhenBackupFinishesWithinGrace(t *testing.T) {
	st := newFakeMaintStore()
	st.release = make(chan struct{})
	sched, stop := context.WithCancel(context.Background())
	w := startWorkers(sched, st, quietLog(), testWorkerConfig())

	<-st.backupStarted
	stop()
	go func() {
		time.Sleep(30 * time.Millisecond)
		close(st.release)
	}()

	if res := w.shutdown(quietLog(), 2*time.Second, time.Second); res != shutdownClean {
		t.Fatalf("expected shutdownClean, got %v", res)
	}
	if !st.backupDone.Load() {
		t.Fatal("backup did not complete before clean shutdown returned")
	}
	if st.ctxCancelSeen.Load() {
		t.Fatal("backup was cancelled even though it finished within grace")
	}
}

func TestShutdownReportsStuckWorkerSoStoreIsNotClosed(t *testing.T) {
	st := newFakeMaintStore()
	st.release = make(chan struct{}) // ignores ctx cancellation
	sched, stop := context.WithCancel(context.Background())
	w := startWorkers(sched, st, quietLog(), testWorkerConfig())

	<-st.backupStarted
	stop()
	res := w.shutdown(quietLog(), 30*time.Millisecond, 50*time.Millisecond)
	close(st.release) // let the worker goroutine exit
	if res != shutdownStuck {
		t.Fatalf("expected shutdownStuck, got %v", res)
	}
}
