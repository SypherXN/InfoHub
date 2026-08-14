//go:build windows

package collector

import (
	"encoding/binary"
	"math"
	"sync"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	hwinfoMapName    = `Global\HWiNFO_SENS_SM2`
	hwinfoMapNameAlt = `Global\HWiNFO_SENSORS_SM2`
	hwinfoMutexName  = `Global\HWiNFO_SM2_MUTEX`
	hwinfoSignature  = 0x53695748 // "HWiS" little-endian
	hwinfoTypeTemp   = 1
	hwinfoTypeUsage  = 7
)

type hwinfoSnapshot struct {
	temps  []tempReading
	loads  []usageReading
	cpu    float64
	cpuOK  bool
	time   float64
	timeOK bool
}

var hwinfoCache struct {
	mu   sync.Mutex
	at   time.Time
	snap hwinfoSnapshot
}

func readHWiNFO() hwinfoSnapshot {
	hwinfoCache.mu.Lock()
	defer hwinfoCache.mu.Unlock()
	if time.Since(hwinfoCache.at) < 1500*time.Millisecond {
		return hwinfoCache.snap
	}
	snap := readHWiNFOUncached()
	hwinfoCache.snap = snap
	hwinfoCache.at = time.Now()
	return snap
}

func readHWiNFOUncached() hwinfoSnapshot {
	var empty hwinfoSnapshot
	if name, err := windows.UTF16PtrFromString(hwinfoMutexName); err == nil {
		if mut, err := windows.OpenMutex(windows.SYNCHRONIZE, false, name); err == nil {
			_, _ = windows.WaitForSingleObject(mut, 50)
			defer func() {
				_ = windows.ReleaseMutex(mut)
				_ = windows.CloseHandle(mut)
			}()
		}
	}

	procOpen := windows.NewLazySystemDLL("kernel32.dll").NewProc("OpenFileMappingW")
	var handle windows.Handle
	for _, name := range []string{hwinfoMapName, hwinfoMapNameAlt} {
		ptr, err := windows.UTF16PtrFromString(name)
		if err != nil {
			continue
		}
		h, _, _ := procOpen.Call(uintptr(windows.FILE_MAP_READ), 0, uintptr(unsafe.Pointer(ptr)))
		if h != 0 {
			handle = windows.Handle(h)
			break
		}
	}
	if handle == 0 {
		return empty
	}
	defer windows.CloseHandle(handle)

	addr, err := windows.MapViewOfFile(handle, windows.FILE_MAP_READ, 0, 0, 0)
	if err != nil || addr == 0 {
		return empty
	}
	defer windows.UnmapViewOfFile(addr)

	var mbi windows.MemoryBasicInformation
	if err := windows.VirtualQuery(addr, &mbi, unsafe.Sizeof(mbi)); err != nil || mbi.RegionSize < 64 {
		return empty
	}
	src := unsafe.Slice((*byte)(unsafe.Pointer(addr)), int(mbi.RegionSize))
	if len(src) < 44 {
		return empty
	}
	off := binary.LittleEndian.Uint32(src[32:36])
	sz := binary.LittleEndian.Uint32(src[36:40])
	num := binary.LittleEndian.Uint32(src[40:44])
	need := int(off) + int(num)*int(sz)
	if need < 44 || need > len(src) {
		need = len(src)
	}
	buf := make([]byte, need)
	copy(buf, src[:need])
	return parseHWiNFO(buf)
}

func parseHWiNFO(buf []byte) hwinfoSnapshot {
	var out hwinfoSnapshot
	if len(buf) < 44 {
		return out
	}
	if binary.LittleEndian.Uint32(buf[0:4]) != hwinfoSignature {
		return out
	}
	offReading := binary.LittleEndian.Uint32(buf[32:36])
	sizeReading := binary.LittleEndian.Uint32(buf[36:40])
	numReading := binary.LittleEndian.Uint32(buf[40:44])
	if sizeReading < 292 || numReading == 0 || numReading > 10000 {
		return out
	}
	bestUtil, bestTime := 0, 0
	for i := uint32(0); i < numReading; i++ {
		start := int(offReading + i*sizeReading)
		end := start + int(sizeReading)
		if start < 0 || end > len(buf) {
			break
		}
		el := buf[start:end]
		typ := binary.LittleEndian.Uint32(el[0:4])
		label := cString(el[12:140])
		unit := ""
		if len(el) >= 284 {
			unit = cString(el[268:284])
		}
		// Value/min/max/avg are four doubles. On HWiNFO v1 they sit at offset 284
		// (end of a 316-byte reading). v2 appends UTF-8 strings after those
		// doubles (460-byte readings), so 284 is still the value, not size-32.
		if len(el) < 292 {
			continue
		}
		val := math.Float64frombits(binary.LittleEndian.Uint64(el[284:292]))
		switch typ {
		case hwinfoTypeTemp:
			if validCelsius(val) && label != "" {
				out.temps = append(out.temps, tempReading{Key: "hwinfo:" + label, Celsius: val})
			}
		case hwinfoTypeUsage:
			if val < 0 || val > 100 {
				break
			}
			if label != "" {
				out.loads = append(out.loads, usageReading{Key: "hwinfo:" + label, Percent: val})
			}
			if score := hwinfoCPUScore(label, unit); score > bestUtil {
				bestUtil = score
				out.cpu = val
				out.cpuOK = true
			}
			if score := hwinfoCPUTimeScore(label, unit); score > bestTime {
				bestTime = score
				out.time = val
				out.timeOK = true
			}
		}
	}
	return out
}

func cString(b []byte) string {
	for i, c := range b {
		if c == 0 {
			return string(b[:i])
		}
	}
	return string(b)
}
