package main

import (
	"context"
	"flag"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/SypherXN/InfoHub/internal/config"
	"github.com/SypherXN/InfoHub/internal/server"
	"github.com/SypherXN/InfoHub/internal/store"
)

const (
	// workerGrace is how long shutdown lets an in-flight backup/retention finish.
	workerGrace = 15 * time.Second
	// workerCancelWait is how long to wait for workers to exit after cancellation.
	workerCancelWait = 10 * time.Second
)

func main() {
	cfgPath := flag.String("config", "", "path to API config JSON")
	flag.Parse()

	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	slog.SetDefault(log)

	cfg, err := config.LoadAPI(*cfgPath)
	if err != nil {
		log.Error("load config", "err", err)
		os.Exit(1)
	}

	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		log.Error("load migration", "err", err)
		os.Exit(1)
	}

	st, err := store.Open(cfg.DataDir, cfg.StaleAfter, mig)
	if err != nil {
		log.Error("open store", "err", err)
		os.Exit(1)
	}
	defer st.Close()

	if err := st.EnsureAdminToken(cfg.AdminToken); err != nil {
		log.Error("ensure admin token", "err", err)
		os.Exit(1)
	}

	webDir := cfg.WebDir
	if webDir == "" {
		if _, err := os.Stat("web/dist"); err == nil {
			webDir = "web/dist"
		}
	}

	srv := server.New(st, log, webDir)
	httpServer := &http.Server{
		Addr:              cfg.ListenAddr,
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	bg := startWorkers(ctx, st, log, workerConfig{
		retainEvery: time.Duration(cfg.RetentionEverySec) * time.Second,
		retainAge:   time.Duration(cfg.RetentionDays) * 24 * time.Hour,
		backupEvery: 24 * time.Hour,
	})

	go func() {
		log.Info("infohub api listening", "addr", cfg.ListenAddr, "web", webDir)
		if err := httpServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Error("server stopped", "err", err)
			stop()
		}
	}()

	<-ctx.Done()
	stop()
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = httpServer.Shutdown(shutdownCtx)

	// Join background workers before the deferred st.Close(): wait for the grace
	// period, then cancel in-flight work and join again.
	if bg.shutdown(log, workerGrace, workerCancelWait) == shutdownStuck {
		// Closing the store under a running worker would race it; exit without
		// running deferred st.Close() and let the next start sweep stale temp files.
		log.Error("background workers did not stop after cancellation; exiting without closing store")
		os.Exit(1)
	}
	log.Info("shutdown complete")
}
