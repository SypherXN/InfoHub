package collector

import (
	"context"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"os/exec"
	"regexp"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	gnet "github.com/shirou/gopsutil/v4/net"
)

func collectNetwork(now time.Time, state map[string]any) []models.MetricPoint {
	var metrics []models.MetricPoint

	localIPv4, localIPv6, localAll := collectLocalIPs()
	network := map[string]any{
		"local_ipv4": localIPv4,
		"local_ipv6": localIPv6,
		"local_ips":  localAll,
	}
	if localIPv4 != "" {
		state["local_ip"] = localIPv4
	} else if localIPv6 != "" {
		state["local_ip"] = localIPv6
	}

	ts := collectTailscale()
	network["tailscale"] = ts
	if ipv4, _ := ts["ipv4"].(string); ipv4 != "" {
		state["tailscale_ip"] = ipv4
	} else if ipv6, _ := ts["ipv6"].(string); ipv6 != "" {
		state["tailscale_ip"] = ipv6
	}
	if online, ok := ts["online"].(bool); ok {
		v := 0.0
		if online {
			v = 1.0
		}
		metrics = append(metrics, models.MetricPoint{
			Name: "tailscale.online", Value: v, Unit: "bool", ObservedAt: now,
		})
	}
	if n, ok := ts["peer_online_count"].(int); ok {
		metrics = append(metrics, models.MetricPoint{
			Name: "tailscale.peer_online_count", Value: float64(n), Unit: "count", ObservedAt: now,
		})
	} else if n, ok := ts["peer_online_count"].(float64); ok {
		metrics = append(metrics, models.MetricPoint{
			Name: "tailscale.peer_online_count", Value: n, Unit: "count", ObservedAt: now,
		})
	}

	if pub := collectPublicIP(); pub != "" {
		network["public_ip"] = pub
		state["public_ip"] = pub
	}

	if lat, latMetrics := collectLatency(now); lat != nil {
		network["latency"] = lat
		metrics = append(metrics, latMetrics...)
	}

	state["network"] = network
	return metrics
}

func collectLocalIPs() (ipv4, ipv6 string, all []string) {
	// Prefer the address used for outbound internet routing when available.
	if primary := primaryOutboundIP(); primary != "" {
		if ip := net.ParseIP(primary); ip != nil {
			if ip.To4() != nil {
				ipv4 = primary
			} else {
				ipv6 = primary
			}
		}
	}

	ifaces, err := gnet.Interfaces()
	if err != nil {
		if ipv4 != "" {
			all = append(all, ipv4)
		}
		if ipv6 != "" {
			all = append(all, ipv6)
		}
		return ipv4, ipv6, all
	}

	seen := map[string]bool{}
	for _, iface := range ifaces {
		name := strings.ToLower(iface.Name)
		if skipIface(name) {
			continue
		}
		for _, addr := range iface.Addrs {
			ipStr := strings.Split(addr.Addr, "/")[0]
			ip := net.ParseIP(ipStr)
			if ip == nil || !ip.IsGlobalUnicast() {
				continue
			}
			if isTailscaleIP(ip) || isHamachiIP(ip) {
				continue
			}
			if seen[ipStr] {
				continue
			}
			seen[ipStr] = true
			all = append(all, ipStr)
			if ip.To4() != nil {
				if ipv4 == "" {
					ipv4 = ipStr
				}
			} else if ipv6 == "" {
				ipv6 = ipStr
			}
		}
	}
	return ipv4, ipv6, all
}

func skipIface(name string) bool {
	name = strings.ToLower(name)
	switch {
	case name == "lo", name == "lo0":
		return true
	case strings.HasPrefix(name, "docker"),
		strings.HasPrefix(name, "br-"),
		strings.HasPrefix(name, "veth"),
		strings.HasPrefix(name, "virbr"),
		strings.HasPrefix(name, "vmnet"),
		strings.HasPrefix(name, "vethernet"),
		strings.HasPrefix(name, "tailscale"),
		name == "ts0",
		strings.HasPrefix(name, "ts-"),
		strings.HasPrefix(name, "wg"),
		strings.HasPrefix(name, "tun"),
		strings.HasPrefix(name, "tap"),
		name == "ham0",
		strings.Contains(name, "hamachi"):
		return true
	default:
		return false
	}
}

