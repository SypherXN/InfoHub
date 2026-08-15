//go:build linux

package collector

import (
	"os"
	"strings"
)

func dmiIdentity() (vendor, product string) {
	vendor = readDMI("sys_vendor")
	product = readDMI("product_name")
	if product == "" {
		product = readDMI("board_name")
	}
	return vendor, product
}

func readDMI(name string) string {
	raw, err := os.ReadFile("/sys/class/dmi/id/" + name)
	if err != nil {
		return ""
	}
	s := strings.TrimSpace(string(raw))
	if ignoreHardwareValue(s) {
		return ""
	}
	return s
}
