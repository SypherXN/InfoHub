package collector

import (
	"encoding/json"
	"strconv"
	"strings"
	"unicode"
)

// lhmNode is the LibreHardwareMonitor /data.json tree.
type lhmNode struct {
	Text     string
	Type     string
	Value    any
	SensorId string
	Children []lhmNode
}

func parseLHMTempsJSON(raw []byte) []tempReading {
	return parseLHMJSON(raw).temps
}

func parseLHMJSON(raw []byte) extraHardwareSnapshot {
	var root lhmNode
	if err := json.Unmarshal(raw, &root); err != nil {
		return extraHardwareSnapshot{}
	}
	var out extraHardwareSnapshot
	walkLHM(root, &out)
	return out
}

func walkLHM(n lhmNode, out *extraHardwareSnapshot) {
	key := lhmSensorKey(n)
	switch {
	case strings.EqualFold(n.Type, "Temperature"):
		if c, ok := lhmNumber(n.Value); ok && validCelsius(c) && key != "" {
			out.temps = append(out.temps, tempReading{Key: "lhm:" + key, Celsius: c})
		}
	case strings.EqualFold(n.Type, "Load"):
		if p, ok := lhmNumber(n.Value); ok && p >= 0 && p <= 100 && key != "" {
			out.loads = append(out.loads, usageReading{Key: "lhm:" + key, Percent: p})
		}
	}
	for _, child := range n.Children {
		walkLHM(child, out)
	}
}

func lhmSensorKey(n lhmNode) string {
	key := strings.TrimSpace(n.Text)
	if n.SensorId != "" {
		key = strings.TrimSpace(n.Text + " " + n.SensorId)
	}
	if key == "" {
		key = n.SensorId
	}
	return key
}

func lhmCelsius(v any) (float64, bool) {
	return lhmNumber(v)
}

func lhmNumber(v any) (float64, bool) {
	switch t := v.(type) {
	case float64:
		return t, true
	case json.Number:
		f, err := t.Float64()
		return f, err == nil
	case string:
		s := strings.TrimSpace(t)
		if s == "" || strings.EqualFold(s, "-") {
			return 0, false
		}
		var b strings.Builder
		for i, r := range s {
			if r == '-' && i == 0 {
				b.WriteRune(r)
				continue
			}
			if r == '.' || unicode.IsDigit(r) {
				b.WriteRune(r)
				continue
			}
			break
		}
		f, err := strconv.ParseFloat(b.String(), 64)
		return f, err == nil
	default:
		return 0, false
	}
}
