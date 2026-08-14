package collector

import (
	"context"
	"io"
	"math"
	"net"
	"net/http"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

var latencyProbeEnabled = true

type latencyProbe struct {
	Name string
	Kind string // tcp | http
	Addr string
}

type probeResult struct {
	ok  bool
	ms  float64
	err string
}

func defaultLatencyProbes() []latencyProbe {
	return []latencyProbe{
		{Name: "Cloudflare DNS", Kind: "tcp", Addr: "1.1.1.1:443"},
		{Name: "Google DNS", Kind: "tcp", Addr: "8.8.8.8:53"},
		{Name: "Cloudflare", Kind: "http", Addr: "https://www.cloudflare.com/cdn-cgi/trace"},
	}
}

func collectLatency(now time.Time) (map[string]any, []models.MetricPoint) {
	if !latencyProbeEnabled {
		return nil, nil
	}
	probes := defaultLatencyProbes()
	results := make([]map[string]any, len(probes))
	var wg sync.WaitGroup
	for i, p := range probes {
		wg.Add(1)
		go func(i int, p latencyProbe) {
			defer wg.Done()
			entry := map[string]any{
				"name":   p.Name,
				"type":   p.Kind,
				"target": p.Addr,
			}
			var res probeResult
			if p.Kind == "http" {
				res = probeHTTP(p.Addr, 1500*time.Millisecond)
			} else {
				res = probeTCP(p.Addr, 1500*time.Millisecond)
			}
			entry["ok"] = res.ok
			if res.ok {
				entry["latency_ms"] = res.ms
			} else if res.err != "" {
				entry["error"] = res.err
			}
			results[i] = entry
		}(i, p)
	}
	wg.Wait()

	okCount := 0
	var lats []float64
	for _, r := range results {
		if ok, _ := r["ok"].(bool); ok {
			okCount++
		}
		if ms, ok := r["latency_ms"].(float64); ok {
			lats = append(lats, ms)
		}
	}
	data := map[string]any{
		"source":       "agent",
		"target_count": len(results),
		"ok_count":     okCount,
		"fail_count":   len(results) - okCount,
		"targets":      results,
	}
	var metrics []models.MetricPoint
	if len(lats) > 0 {
		sum := 0.0
		max := lats[0]
		for _, v := range lats {
			sum += v
			if v > max {
				max = v
			}
		}
		avg := math.Round((sum/float64(len(lats)))*10) / 10
		max = math.Round(max*10) / 10
		data["avg_latency_ms"] = avg
		data["max_latency_ms"] = max
		metrics = append(metrics,
			models.MetricPoint{Name: "net.latency.avg_ms", Value: avg, Unit: "ms", ObservedAt: now},
			models.MetricPoint{Name: "net.latency.max_ms", Value: max, Unit: "ms", ObservedAt: now},
		)
	}
	allOK := okCount == len(results) && len(results) > 0
	okVal := 0.0
	if allOK {
		okVal = 1
	}
	metrics = append(metrics, models.MetricPoint{
		Name: "net.latency.ok", Value: okVal, Unit: "bool", ObservedAt: now,
	})
	return data, metrics
}

func probeTCP(addr string, timeout time.Duration) probeResult {
	start := time.Now()
	conn, err := net.DialTimeout("tcp", addr, timeout)
	if err != nil {
		return probeResult{ok: false, err: err.Error()}
	}
	_ = conn.Close()
	ms := math.Round(time.Since(start).Seconds()*10000) / 10
	return probeResult{ok: true, ms: ms}
}

func probeHTTP(url string, timeout time.Duration) probeResult {
	start := time.Now()
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return probeResult{ok: false, err: err.Error()}
	}
	req.Header.Set("User-Agent", "InfoHub-agent/0.1")
	client := &http.Client{Timeout: timeout}
	resp, err := client.Do(req)
	if err != nil {
		return probeResult{ok: false, err: err.Error()}
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 256))
	resp.Body.Close()
	ms := math.Round(time.Since(start).Seconds()*10000) / 10
	return probeResult{ok: true, ms: ms}
}
