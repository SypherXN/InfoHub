package collector

import (
	"encoding/json"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
)

const (
	diskHealthCacheFor   = 5 * time.Minute
	diskWearWarnPercent  = 80
	diskWearErrorPercent = 90
	diskTempWarnC        = 65
	diskTempErrorC       = 75
)

type diskHealthRow struct {
	Name         string
	Model        string
	Media        string
	Health       string
	Smart        string
	TempC        *float64
	WearPercent  *float64
	Reallocated  *int64
	Pending      *int64
	MediaErrors  *int64
	SparePercent *float64
	PowerOnHours *int64
}

var diskHealthCache struct {
	mu   sync.Mutex
	at   time.Time
	rows []diskHealthRow
}

func collectDiskHealth(now time.Time, state map[string]any) []models.MetricPoint {
	cached := cachedDiskHealth()
	if len(cached) == 0 {
		return nil
	}
	rows := append([]diskHealthRow(nil), cached...)
	attachNVMeTemps(rows, extraHardware().temps)
	items := make([]map[string]any, 0, len(rows))
	unhealthy := 0
	var maxWear, maxTemp float64
	var haveWear, haveTemp bool
	ok := true
	for _, row := range rows {
		item := map[string]any{
			"name":   row.Name,
			"model":  row.Model,
			"media":  row.Media,
			"health": row.Health,
			"smart":  row.Smart,
		}
		if row.TempC != nil {
			item["temp_celsius"] = *row.TempC
			if !haveTemp || *row.TempC > maxTemp {
				maxTemp = *row.TempC
				haveTemp = true
			}
		}
		if row.WearPercent != nil {
			item["wear_percent"] = *row.WearPercent
			if !haveWear || *row.WearPercent > maxWear {
				maxWear = *row.WearPercent
				haveWear = true
			}
		}
		if row.Reallocated != nil {
			item["reallocated"] = *row.Reallocated
		}
		if row.Pending != nil {
			item["pending"] = *row.Pending
		}
		if row.MediaErrors != nil {
			item["media_errors"] = *row.MediaErrors
		}
		if row.SparePercent != nil {
			item["spare_percent"] = *row.SparePercent
		}
		if row.PowerOnHours != nil {
			item["power_on_hours"] = *row.PowerOnHours
		}
		if diskRowUnhealthy(row) {
			unhealthy++
			ok = false
		}
		items = append(items, item)
	}
	summary := map[string]any{
		"ok":     ok,
		"count":  len(items),
		"drives": items,
		"source": diskHealthSource(),
	}
	state["disk_health"] = summary

	okVal := 1.0
	if !ok {
		okVal = 0
	}
	metrics := []models.MetricPoint{
		{Name: "disk.health_ok", Value: okVal, Unit: "bool", ObservedAt: now},
		{Name: "disk.unhealthy_count", Value: float64(unhealthy), Unit: "count", ObservedAt: now},
	}
	if haveWear {
		metrics = append(metrics, models.MetricPoint{
			Name: "disk.max_wear_percent", Value: maxWear, Unit: "percent", ObservedAt: now,
		})
	}
	if haveTemp {
		metrics = append(metrics, models.MetricPoint{
			Name: "disk.max_temp_celsius", Value: maxTemp, Unit: "celsius", ObservedAt: now,
		})
	}
	return metrics
}

func cachedDiskHealth() []diskHealthRow {
	diskHealthCache.mu.Lock()
	if time.Since(diskHealthCache.at) < diskHealthCacheFor && diskHealthCache.rows != nil {
		rows := diskHealthCache.rows
		diskHealthCache.mu.Unlock()
		return rows
	}
	diskHealthCache.mu.Unlock()

	rows := readDiskHealth()
	if len(rows) > 8 {
		rows = rows[:8]
	}
	if rows == nil {
		rows = []diskHealthRow{}
	}

	diskHealthCache.mu.Lock()
	diskHealthCache.rows = rows
	diskHealthCache.at = time.Now()
	diskHealthCache.mu.Unlock()
	return rows
}

