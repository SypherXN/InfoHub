//go:build !linux

package collector

func dmiIdentity() (vendor, product string) {
	return "", ""
}
