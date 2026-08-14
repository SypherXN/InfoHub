//go:build !windows

package collector

func pendingReboot() bool { return false }