func isHamachiIP(ip net.IP) bool {
	if ip == nil {
		return false
	}
	// LogMeIn Hamachi hijacks 25.0.0.0/8.
	if v4 := ip.To4(); v4 != nil {
		return v4[0] == 25
	}
	// Hamachi IPv6 2620:9b::/32
	return len(ip) == net.IPv6len && ip[0] == 0x26 && ip[1] == 0x20 && ip[2] == 0x00 && ip[3] == 0x9b
}

func isTailscaleIP(ip net.IP) bool {
	if ip == nil {
		return false
	}
	// Tailscale IPv4 CGNAT range 100.64.0.0/10
	if v4 := ip.To4(); v4 != nil {
		return v4[0] == 100 && (v4[1]&0xc0) == 64
	}
	// Tailscale IPv6 ULA fd7a:115c:a1e0::/48 (common allocation)
	return len(ip) == net.IPv6len && ip[0] == 0xfd && ip[1] == 0x7a && ip[2] == 0x11 && ip[3] == 0x5c
}

func primaryOutboundIP() string {
	conn, err := net.DialTimeout("udp", "8.8.8.8:80", 500*time.Millisecond)
	if err != nil {
		conn, err = net.DialTimeout("udp", "[2001:4860:4860::8888]:80", 500*time.Millisecond)
		if err != nil {
			return ""
		}
	}
	defer conn.Close()
	addr, ok := conn.LocalAddr().(*net.UDPAddr)
	if !ok || addr.IP == nil {
		return ""
	}
	ip := addr.IP
	if ip.IsLoopback() || !ip.IsGlobalUnicast() || isTailscaleIP(ip) || isHamachiIP(ip) {
		return ""
	}
	return ip.String()
}

