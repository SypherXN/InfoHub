package collector

import (
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestProbeTCPLocal(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	go func() {
		conn, err := ln.Accept()
		if err != nil {
			return
		}
		conn.Close()
	}()

	res := probeTCP(ln.Addr().String(), time.Second)
	if !res.ok {
		t.Fatalf("expected ok, got %s", res.err)
	}
	if res.ms < 0 {
		t.Fatalf("negative latency %v", res.ms)
	}
}

func TestProbeTCPUnreachable(t *testing.T) {
	res := probeTCP("127.0.0.1:1", 200*time.Millisecond)
	if res.ok {
		t.Fatal("expected failure against closed port")
	}
	if res.err == "" {
		t.Fatal("expected error")
	}
}

func TestProbeHTTPLocal(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, "ok")
	}))
	defer srv.Close()

	res := probeHTTP(srv.URL, time.Second)
	if !res.ok {
		t.Fatalf("expected ok, got %s", res.err)
	}
	if res.ms < 0 {
		t.Fatalf("negative latency %v", res.ms)
	}
}

func TestCollectLatencyDisabled(t *testing.T) {
	prev := latencyProbeEnabled
	latencyProbeEnabled = false
	t.Cleanup(func() { latencyProbeEnabled = prev })
	data, metrics := collectLatency(time.Now().UTC())
	if data != nil || metrics != nil {
		t.Fatalf("expected nil when disabled, got %#v %#v", data, metrics)
	}
}

func TestCollectLatencyShape(t *testing.T) {
	prev := latencyProbeEnabled
	latencyProbeEnabled = true
	t.Cleanup(func() { latencyProbeEnabled = prev })

	data, metrics := collectLatency(time.Now().UTC())
	if data == nil {
		t.Fatal("expected latency data")
	}
	targets, ok := data["targets"].([]map[string]any)
	if !ok || len(targets) != 3 {
		t.Fatalf("expected 3 targets, got %#v", data["targets"])
	}
	if _, ok := data["ok_count"].(int); !ok {
		t.Fatalf("expected ok_count, got %#v", data["ok_count"])
	}
	foundOK := false
	for _, m := range metrics {
		if m.Name == "net.latency.ok" {
			foundOK = true
		}
	}
	if !foundOK {
		t.Fatalf("missing net.latency.ok in %#v", metrics)
	}
}
