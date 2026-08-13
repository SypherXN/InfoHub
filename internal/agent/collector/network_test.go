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

func TestCollectNetworkFields(t *testing.T) {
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
