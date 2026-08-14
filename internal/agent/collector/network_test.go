package collector

import (
	"net"
	"testing"
	"time"
)

func TestIsTailscaleIP(t *testing.T) {
	cases := []struct {
		ip   string
		want bool
	}{
		{"100.64.0.1", true},
		{"100.127.1.2", true},
		{"100.63.255.255", false},
		{"192.168.1.10", false},
		{"10.0.0.5", false},
		{"192.0.2.25", false},
		{"fd7a:115c:a1e0::1", true},
		{"2001:db8::1", false},
	}
	for _, tc := range cases {
		got := isTailscaleIP(net.ParseIP(tc.ip))
		if got != tc.want {
			t.Fatalf("%s: got %v want %v", tc.ip, got, tc.want)
		}
	}
}

func TestIsHamachiIP(t *testing.T) {
	cases := []struct {
		ip   string
		want bool
	}{
		{"192.0.2.25", true},
		{"25.0.0.1", true},
		{"192.168.1.31", false},
		{"192.168.1.10", false},
		{"2620:9b::1903:edca", true},
		{"2001:db8::1", false},
	}
	for _, tc := range cases {
		got := isHamachiIP(net.ParseIP(tc.ip))
		if got != tc.want {
			t.Fatalf("%s: got %v want %v", tc.ip, got, tc.want)
		}
	}
}

func TestSkipHamachiIface(t *testing.T) {
	if !skipIface("ham0") || !skipIface("hamachi") || !skipIface("LogMeIn Hamachi") {
		t.Fatal("expected hamachi interfaces to be skipped")
	}
	if skipIface("eno1") || skipIface("eth0") {
		t.Fatal("did not expect LAN interfaces to be skipped")
	}
}

func TestParsePingLatencyMS(t *testing.T) {
	cases := []struct {
		in     string
		want   float64
		wantOK bool
	}{
		{"pong from mt-desktop (100.64.55.66) via 192.0.2.50:41641 in 38ms\n", 38, true},
		{"pong from homebot (100.64.1.2) via DERP(sfo) in 45.2ms\n", 45.2, true},
		{"no reply from 100.64.55.66\n", 0, false},
		{"", 0, false},
	}
	for _, tc := range cases {
		got, ok := parsePingLatencyMS(tc.in)
		if ok != tc.wantOK {
			t.Fatalf("%q: ok=%v want %v", tc.in, ok, tc.wantOK)
		}
		if ok && got != tc.want {
			t.Fatalf("%q: got %v want %v", tc.in, got, tc.want)
		}
	}
}

func TestRfc3339Time(t *testing.T) {
	if rfc3339Time(nil) != "" {
		t.Fatal("nil should be empty")
	}
	zero := time.Time{}
	if rfc3339Time(&zero) != "" {
		t.Fatal("zero time should be empty")
	}
	ts := time.Date(2027, 2, 9, 2, 58, 35, 0, time.UTC)
	if got := rfc3339Time(&ts); got != "2027-02-09T02:58:35Z" {
		t.Fatalf("got %s", got)
	}
}

func TestCollectNetworkFields(t *testing.T) {
	prevPing := tailscalePingEnabled
	prevLat := latencyProbeEnabled
	tailscalePingEnabled = false
	latencyProbeEnabled = false
	t.Cleanup(func() {
		tailscalePingEnabled = prevPing
		latencyProbeEnabled = prevLat
	})

	state := map[string]any{}
	_ = collectNetwork(time.Now().UTC(), state)
	netState, ok := state["network"].(map[string]any)
	if !ok {
		t.Fatal("expected network state")
	}
	if _, ok := netState["tailscale"]; !ok {
		t.Fatal("expected tailscale block")
	}
	if ts, ok := netState["tailscale"].(map[string]any); ok {
		if _, ok := ts["available"]; !ok {
			t.Fatal("expected available flag")
		}
	}
}