func collectTailscale() map[string]any {
	out := map[string]any{
		"available": false,
		"online":    false,
	}

	raw, err := runTailscaleStatusJSON()
	if err != nil || len(raw) == 0 {
		out["error"] = "tailscale unavailable"
		// Fall back to interface scan for a Tailscale IP.
		if ip := findTailscaleInterfaceIP(); ip != "" {
			out["ipv4"] = ip
			out["available"] = true
			out["backend_state"] = "unknown"
		}
		return out
	}

	var status tailscaleStatusJSON
	if err := json.Unmarshal(raw, &status); err != nil {
		out["error"] = "invalid tailscale status json"
		return out
	}

	out["available"] = true
	out["backend_state"] = status.BackendState
	out["version"] = status.Version
	out["magic_dns_suffix"] = status.MagicDNSSuffix
	if status.CurrentTailnet != nil {
		out["tailnet"] = status.CurrentTailnet.Name
	}

	ips := status.TailscaleIPs
	if status.Self != nil && len(status.Self.TailscaleIPs) > 0 {
		ips = status.Self.TailscaleIPs
	}
	for _, ipStr := range ips {
		ip := net.ParseIP(ipStr)
		if ip == nil {
			continue
		}
		if ip.To4() != nil {
			if _, ok := out["ipv4"]; !ok {
				out["ipv4"] = ipStr
			}
		} else if _, ok := out["ipv6"]; !ok {
			out["ipv6"] = ipStr
		}
	}

	online := strings.EqualFold(status.BackendState, "Running")
	var selfRx, selfTx int64
	if status.Self != nil {
		out["dns_name"] = strings.TrimSuffix(status.Self.DNSName, ".")
		out["hostname"] = status.Self.HostName
		out["os"] = status.Self.OS
		out["exit_node"] = status.Self.ExitNode
		if status.Self.Online {
			online = true
		}
		if status.Self.Relay != "" {
			out["relay"] = status.Self.Relay
		}
		if exp := rfc3339Time(status.Self.KeyExpiry); exp != "" {
			out["key_expiry"] = exp
		}
	}
	out["online"] = online

	peerCount := 0
	peerOnline := 0
	peers := make([]map[string]any, 0, len(status.Peer))
	for _, peer := range status.Peer {
		if peer == nil {
			continue
		}
		peerCount++
		if peer.Online {
			peerOnline++
		}
		selfRx += peer.RxBytes
		selfTx += peer.TxBytes
		entry := map[string]any{
			"hostname":  peer.HostName,
			"dns_name":  strings.TrimSuffix(peer.DNSName, "."),
			"os":        peer.OS,
			"online":    peer.Online,
			"active":    peer.Active,
			"exit_node": peer.ExitNode,
			"relay":     peer.Relay,
			"rx_bytes":  peer.RxBytes,
			"tx_bytes":  peer.TxBytes,
		}
		if exp := rfc3339Time(peer.KeyExpiry); exp != "" {
			entry["key_expiry"] = exp
		}
		for _, ipStr := range peer.TailscaleIPs {
			ip := net.ParseIP(ipStr)
			if ip == nil {
				continue
			}
			if ip.To4() != nil {
				if _, ok := entry["ipv4"]; !ok {
					entry["ipv4"] = ipStr
				}
			} else if _, ok := entry["ipv6"]; !ok {
				entry["ipv6"] = ipStr
			}
		}
		if peer.CurAddr != "" {
			entry["cur_addr"] = peer.CurAddr
		}
		if peer.LastSeen != nil && !peer.LastSeen.IsZero() {
			entry["last_seen"] = peer.LastSeen.UTC().Format(time.RFC3339)
		}
		peers = append(peers, entry)
	}
	sort.SliceStable(peers, func(i, j int) bool {
		oi, _ := peers[i]["online"].(bool)
		oj, _ := peers[j]["online"].(bool)
		if oi != oj {
			return oi && !oj
		}
		hi, _ := peers[i]["hostname"].(string)
		hj, _ := peers[j]["hostname"].(string)
		return strings.ToLower(hi) < strings.ToLower(hj)
	})
	// Keep state compact for tablet payloads.
	if len(peers) > 40 {
		peers = peers[:40]
	}
	out["peer_count"] = peerCount
	out["peer_online_count"] = peerOnline
	out["rx_bytes"] = selfRx
	out["tx_bytes"] = selfTx
	if tailscalePingEnabled {
		attachPeerLatencies(peers)
	}
	out["peers"] = peers

	if len(status.Health) > 0 {
		out["health"] = status.Health
	}
	return out
}

type tailscaleStatusJSON struct {
	Version        string                        `json:"Version"`
	BackendState   string                        `json:"BackendState"`
	TailscaleIPs   []string                      `json:"TailscaleIPs"`
	Self           *tailscalePeerJSON            `json:"Self"`
	Peer           map[string]*tailscalePeerJSON `json:"Peer"`
	Health         []string                      `json:"Health"`
	MagicDNSSuffix string                        `json:"MagicDNSSuffix"`
	CurrentTailnet *struct {
		Name           string `json:"Name"`
		MagicDNSSuffix string `json:"MagicDNSSuffix"`
	} `json:"CurrentTailnet"`
}

type tailscalePeerJSON struct {
	HostName     string     `json:"HostName"`
	DNSName      string     `json:"DNSName"`
	OS           string     `json:"OS"`
	Online       bool       `json:"Online"`
	Active       bool       `json:"Active"`
	TailscaleIPs []string   `json:"TailscaleIPs"`
	ExitNode     bool       `json:"ExitNode"`
	Relay        string     `json:"Relay"`
	CurAddr      string     `json:"CurAddr"`
	LastSeen     *time.Time `json:"LastSeen"`
	KeyExpiry    *time.Time `json:"KeyExpiry"`
	RxBytes      int64      `json:"RxBytes"`
	TxBytes      int64      `json:"TxBytes"`
}

var (
	tailscalePingEnabled = true
	pingLatencyMS        = regexp.MustCompile(`(?i)\bin\s+(\d+(?:\.\d+)?)\s*ms\b`)
)

