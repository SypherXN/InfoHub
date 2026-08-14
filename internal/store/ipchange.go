package store

import (
	"encoding/json"
	"net"
	"time"
)

func applyNetworkIPChanges(state, prev map[string]any, now time.Time) {
	if state == nil {
		return
	}
	newNet := asStringMap(state["network"])
	if newNet == nil {
		return
	}
	prevNet := asStringMap(prev["network"])
	changes := asStringMap(valueAt(prevNet, "ip_changes"))
	if changes == nil {
		changes = map[string]any{}
	}

	for _, key := range []string{"local_ipv4", "public_ip"} {
		curr := stringVal(newNet[key])
		old := stringVal(valueAt(prevNet, key))
		if key == "local_ipv4" && (isHamachiAddr(curr) || isHamachiAddr(old)) {
			delete(changes, key)
			continue
		}
		if curr != "" && old != "" && curr != old {
			changes[key] = map[string]any{
				"previous":   old,
				"current":    curr,
				"changed_at": now.UTC().Truncate(time.Second).Format(time.RFC3339),
			}
			continue
		}
		if existing := asStringMap(changes[key]); existing != nil {
			if key == "local_ipv4" && (isHamachiAddr(stringVal(existing["previous"])) || isHamachiAddr(stringVal(existing["current"]))) {
				delete(changes, key)
				continue
			}
			changes[key] = existing
		}
	}
	if len(changes) > 0 {
		newNet["ip_changes"] = changes
		state["network"] = newNet
	}
}

func asStringMap(v any) map[string]any {
	if v == nil {
		return nil
	}
	if m, ok := v.(map[string]any); ok {
		return m
	}
	b, err := json.Marshal(v)
	if err != nil {
		return nil
	}
	var out map[string]any
	if json.Unmarshal(b, &out) != nil {
		return nil
	}
	return out
}

func valueAt(m map[string]any, key string) any {
	if m == nil {
		return nil
	}
	return m[key]
}

func stringVal(v any) string {
	s, _ := v.(string)
	return s
}

func isHamachiAddr(s string) bool {
	if s == "" {
		return false
	}
	ip := net.ParseIP(s)
	if ip == nil {
		return false
	}
	if v4 := ip.To4(); v4 != nil {
		return v4[0] == 25
	}
	return len(ip) == net.IPv6len && ip[0] == 0x26 && ip[1] == 0x20 && ip[2] == 0x00 && ip[3] == 0x9b
}
