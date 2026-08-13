package collector_test

import (
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/agent/collector"
)

func TestCollect(t *testing.T) {
	snap, err := collector.Collect(time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if len(snap.Metrics) == 0 {
		t.Fatal("expected metrics")
	}
	names := map[string]bool{}
	for _, m := range snap.Metrics {
		names[m.Name] = true
	}
	for _, want := range []string{"cpu.usage_percent", "mem.used_percent", "disk.used_percent"} {
		if !names[want] {
			t.Fatalf("missing %s in %#v", want, names)
		}
	}
}
