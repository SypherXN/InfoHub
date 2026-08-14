//go:build windows

package collector

import (
	"strings"
	"sync"
	"time"
	"unsafe"

	"github.com/yusufpapurcu/wmi"
	"golang.org/x/sys/windows"
)

const (
	pdhFmtDouble        = 0x00000200
	pdhFmtNoCap100      = 0x00008000
	pdhInvalidData      = 0xC0000BC6
	pdhNoData           = 0x800007D5
	pdhCstatusValidData = 0
	pdhCstatusNewData   = 1
	processorUtility    = `\Processor Information(_Total)\% Processor Utility`
)

var (
	modPdh                     = windows.NewLazySystemDLL("pdh.dll")
	procPdhOpenQuery           = modPdh.NewProc("PdhOpenQueryW")
	procPdhAddEnglishCounterW  = modPdh.NewProc("PdhAddEnglishCounterW")
	procPdhCollectQueryData    = modPdh.NewProc("PdhCollectQueryData")
	procPdhGetFormattedCounter = modPdh.NewProc("PdhGetFormattedCounterValue")
	procPdhCloseQuery          = modPdh.NewProc("PdhCloseQuery")
)

type pdhFmtCountervalueDouble struct {
	CStatus     uint32
	DoubleValue float64
}

type cpuUtilityProbe struct {
	query   windows.Handle
	counter windows.Handle
}

func startCPUUtility() *cpuUtilityProbe {
	var query windows.Handle
	r, _, _ := procPdhOpenQuery.Call(0, 0, uintptr(unsafe.Pointer(&query)))
	if r != 0 {
		return nil
	}
	var counter windows.Handle
	name, err := windows.UTF16PtrFromString(processorUtility)
	if err != nil {
		_, _, _ = procPdhCloseQuery.Call(uintptr(query))
		return nil
	}
	r, _, _ = procPdhAddEnglishCounterW.Call(uintptr(query), uintptr(unsafe.Pointer(name)), 0, uintptr(unsafe.Pointer(&counter)))
	if r != 0 {
		_, _, _ = procPdhCloseQuery.Call(uintptr(query))
		return nil
	}
	// Prime the rate counter; the next collect after ~1s (cpu.Percent sleep) is usable.
	_, _, _ = procPdhCollectQueryData.Call(uintptr(query))
	return &cpuUtilityProbe{query: query, counter: counter}
}

func (p *cpuUtilityProbe) finish() (float64, bool) {
	if p == nil || p.query == 0 {
		return 0, false
	}
	defer func() { _, _, _ = procPdhCloseQuery.Call(uintptr(p.query)) }()
	r, _, _ := procPdhCollectQueryData.Call(uintptr(p.query))
	if r != 0 {
		return 0, false
	}
	var val pdhFmtCountervalueDouble
	r, _, _ = procPdhGetFormattedCounter.Call(uintptr(p.counter), pdhFmtDouble|pdhFmtNoCap100, 0, uintptr(unsafe.Pointer(&val)))
	if r != 0 && r != pdhInvalidData && r != pdhNoData {
		return 0, false
	}
	if val.CStatus != pdhCstatusValidData && val.CStatus != pdhCstatusNewData {
		return 0, false
	}
	v := val.DoubleValue
	if v < 0 || v != v {
		return 0, false
	}
	if v > 100 {
		v = 100
	}
	return v, true
}

var extraHWCache struct {
	mu   sync.Mutex
	at   time.Time
	snap extraHardwareSnapshot
}

func extraHardware() extraHardwareSnapshot {
	extraHWCache.mu.Lock()
	defer extraHWCache.mu.Unlock()
	if time.Since(extraHWCache.at) < 1500*time.Millisecond {
		return extraHWCache.snap
	}
	hw := readHWiNFO()
	lhm := readLHMHTTP()
	wmi := readLHMSensors()
	snap := extraHardwareSnapshot{
		temps: append(append(append([]tempReading{}, hw.temps...), lhm.temps...), wmi.temps...),
		loads: append(append(append([]usageReading{}, hw.loads...), lhm.loads...), wmi.loads...),
	}
	extraHWCache.snap = snap
	extraHWCache.at = time.Now()
	return snap
}

func extraCPUUsage() (float64, bool) {
	s := readHWiNFO()
	return s.cpu, s.cpuOK
}

func extraCPUTime() (float64, bool) {
	s := readHWiNFO()
	return s.time, s.timeOK
}

type wmiTempSensor struct {
	Name       string
	SensorType string
	Value      float32
	Identifier string
}

func readLHMSensors() extraHardwareSnapshot {
	var out extraHardwareSnapshot
	for _, ns := range []string{"root/LibreHardwareMonitor", "root/OpenHardwareMonitor"} {
		var dst []wmiTempSensor
		if err := wmi.QueryNamespace("SELECT Name, SensorType, Value, Identifier FROM Sensor", &dst, ns); err != nil {
			continue
		}
		prefix := "lhm"
		if strings.Contains(ns, "Open") {
			prefix = "ohm"
		}
		for _, s := range dst {
			key := strings.TrimSpace(s.Name + " " + s.Identifier)
			if key == "" {
				continue
			}
			full := prefix + ":" + key
			switch {
			case strings.EqualFold(s.SensorType, "Temperature"):
				out.temps = append(out.temps, tempReading{Key: full, Celsius: float64(s.Value)})
			case strings.EqualFold(s.SensorType, "Load"):
				out.loads = append(out.loads, usageReading{Key: full, Percent: float64(s.Value)})
			}
		}
	}
	return out
}
