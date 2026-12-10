package main

import (
	"context"
	"log/slog"
	"sync"
	"time"
)

// maintenanceStore is the subset of *store.Store the background workers use.
type maintenanceStore interface {
	RetainContext(ctx context.Context, olderThan time.Duration) (int64, error)
	BackupNowContext(ctx context.Context, now time.Time) error
}

type workerConfig struct {
	retainEvery time.Duration
	retainAge   time.Duration
	backupEvery time.Duration
}

type shutdownResult int

const (
	// shutdownClean: workers finished on their own within the grace period.
	shutdownClean shutdownResult = iota
	// shutdownForced: grace expired, in-flight work was cancelled, workers then exited.
	shutdownForced
	// shutdownStuck: workers still running after cancellation; the store must not be closed.
	shutdownStuck
)

// workers runs the retention and backup loops. Scheduling stops when the
// context passed to startWorkers is cancelled; in-flight work runs on a separate
// context that is only cancelled by shutdown() once the grace period expires.
type workers struct {
	wg         sync.WaitGroup
	workCancel context.CancelFunc
}

func startWorkers(sched context.Context, st maintenanceStore, log *slog.Logger, cfg workerConfig) *workers {
	workCtx, workCancel := context.WithCancel(context.Background())
	w := &workers{workCancel: workCancel}
	w.wg.Add(2)

	go func() {
		defer w.wg.Done()
		ticker := time.NewTicker(cfg.retainEvery)
		defer ticker.Stop()
		for {
			select {
			case <-sched.Done():
				return
			case <-ticker.C:
				if sched.Err() != nil {
					return
				}
				n, err := st.RetainContext(workCtx, cfg.retainAge)
				if err != nil {
					if workCtx.Err() != nil {
						log.Warn("retention interrupted by shutdown", "err", err)
						return
					}
					log.Error("retention", "err", err)
					continue
				}
				if n > 0 {
					log.Info("retention pruned samples", "count", n)
				}
			}
		}
	}()

	runBackup := func() {
		if err := st.BackupNowContext(workCtx, time.Now().UTC()); err != nil {
			if workCtx.Err() != nil {
				log.Warn("db backup interrupted by shutdown", "err", err)
				return
			}
			log.Error("db backup", "err", err)
			return
		}
		log.Info("db backup complete")
	}

	go func() {
		defer w.wg.Done()
		if sched.Err() == nil {
			runBackup()
		}
		ticker := time.NewTicker(cfg.backupEvery)
		defer ticker.Stop()
		for {
			select {
			case <-sched.Done():
				return
			case <-ticker.C:
				if sched.Err() != nil {
					return
				}
				runBackup()
			}
		}
	}()

	return w
}

// shutdown waits up to grace for workers to finish. If they do not, in-flight
// work is cancelled and workers are joined for up to cancelWait more. The caller
// must not close the store when shutdownStuck is returned.
func (w *workers) shutdown(log *slog.Logger, grace, cancelWait time.Duration) shutdownResult {
	defer w.workCancel()

	done := make(chan struct{})
	go func() {
		w.wg.Wait()
		close(done)
	}()

	graceTimer := time.NewTimer(grace)
	defer graceTimer.Stop()
	select {
	case <-done:
		return shutdownClean
	case <-graceTimer.C:
	}

	log.Warn("background workers did not finish within grace period; cancelling in-flight work")
	w.workCancel()

	waitTimer := time.NewTimer(cancelWait)
	defer waitTimer.Stop()
	select {
	case <-done:
		return shutdownForced
	case <-waitTimer.C:
		return shutdownStuck
	}
}
