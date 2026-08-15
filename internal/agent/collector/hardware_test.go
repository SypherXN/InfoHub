package collector

import "testing"

func TestCleanCPUModel(t *testing.T) {
	got := cleanCPUModel("  Intel(R) Core(TM) i7-14700K CPU @ 3.40GHz  ")
	want := "Intel Core i7-14700K CPU @ 3.40GHz"
	if got != want {
		t.Fatalf("got %q want %q", got, want)
	}
}

func TestIgnoreHardwareValue(t *testing.T) {
	if !ignoreHardwareValue("To Be Filled By O.E.M.") {
		t.Fatal("placeholder should be ignored")
	}
	if ignoreHardwareValue("Ampere Altra") {
		t.Fatal("real product should be kept")
	}
}
