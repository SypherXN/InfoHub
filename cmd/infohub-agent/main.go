package main

import (
	"context"
	"flag"
	"log/slog"
	"os"
	"os/signal"
	"syscall"

	"github.com/SypherXN/InfoHub/internal/agent"
	"github.com/SypherXN/InfoHub/internal/agent/service"
	"github.com/SypherXN/InfoHub/internal/config"
)

func main() {
	cfgPath := flag.String("config", "", "path to agent config JSON")
	install := flag.Bool("install-service", false, "install OS service and exit")
	uninstall := flag.Bool("uninstall-service", false, "uninstall OS service and exit")
	flag.Parse()

	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))

	cfg, err := config.LoadAgent(*cfgPath)
	if err != nil {
		log.Error("load config", "err", err)
		os.Exit(1)
	}

	if *install {
		if err := service.Install(cfg, *cfgPath); err != nil {
			log.Error("install service", "err", err)
			os.Exit(1)
		}
		log.Info("service installed")
		return
	}
	if *uninstall {
		if err := service.Uninstall(); err != nil {
			log.Error("uninstall service", "err", err)
			os.Exit(1)
		}
		log.Info("service uninstalled")
		return
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	a := agent.New(cfg, log)
	log.Info("infohub agent starting", "api", cfg.APIURL, "interval", cfg.IntervalSeconds)
	if err := a.Run(ctx); err != nil {
		log.Error("agent stopped", "err", err)
		os.Exit(1)
	}
}
