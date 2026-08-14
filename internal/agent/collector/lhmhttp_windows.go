//go:build windows

package collector

import (
	"io"
	"net/http"
	"sync"
	"time"
)

const lhmDataURL = "http://127.0.0.1:18085/data.json"

var lhmHTTPCache struct {
	mu   sync.Mutex
	at   time.Time
	snap extraHardwareSnapshot
}

func readLHMHTTP() extraHardwareSnapshot {
	lhmHTTPCache.mu.Lock()
	defer lhmHTTPCache.mu.Unlock()
	if time.Since(lhmHTTPCache.at) < 1500*time.Millisecond {
		return lhmHTTPCache.snap
	}
	snap := fetchLHMHTTP()
	lhmHTTPCache.snap = snap
	lhmHTTPCache.at = time.Now()
	return snap
}

func fetchLHMHTTP() extraHardwareSnapshot {
	client := &http.Client{Timeout: 800 * time.Millisecond}
	req, err := http.NewRequest(http.MethodGet, lhmDataURL, nil)
	if err != nil {
		return extraHardwareSnapshot{}
	}
	req.Header.Set("Accept", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		return extraHardwareSnapshot{}
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return extraHardwareSnapshot{}
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return extraHardwareSnapshot{}
	}
	return parseLHMJSON(body)
}
