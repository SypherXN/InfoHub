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

func main() {
	cfgPath := flag.String("config", "", "path to API config JSON")
	flag.Parse()

	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))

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

	go func() {
		ticker := time.NewTicker(time.Duration(cfg.RetentionEverySec) * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				n, err := st.Retain(time.Duration(cfg.RetentionDays) * 24 * time.Hour)
				if err != nil {
					log.Error("retention", "err", err)
					continue
				}
				if n > 0 {
					log.Info("retention pruned samples", "count", n)
				}
			}
		}
	}()

	if err := st.BackupNow(time.Now().UTC()); err != nil {
		log.Error("db backup", "err", err)
	} else {
		log.Info("db backup complete")
	}

	go func() {
		ticker := time.NewTicker(24 * time.Hour)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				if err := st.BackupNow(time.Now().UTC()); err != nil {
					log.Error("db backup", "err", err)
					continue
				}
				log.Info("db backup complete")
			}
		}
	}()

	go func() {
		log.Info("infohub api listening", "addr", cfg.ListenAddr, "web", webDir)
		if err := httpServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Error("server stopped", "err", err)
			stop()
		}
	}()

	<-ctx.Done()
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = httpServer.Shutdown(shutdownCtx)
	log.Info("shutdown complete")
}