func rfc3339Time(t *time.Time) string {
	if t == nil || t.IsZero() {
		return ""
	}
	return t.UTC().Format(time.RFC3339)
}

func parsePingLatencyMS(output string) (float64, bool) {
	m := pingLatencyMS.FindStringSubmatch(output)
	if m == nil {
		return 0, false
	}
	ms, err := strconv.ParseFloat(m[1], 64)
	if err != nil {
		return 0, false
	}
	return ms, true
}

func tailscaleBins() []string {
	if isWindows() {
		return []string{"tailscale.exe", "tailscale"}
	}
	return []string{"tailscale"}
}

func runTailscaleStatusJSON() ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()

	var lastErr error
	for _, bin := range tailscaleBins() {
		cmd := exec.CommandContext(ctx, bin, "status", "--json")
		out, err := cmd.Output()
		if err == nil {
			return out, nil
		}
		lastErr = err
	}
	return nil, lastErr
}

func attachPeerLatencies(peers []map[string]any) {
	type target struct {
		idx  int
		addr string
	}
	targets := make([]target, 0, 8)
	for i, peer := range peers {
		online, _ := peer["online"].(bool)
		if !online {
			continue
		}
		addr, _ := peer["ipv4"].(string)
		if addr == "" {
			addr, _ = peer["hostname"].(string)
		}
		if addr == "" {
			continue
		}
		targets = append(targets, target{idx: i, addr: addr})
		if len(targets) >= 8 {
			break
		}
	}
	if len(targets) == 0 {
		return
	}

	var (
		wg sync.WaitGroup
		mu sync.Mutex
	)
	for _, t := range targets {
		wg.Add(1)
		go func(t target) {
			defer wg.Done()
			ms, ok := pingTailscalePeer(t.addr)
			if !ok {
				return
			}
			mu.Lock()
			peers[t.idx]["latency_ms"] = ms
			mu.Unlock()
		}(t)
	}
	wg.Wait()
}

func pingTailscalePeer(addr string) (float64, bool) {
	ctx, cancel := context.WithTimeout(context.Background(), 2500*time.Millisecond)
	defer cancel()
	var lastOut []byte
	for _, bin := range tailscaleBins() {
		cmd := exec.CommandContext(ctx, bin, "ping", "--until-direct=false", "-c", "1", "--timeout", "1s", addr)
		out, err := cmd.CombinedOutput()
		lastOut = out
		if ms, ok := parsePingLatencyMS(string(out)); ok {
			return ms, true
		}
		if ctx.Err() != nil {
			break
		}
		_ = err
	}
	return parsePingLatencyMS(string(lastOut))
}

func findTailscaleInterfaceIP() string {
	ifaces, err := gnet.Interfaces()
	if err != nil {
		return ""
	}
	for _, iface := range ifaces {
		name := strings.ToLower(iface.Name)
		looksTS := strings.Contains(name, "tailscale") || name == "ts0" || strings.HasPrefix(name, "ts-")
		for _, addr := range iface.Addrs {
			ipStr := strings.Split(addr.Addr, "/")[0]
			ip := net.ParseIP(ipStr)
			if ip == nil {
				continue
			}
			if isTailscaleIP(ip) || looksTS {
				if ip.To4() != nil {
					return ipStr
				}
			}
		}
	}
	return ""
}

func collectPublicIP() string {
	client := &http.Client{Timeout: 2 * time.Second}
	endpoints := []string{
		"https://api.ipify.org",
		"https://ifconfig.me/ip",
		"https://icanhazip.com",
	}
	for _, url := range endpoints {
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
		if err != nil {
			cancel()
			continue
		}
		req.Header.Set("User-Agent", "InfoHub-agent/0.1")
		resp, err := client.Do(req)
		if err != nil {
			cancel()
			continue
		}
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 64))
		resp.Body.Close()
		cancel()
		if resp.StatusCode != http.StatusOK {
			continue
		}
		ip := strings.TrimSpace(string(body))
		if net.ParseIP(ip) != nil {
			return ip
		}
	}
	return ""
}

func isWindows() bool {
	return runtime.GOOS == "windows"
}