func diskRowUnhealthy(row diskHealthRow) bool {
	if row.Health == "unhealthy" || row.Smart == "failed" {
		return true
	}
	if row.WearPercent != nil && *row.WearPercent >= diskWearErrorPercent {
		return true
	}
	if row.TempC != nil && *row.TempC >= diskTempErrorC {
		return true
	}
	if row.Reallocated != nil && *row.Reallocated > 0 {
		return true
	}
	if row.Pending != nil && *row.Pending > 0 {
		return true
	}
	if row.MediaErrors != nil && *row.MediaErrors > 0 {
		return true
	}
	if row.SparePercent != nil && *row.SparePercent < 10 {
		return true
	}
	return false
}

func diskRowWarning(row diskHealthRow) bool {
	if diskRowUnhealthy(row) {
		return false
	}
	if row.Health == "warning" {
		return true
	}
	if row.WearPercent != nil && *row.WearPercent >= diskWearWarnPercent {
		return true
	}
	if row.TempC != nil && *row.TempC >= diskTempWarnC {
		return true
	}
	return false
}

var lhmNVMeIndex = regexp.MustCompile(`(?i)/nvme/(\d+)/`)

func nvmeIndexFromTempKey(key string) (int, bool) {
	m := lhmNVMeIndex.FindStringSubmatch(key)
	if len(m) < 2 {
		return 0, false
	}
	n, err := strconv.Atoi(m[1])
	if err != nil {
		return 0, false
	}
	return n, true
}

func nvmeTempScore(key string) int {
	if isJunkTempKey(key) {
		return 0
	}
	k := strings.ToLower(key)
	if strings.Contains(k, "composite") {
		return 10
	}
	if strings.Contains(k, "temperature #1") {
		return 4
	}
	return 2
}

func attachNVMeTemps(rows []diskHealthRow, temps []tempReading) {
	best := map[int]tempReading{}
	score := map[int]int{}
	for _, t := range temps {
		idx, ok := nvmeIndexFromTempKey(t.Key)
		if !ok {
			continue
		}
		s := nvmeTempScore(t.Key)
		if s == 0 {
			continue
		}
		if prev, exists := score[idx]; exists && prev >= s {
			continue
		}
		best[idx] = t
		score[idx] = s
	}
	if len(best) == 0 {
		return
	}
	var nvmeAt []int
	for i, row := range rows {
		if row.Media == "nvme" {
			nvmeAt = append(nvmeAt, i)
		}
	}
	if len(nvmeAt) == 0 {
		return
	}
	if len(nvmeAt) == 1 {
		i := nvmeAt[0]
		if rows[i].TempC != nil {
			return
		}
		if t, ok := best[0]; ok {
			rows[i].TempC = ptrFloat(t.Celsius)
			return
		}
		for _, t := range best {
			rows[i].TempC = ptrFloat(t.Celsius)
			return
		}
	}
	for n, i := range nvmeAt {
		if rows[i].TempC != nil {
			continue
		}
		if t, ok := best[n]; ok {
			rows[i].TempC = ptrFloat(t.Celsius)
		}
	}
}

func ptrFloat(v float64) *float64 { return &v }
func ptrInt(v int64) *int64       { return &v }

