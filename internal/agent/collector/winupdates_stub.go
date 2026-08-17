//go:build !windows

package collector

func pendingWindowsUpdates() (int, bool) { return 0, false }
