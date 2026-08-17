package collector

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/binary"
	"encoding/hex"
	"net"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	gnet "github.com/shirou/gopsutil/v4/net"
)

const (
	certsCacheFor   = 15 * time.Minute
	tlsWarnDays     = 21
	tlsErrorDays    = 7
	tlsProbeTimeout = 1200 * time.Millisecond
	maxTLSProbes    = 6
)

var tlsPortNames = map[int]string{
	443:   "https",
	8443:  "https",
	9443:  "https",
	10443: "https",
	10000: "webmin",
	8085:  "amp",
	2019:  "caddy",
	4443:  "https",
}

type certRow struct {
	Name     string
	Port     int
	NotAfter time.Time
	DaysLeft int
	Expired  bool
	Warning  bool
}

var certsCache struct {
	mu   sync.Mutex
	at   time.Time
	rows []certRow
}

func collectCerts(now time.Time, state map[string]any) []models.MetricPoint {
	rows := cachedCerts(tlsSNIs(state))
	if len(rows) == 0 {
		return nil
	}
	items := make([]map[string]any, 0, len(rows))
	minDays := 0
	expiring := 0
	haveMin := false
	for _, row := range rows {
		item := map[string]any{
			"name":      row.Name,
			"port":      row.Port,
			"not_after": row.NotAfter.UTC().Format(time.RFC3339),
			"days_left": row.DaysLeft,
			"expired":   row.Expired,
			"warning":   row.Warning,
		}
		items = append(items, item)
		if row.Expired || row.Warning {
			expiring++
		}
		if !haveMin || row.DaysLeft < minDays {
			minDays = row.DaysLeft
			haveMin = true
		}
	}
	state["certs"] = map[string]any{
		"items":    items,
		"min_days": minDays,
		"expiring": expiring,
	}
	metrics := []models.MetricPoint{
		{Name: "tls.min_days", Value: float64(minDays), Unit: "days", ObservedAt: now},
		{Name: "tls.expiring_count", Value: float64(expiring), Unit: "count", ObservedAt: now},
	}
	return metrics
}

func cachedCerts(snis []string) []certRow {
	certsCache.mu.Lock()
	if time.Since(certsCache.at) < certsCacheFor && certsCache.rows != nil {
		rows := certsCache.rows
		certsCache.mu.Unlock()
		return rows
	}
	certsCache.mu.Unlock()

	rows := readLocalCerts(snis)
	if rows == nil {
		rows = []certRow{}
	}

	certsCache.mu.Lock()
	certsCache.rows = rows
	certsCache.at = time.Now()
	certsCache.mu.Unlock()
	return rows
}

func readLocalCerts(snis []string) []certRow {
	targets := localTLSTargets()
	if len(targets) == 0 {
		return nil
	}
	type result struct {
		row certRow
		ok  bool
	}
	outCh := make(chan result, len(targets))
	var wg sync.WaitGroup
	for _, t := range targets {
		wg.Add(1)
		go func(t tlsTarget) {
			defer wg.Done()
			row, ok := probeTLS(t, snis)
			outCh <- result{row: row, ok: ok}
		}(t)
	}
	wg.Wait()
	close(outCh)
	var rows []certRow
	seen := map[string]struct{}{}
	for r := range outCh {
		if !r.ok {
			continue
		}
		key := r.row.Name + ":" + strconv.Itoa(r.row.Port)
		if _, dup := seen[key]; dup {
			continue
		}
		seen[key] = struct{}{}
		rows = append(rows, r.row)
	}
	return rows
}

type tlsTarget struct {
	IP   string
	Port int
}

func localTLSTargets() []tlsTarget {
	wanted := map[int]string{} // port -> best IP
	for _, c := range listenTCPAddrs() {
		if _, ok := tlsPortNames[c.Port]; !ok {
			continue
		}
		if !probeableListenIP(c.IP) {
			continue
		}
		cur, exists := wanted[c.Port]
		if !exists || preferListenIP(c.IP, cur) {
			wanted[c.Port] = c.IP
		}
	}
	var targets []tlsTarget
	for port, ip := range wanted {
		probeIP := "127.0.0.1"
		if parsed := net.ParseIP(ip); parsed != nil && !parsed.IsUnspecified() && !parsed.IsLoopback() {
			probeIP = ip
		}
		targets = append(targets, tlsTarget{IP: probeIP, Port: port})
		if len(targets) >= maxTLSProbes {
			break
		}
	}
	return targets
}

func preferListenIP(next, cur string) bool {
	n, c := net.ParseIP(next), net.ParseIP(cur)
	if n == nil {
		return false
	}
	if c == nil || c.IsUnspecified() {
		return true
	}
	if n.IsUnspecified() {
		return false
	}
	// Prefer a real bind address over loopback (Tailscale Serve is often
	// only on the CGNAT IP, not 127.0.0.1).
	if c.IsLoopback() && !n.IsLoopback() {
		return true
	}
	if n.IsLoopback() && !c.IsLoopback() {
		return false
	}
	return false
}

func listenTCPAddrs() []tlsTarget {
	conns, err := gnet.Connections("tcp")
	var out []tlsTarget
	seen := map[string]struct{}{}
	if err == nil {
		for _, c := range conns {
			if c.Status != "LISTEN" {
				continue
			}
			t := tlsTarget{IP: c.Laddr.IP, Port: int(c.Laddr.Port)}
			key := t.IP + ":" + strconv.Itoa(t.Port)
			if _, dup := seen[key]; dup {
				continue
			}
			seen[key] = struct{}{}
			out = append(out, t)
		}
	}
	if len(out) == 0 {
		return listenAddrsFromProc()
	}
	return out
}