func parseSmartctlJSON(raw []byte) (diskHealthRow, bool) {
	var payload map[string]any
	if err := json.Unmarshal(raw, &payload); err != nil {
		return diskHealthRow{}, false
	}
	row := diskHealthRow{Health: "unknown", Smart: "unavailable"}
	if msg, _ := payload["power_mode"].(map[string]any); msg != nil {
		if standby, _ := msg["is_standby"].(bool); standby {
			row.Smart = "standby"
			return row, true
		}
	}
	if messages, _ := payload["smartctl"].(map[string]any); messages != nil {
		if msgs, _ := messages["messages"].([]any); len(msgs) > 0 {
			for _, rawMsg := range msgs {
				m, _ := rawMsg.(map[string]any)
				text, _ := m["string"].(string)
				low := strings.ToLower(text)
				if strings.Contains(low, "standby") || strings.Contains(low, "sleep") {
					row.Smart = "standby"
					return row, true
				}
				if strings.Contains(low, "permission") || strings.Contains(low, "unable to") {
					row.Smart = "unavailable"
					return row, true
				}
			}
		}
	}
	if model, _ := payload["model_name"].(string); strings.TrimSpace(model) != "" {
		row.Model = strings.TrimSpace(model)
	}
	if dev, _ := payload["device"].(map[string]any); dev != nil {
		if typ, _ := dev["type"].(string); strings.EqualFold(typ, "nvme") {
			row.Media = "nvme"
		} else if typ, _ := dev["type"].(string); strings.EqualFold(typ, "sat") || strings.EqualFold(typ, "ata") {
			row.Media = "hdd"
		}
		if name, _ := dev["name"].(string); name != "" {
			row.Name = strings.TrimPrefix(name, "/dev/")
		}
	}
	if st, _ := payload["smart_status"].(map[string]any); st != nil {
		if passed, ok := st["passed"].(bool); ok {
			if passed {
				row.Smart = "ok"
				row.Health = "healthy"
			} else {
				row.Smart = "failed"
				row.Health = "unhealthy"
			}
		}
	}
	if temp, _ := payload["temperature"].(map[string]any); temp != nil {
		if c := jsonNumber(temp["current"]); c != nil && *c > 0 && *c < 120 {
			row.TempC = c
		}
	}
	if nvme, _ := payload["nvme_smart_health_information_log"].(map[string]any); nvme != nil {
		row.Media = "nvme"
		if w := jsonNumber(nvme["percentage_used"]); w != nil {
			row.WearPercent = w
		}
		if s := jsonNumber(nvme["available_spare"]); s != nil {
			row.SparePercent = s
		}
		if e := jsonInt(nvme["media_errors"]); e != nil {
			row.MediaErrors = e
		}
		if row.TempC == nil {
			if k := jsonNumber(nvme["temperature"]); k != nil && *k > 200 {
				c := *k - 273
				if c > 0 && c < 120 {
					row.TempC = &c
				}
			}
		}
	}
	if attrs, _ := payload["ata_smart_attributes"].(map[string]any); attrs != nil {
		table, _ := attrs["table"].([]any)
		for _, rawAttr := range table {
			attr, _ := rawAttr.(map[string]any)
			id := jsonInt(attr["id"])
			name, _ := attr["name"].(string)
			rawVal, _ := attr["raw"].(map[string]any)
			val := jsonInt(rawVal["value"])
			if val == nil {
				continue
			}
			switch {
			case id != nil && *id == 5, strings.EqualFold(name, "Reallocated_Sector_Ct"):
				row.Reallocated = val
			case id != nil && *id == 197, strings.EqualFold(name, "Current_Pending_Sector"):
				row.Pending = val
			case id != nil && (*id == 194 || *id == 190):
				if row.TempC == nil && *val > 0 && *val < 120 {
					c := float64(*val)
					row.TempC = &c
				}
			case id != nil && *id == 9:
				row.PowerOnHours = val
			}
		}
	}
	if row.Smart == "unavailable" && payload["smart_status"] != nil {
		row.Smart = "ok"
		if row.Health == "unknown" {
			row.Health = "healthy"
		}
	}
	return row, row.Smart != ""
}

func jsonNumber(v any) *float64 {
	switch t := v.(type) {
	case float64:
		return &t
	case json.Number:
		f, err := t.Float64()
		if err != nil {
			return nil
		}
		return &f
	case int:
		f := float64(t)
		return &f
	case int64:
		f := float64(t)
		return &f
	case string:
		f, err := strconv.ParseFloat(strings.TrimSpace(t), 64)
		if err != nil {
			return nil
		}
		return &f
	default:
		return nil
	}
}

func jsonInt(v any) *int64 {
	n := jsonNumber(v)
	if n == nil {
		return nil
	}
	i := int64(*n)
	return &i
}
