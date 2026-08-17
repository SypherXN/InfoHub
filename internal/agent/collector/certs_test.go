package collector

import "testing"

func TestParseProcAddrIPv4(t *testing.T) {
	host, port, ok := parseProcAddr("0100007F:01BB")
	if !ok {
		t.Fatal("parse")
	}
	if host != "127.0.0.1" || port != 443 {
		t.Fatalf("got %s:%d", host, port)
	}
}

func TestParseProcAddrZero(t *testing.T) {
	host, port, ok := parseProcAddr("00000000:2710")
	if !ok {
		t.Fatal("parse")
	}
	if host != "0.0.0.0" || port != 10000 {
		t.Fatalf("got %s:%d", host, port)
	}
}

func TestProbeableListenIP(t *testing.T) {
	if !probeableListenIP("127.0.0.1") || !probeableListenIP("0.0.0.0") || !probeableListenIP("10.0.0.5") {
		t.Fatal("expected local addresses")
	}
	if !probeableListenIP("100.64.1.10") {
		t.Fatal("expected tailscale CGNAT")
	}
	if probeableListenIP("8.8.8.8") {
		t.Fatal("public IP should be skipped")
	}
}

func TestPreferListenIPTailscaleOverLoopback(t *testing.T) {
	if !preferListenIP("100.64.1.10", "127.0.0.1") {
		t.Fatal("expected Tailscale bind over loopback")
	}
	if preferListenIP("127.0.0.1", "100.64.1.10") {
		t.Fatal("should keep Tailscale bind")
	}
	if !preferListenIP("100.64.1.10", "0.0.0.0") {
		t.Fatal("expected Tailscale bind over unspecified")
	}
}

func TestTLSSNIsPrefersTailscaleDNS(t *testing.T) {
	names := tlsSNIs(map[string]any{
		"network": map[string]any{
			"tailscale": map[string]any{
				"dns_name": "host.example.ts.net",
				"hostname": "host",
			},
		},
	})
	if len(names) == 0 || names[0] != "host.example.ts.net" {
		t.Fatalf("expected Tailscale DNS first, got %v", names)
	}
}
