//go:build !windows

package collector

type cpuUtilityProbe struct{}

func startCPUUtility() *cpuUtilityProbe { return nil }

func (p *cpuUtilityProbe) finish() (float64, bool) { return 0, false }

func extraHardware() extraHardwareSnapshot { return extraHardwareSnapshot{} }

func extraCPUUsage() (float64, bool) { return 0, false }

func extraCPUTime() (float64, bool) { return 0, false }