func probeableListenIP(ip string) bool {
	parsed := net.ParseIP(strings.TrimSpace(ip))
	if parsed == nil {
		return ip == "*" || ip == "0.0.0.0" || ip == "::" || ip == ""
	}
	if parsed.IsUnspecified() || parsed.IsLoopback() || parsed.IsPrivate() || parsed.IsLinkLocalUnicast() {
		return true
	}
	// Tailscale CGNAT
	v4 := parsed.To4()
	return v4 != nil && v4[0] == 100 && v4[1] >= 64 && v4[1] <= 127
}

func listenAddrsFromProc() []tlsTarget {
	seen := map[string]struct{}{}
	var out []tlsTarget
	for _, path := range []string{"/proc/net/tcp", "/proc/net/tcp6"} {
		b, err := os.ReadFile(path)
		if err != nil {
			continue
		}
		for i, line := range strings.Split(string(b), "\n") {
			if i == 0 || strings.TrimSpace(line) == "" {
				continue
			}
			fields := strings.Fields(line)
			if len(fields) < 4 || fields[3] != "0A" {
				continue
			}
			host, port, ok := parseProcAddr(fields[1])
			if !ok {
				continue
			}
			key := host + ":" + strconv.Itoa(port)
			if _, dup := seen[key]; dup {
				continue
			}
			seen[key] = struct{}{}
			out = append(out, tlsTarget{IP: host, Port: port})
		}
	}
	return out
}

func parseProcAddr(s string) (string, int, bool) {
	host, portHex, ok := strings.Cut(s, ":")
	if !ok {
		return "", 0, false
	}
	port, err := strconv.ParseInt(portHex, 16, 32)
	if err != nil {
		return "", 0, false
	}
	raw, err := hex.DecodeString(host)
	if err != nil {
		return "", 0, false
	}
	if len(raw) == 4 {
		ip := net.IPv4(raw[3], raw[2], raw[1], raw[0])
		return ip.String(), int(port), true
	}
	if len(raw) == 16 {
		var swapped [16]byte
		for i := 0; i < 16; i += 4 {
			binary.BigEndian.PutUint32(swapped[i:i+4], binary.LittleEndian.Uint32(raw[i:i+4]))
		}
		return net.IP(swapped[:]).String(), int(port), true
	}
	return "", 0, false
}

func tlsSNIs(state map[string]any) []string {
	seen := map[string]struct{}{}
	var out []string
	add := func(s string) {
		s = strings.TrimSpace(strings.TrimSuffix(s, "."))
		if s == "" {
			return
		}
		if _, dup := seen[s]; dup {
			return
		}
		seen[s] = struct{}{}
		out = append(out, s)
	}
	if netw, ok := state["network"].(map[string]any); ok {
		if ts, ok := netw["tailscale"].(map[string]any); ok {
			if dns, ok := ts["dns_name"].(string); ok {
				add(dns)
			}
			if hn, ok := ts["hostname"].(string); ok {
				add(hn)
			}
		}
	}
	if h, err := os.Hostname(); err == nil {
		add(h)
	}
	add("localhost")
	if len(out) > 3 {
		out = out[:3]
	}
	return out
}

func probeTLS(t tlsTarget, snis []string) (certRow, bool) {
	ip := t.IP
	if ip == "" || ip == "*" || ip == "0.0.0.0" || ip == "::" {
		ip = "127.0.0.1"
	}
	addr := net.JoinHostPort(ip, strconv.Itoa(t.Port))
	if len(snis) == 0 {
		snis = []string{"localhost"}
	}
	dialer := &net.Dialer{Timeout: tlsProbeTimeout}
	for i, sni := range snis {
		cfg := &tls.Config{
			InsecureSkipVerify: true,
			MinVersion:         tls.VersionTLS12,
			ServerName:         sni,
			NextProtos:         []string{"h2", "http/1.1"},
		}
		conn, err := tls.DialWithDialer(dialer, "tcp", addr, cfg)
		if err != nil && i == len(snis)-1 {
			cfg.MinVersion = 0
			conn, err = tls.DialWithDialer(dialer, "tcp", addr, cfg)
		}
		if err != nil {
			continue
		}
		cs := conn.ConnectionState()
		_ = conn.Close()
		if len(cs.PeerCertificates) == 0 {
			continue
		}
		return certRowFromPeer(t, cs.PeerCertificates[0]), true
	}
	return certRow{}, false
}

func certRowFromPeer(t tlsTarget, cert *x509.Certificate) certRow {
	name := tlsPortNames[t.Port]
	if name == "" {
		if len(cert.DNSNames) > 0 {
			name = cert.DNSNames[0]
		} else if cn := strings.TrimSpace(cert.Subject.CommonName); cn != "" {
			name = cn
		} else {
			name = "port " + strconv.Itoa(t.Port)
		}
	}
	now := time.Now()
	days := int(cert.NotAfter.Sub(now).Hours() / 24)
	if days < 0 {
		days = 0
	}
	return certRow{
		Name:     name,
		Port:     t.Port,
		NotAfter: cert.NotAfter.UTC(),
		DaysLeft: days,
		Expired:  now.After(cert.NotAfter),
		Warning:  now.After(cert.NotAfter) || days <= tlsWarnDays,
	}
}
