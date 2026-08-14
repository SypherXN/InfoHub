package collector

import (
	"reflect"
	"testing"
)

func TestParseSystemctlShow(t *testing.T) {
	in := `Id=infohub-api.service
LoadState=loaded
ActiveState=active
SubState=running
Description=InfoHub API
UnitFileState=enabled
NRestarts=0

Id=missing.service
LoadState=not-found
ActiveState=inactive
SubState=dead
Description=missing.service
`
	got := parseSystemctlShow(in)
	if len(got) != 2 {
		t.Fatalf("blocks=%d", len(got))
	}
	if got[0]["Id"] != "infohub-api.service" || got[0]["ActiveState"] != "active" {
		t.Fatalf("%v", got[0])
	}
	if got[1]["LoadState"] != "not-found" {
		t.Fatalf("%v", got[1])
	}
}

func TestKeepSystemdUnit(t *testing.T) {
	if keepSystemdUnit(map[string]string{"Id": "nginx.service", "LoadState": "loaded", "ActiveState": "inactive", "UnitFileState": "disabled"}) {
		t.Fatal("disabled nginx should be skipped")
	}
	if !keepSystemdUnit(map[string]string{"Id": "homebot.service", "LoadState": "loaded", "ActiveState": "active", "UnitFileState": "enabled"}) {
		t.Fatal("homebot should be kept")
	}
}

func TestDockerContainerOK(t *testing.T) {
	if !dockerContainerOK("running", "Up 4 weeks (healthy)") {
		t.Fatal("healthy running should be ok")
	}
	if !dockerContainerOK("running", "Up 3 minutes") {
		t.Fatal("running without health should be ok")
	}
	if dockerContainerOK("running", "Up 1 minute (unhealthy)") {
		t.Fatal("unhealthy should fail")
	}
	if dockerContainerOK("exited", "Exited (0) 2 days ago") {
		t.Fatal("exited should fail")
	}
}

func TestSkipDockerName(t *testing.T) {
	if !skipDockerName("k8s_pause_foo") {
		t.Fatal("expected skip")
	}
	if skipDockerName("rusttools-api-1") {
		t.Fatal("should keep rusttools")
	}
}

func TestSystemdUnitName(t *testing.T) {
	if got := systemdUnitName("logmein-hamachi.service", "LSB: Start/stop logmein-hamachi engine"); got != "Hamachi" {
		t.Fatalf("got %q", got)
	}
	if got := systemdUnitName("ampinstmgr.service", "AMP Instance Manager"); got != "AMP" {
		t.Fatalf("got %q", got)
	}
	if got := systemdUnitName("nginx.service", "A high performance web server"); got != "A high performance web server" {
		t.Fatalf("got %q", got)
	}
}

func TestKeepGeneratedHamachi(t *testing.T) {
	if !keepSystemdUnit(map[string]string{
		"Id": "logmein-hamachi.service", "LoadState": "loaded", "ActiveState": "active", "UnitFileState": "generated",
	}) {
		t.Fatal("generated hamachi should be kept")
	}
}

func TestWatchUnitNamesDefault(t *testing.T) {
	t.Setenv("INFOHUB_WATCH_UNITS", "")
	if !reflect.DeepEqual(watchUnitNames(), defaultWatchUnits) {
		t.Fatalf("%v", watchUnitNames())
	}
	t.Setenv("INFOHUB_WATCH_UNITS", "homebot, mta-lab-api.service")
	got := watchUnitNames()
	if got[0] != "homebot.service" || got[1] != "mta-lab-api.service" {
		t.Fatalf("%v", got)
	}
}
