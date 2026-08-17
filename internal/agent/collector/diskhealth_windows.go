//go:build windows

package collector

import (
	"strings"

	"github.com/yusufpapurcu/wmi"
)

const storageNS = `root\Microsoft\Windows\Storage`

type winPhysicalDisk struct {
	DeviceId     string
	FriendlyName string
	MediaType    uint16
	HealthStatus uint16
	Size         uint64
	BusType      uint16
}

type winReliability struct {
	DeviceId         string
	Temperature      uint16
	Wear             uint16
	ReadErrorsTotal  uint64
	WriteErrorsTotal uint64
	PowerOnHours     uint64
}

func diskHealthSource() string { return "windows-storage" }

func readDiskHealth() []diskHealthRow {
	var disks []winPhysicalDisk
	if err := wmi.QueryNamespace(
		"SELECT DeviceId, FriendlyName, MediaType, HealthStatus, Size, BusType FROM MSFT_PhysicalDisk",
		&disks,
		storageNS,
	); err != nil || len(disks) == 0 {
		return nil
	}
	relByID := map[string]winReliability{}
	var rels []winReliability
	if err := wmi.QueryNamespace(
		"SELECT DeviceId, Temperature, Wear, ReadErrorsTotal, WriteErrorsTotal, PowerOnHours FROM MSFT_StorageReliabilityCounter",
		&rels,
		storageNS,
	); err == nil {
		for _, r := range rels {
			relByID[strings.TrimSpace(r.DeviceId)] = r
		}
	}

	var out []diskHealthRow
	for _, d := range disks {
		if skipWinBus(d.BusType) {
			continue
		}
		name := strings.TrimSpace(d.FriendlyName)
		if name == "" {
			name = "Disk " + strings.TrimSpace(d.DeviceId)
		}
		row := diskHealthRow{
			Name:   name,
			Model:  name,
			Media:  winMedia(d.MediaType, d.BusType),
			Health: winHealth(d.HealthStatus),
			Smart:  "ok",
		}
		if row.Health == "unhealthy" {
			row.Smart = "failed"
		} else if row.Health == "unknown" {
			row.Smart = "unavailable"
		}
		if rel, ok := relByID[strings.TrimSpace(d.DeviceId)]; ok {
			if rel.Temperature > 0 && rel.Temperature < 120 {
				row.TempC = ptrFloat(float64(rel.Temperature))
			}
			if rel.Wear > 0 && rel.Wear <= 100 && (d.MediaType == 4 || d.BusType == 17) {
				row.WearPercent = ptrFloat(float64(rel.Wear))
			}
			if rel.PowerOnHours > 0 {
				row.PowerOnHours = ptrInt(int64(rel.PowerOnHours))
			}
			errs := int64(rel.ReadErrorsTotal + rel.WriteErrorsTotal)
			if errs > 0 {
				row.MediaErrors = &errs
			}
		}
		out = append(out, row)
	}
	return out
}

func skipWinBus(bus uint16) bool {
	switch bus {
	case 14, 15: // Virtual, FileBackedVirtual
		return true
	default:
		return false
	}
}

func winMedia(media, bus uint16) string {
	if bus == 17 {
		return "nvme"
	}
	switch media {
	case 3:
		return "hdd"
	case 4:
		return "ssd"
	case 5:
		return "scm"
	default:
		if bus == 7 {
			return "usb"
		}
		return "unknown"
	}
}

func winHealth(status uint16) string {
	switch status {
	case 0:
		return "healthy"
	case 1:
		return "warning"
	case 2:
		return "unhealthy"
	default:
		return "unknown"
	}
}
