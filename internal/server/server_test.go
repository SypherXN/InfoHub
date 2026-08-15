package server_test

import (
	"bytes"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/SypherXN/InfoHub/internal/server"
	"github.com/SypherXN/InfoHub/internal/store"
)

func TestAPIFlow(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	if err := st.EnsureAdminToken("admin-test"); err != nil {
		t.Fatal(err)
	}
	srv := server.New(st, slog.New(slog.NewTextHandler(os.Stderr, nil)), "")
	h := srv.Handler()

	// Create enrollment token
	req := httptest.NewRequest(http.MethodPost, "/api/v1/admin/enrollment-tokens", bytes.NewReader([]byte(`{"role":"agent"}`)))
	req.Header.Set("Authorization", "Bearer admin-test")
	req.Header.Set("Content-Type", "application/json")
	rr := httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusCreated {
		t.Fatalf("create token: %d %s", rr.Code, rr.Body.String())
	}
	var tok models.EnrollmentToken
	_ = json.Unmarshal(rr.Body.Bytes(), &tok)

	enrollBody, _ := json.Marshal(models.EnrollRequest{
		Token: tok.Token, Hostname: "srv1", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/enroll", bytes.NewReader(enrollBody))
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("enroll: %d %s", rr.Code, rr.Body.String())
	}
	var enrolled models.EnrollResponse
	_ = json.Unmarshal(rr.Body.Bytes(), &enrolled)

	metrics, _ := json.Marshal(models.MetricBatch{
		IdempotencyKey: "abc",
		Metrics: []models.MetricPoint{{
			Name: "cpu.usage_percent", Value: 10, Unit: "percent", ObservedAt: time.Now().UTC(),
		}},
	})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/agent/metrics", bytes.NewReader(metrics))
	req.Header.Set("Authorization", "Bearer "+enrolled.Credential)
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusNoContent {
		t.Fatalf("metrics: %d %s", rr.Code, rr.Body.String())
	}

	// Kiosk token
	req = httptest.NewRequest(http.MethodPost, "/api/v1/admin/enrollment-tokens", bytes.NewReader([]byte(`{"role":"kiosk"}`)))
	req.Header.Set("Authorization", "Bearer admin-test")
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	_ = json.Unmarshal(rr.Body.Bytes(), &tok)
	enrollBody, _ = json.Marshal(models.EnrollRequest{
		Token: tok.Token, Hostname: "tablet", OS: "android", Arch: "arm64", AgentVersion: "pwa", Role: models.RoleKiosk,
	})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/enroll", bytes.NewReader(enrollBody))
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	var kiosk models.EnrollResponse
	_ = json.Unmarshal(rr.Body.Bytes(), &kiosk)

	req = httptest.NewRequest(http.MethodGet, "/api/v1/dashboard", nil)
	req.Header.Set("Authorization", "Bearer "+kiosk.Credential)
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("dashboard: %d %s", rr.Code, rr.Body.String())
	}
	var dash models.Dashboard
	_ = json.Unmarshal(rr.Body.Bytes(), &dash)
	if len(dash.Hosts) != 1 {
		t.Fatalf("expected 1 host, got %#v", dash.Hosts)
	}
}

func TestKioskPairingAPI(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	if err := st.EnsureAdminToken("admin-test"); err != nil {
		t.Fatal(err)
	}
	h := server.New(st, slog.New(slog.NewTextHandler(os.Stderr, nil)), "").Handler()

	req := httptest.NewRequest(http.MethodPost, "/api/v1/enroll/request", bytes.NewReader([]byte(
		`{"hostname":"lenovo-tab-one","os":"android","arch":"arm64","agent_version":"pwa-0.1.0"}`,
	)))
	req.Header.Set("Content-Type", "application/json")
	rr := httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusCreated {
		t.Fatalf("request: %d %s", rr.Code, rr.Body.String())
	}
	var created models.PairingCreateResponse
	_ = json.Unmarshal(rr.Body.Bytes(), &created)
	if len(created.Code) != 6 || created.ClaimToken == "" {
		t.Fatalf("created %#v", created)
	}

	pollBody, _ := json.Marshal(models.PairingPollRequest{RequestID: created.RequestID, ClaimToken: created.ClaimToken})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/enroll/request/poll", bytes.NewReader(pollBody))
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("poll: %d %s", rr.Code, rr.Body.String())
	}
	var poll models.PairingPollResponse
	_ = json.Unmarshal(rr.Body.Bytes(), &poll)
	if poll.Status != "pending" {
		t.Fatalf("poll %#v", poll)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/v1/admin/enroll-requests", nil)
	req.Header.Set("Authorization", "Bearer admin-test")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK || !bytes.Contains(rr.Body.Bytes(), []byte("lenovo-tab-one")) {
		t.Fatalf("list: %d %s", rr.Code, rr.Body.String())
	}
	if bytes.Contains(rr.Body.Bytes(), []byte(created.Code)) {
		t.Fatal("admin list leaked pairing code")
	}

	approveBody, _ := json.Marshal(models.PairingApproveRequest{Code: created.Code})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/admin/enroll-requests/approve", bytes.NewReader(approveBody))
	req.Header.Set("Authorization", "Bearer admin-test")
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("approve: %d %s", rr.Code, rr.Body.String())
	}

	req = httptest.NewRequest(http.MethodPost, "/api/v1/enroll/request/poll", bytes.NewReader(pollBody))
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	_ = json.Unmarshal(rr.Body.Bytes(), &poll)
	if rr.Code != http.StatusOK || poll.Credential == "" || poll.Role != models.RoleKiosk {
		t.Fatalf("claim: %d %#v", rr.Code, poll)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/v1/dashboard", nil)
	req.Header.Set("Authorization", "Bearer "+poll.Credential)
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("dashboard: %d %s", rr.Code, rr.Body.String())
	}
}

func TestSiteConfigAdminAndAgentMerge(t *testing.T) {
	mig, err := store.DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	if err := st.EnsureAdminToken("admin-test"); err != nil {
		t.Fatal(err)
	}
	h := server.New(st, slog.New(slog.NewTextHandler(os.Stderr, nil)), "").Handler()

	body := []byte(`{"config":{"home":{"label":"Home","latitude":40.7,"longitude":-74.0},"work":{"label":"Work","latitude":40.75,"longitude":-73.98}}}`)
	req := httptest.NewRequest(http.MethodPut, "/api/v1/admin/site-config", bytes.NewReader(body))
	req.Header.Set("Authorization", "Bearer admin-test")
	req.Header.Set("Content-Type", "application/json")
	rr := httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("put site: %d %s", rr.Code, rr.Body.String())
	}

	req = httptest.NewRequest(http.MethodGet, "/api/v1/admin/site-config", nil)
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusUnauthorized {
		t.Fatalf("kiosk must not read site config: %d", rr.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/v1/admin/site-config", nil)
	req.Header.Set("Authorization", "Bearer admin-test")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK || !bytes.Contains(rr.Body.Bytes(), []byte(`"exists":true`)) {
		t.Fatalf("get site: %d %s", rr.Code, rr.Body.String())
	}

	tokReq := httptest.NewRequest(http.MethodPost, "/api/v1/admin/enrollment-tokens", bytes.NewReader([]byte(`{"role":"agent"}`)))
	tokReq.Header.Set("Authorization", "Bearer admin-test")
	tokReq.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, tokReq)
	var tok models.EnrollmentToken
	_ = json.Unmarshal(rr.Body.Bytes(), &tok)

	enrollBody, _ := json.Marshal(models.EnrollRequest{
		Token: tok.Token, Hostname: "box1", OS: "linux", Arch: "amd64", AgentVersion: "0.1.0", Role: models.RoleAgent,
	})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/enroll", bytes.NewReader(enrollBody))
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	var enrolled models.EnrollResponse
	_ = json.Unmarshal(rr.Body.Bytes(), &enrolled)

	inv, _ := json.Marshal(models.ModuleInventory{Modules: []models.ModuleInventoryItem{
		{ID: "weather", Version: "0.1.0", Name: "Weather", UIPageID: "weather", SchemaVersion: 1},
	}})
	req = httptest.NewRequest(http.MethodPost, "/api/v1/agent/modules", bytes.NewReader(inv))
	req.Header.Set("Authorization", "Bearer "+enrolled.Credential)
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusNoContent {
		t.Fatalf("modules: %d %s", rr.Code, rr.Body.String())
	}

	enable, _ := json.Marshal(models.UpdateHostModuleConfig{Modules: []models.ModuleConfigEntry{{ID: "weather", Enabled: true}}})
	req = httptest.NewRequest(http.MethodPut, "/api/v1/admin/hosts/"+enrolled.HostID+"/modules", bytes.NewReader(enable))
	req.Header.Set("Authorization", "Bearer admin-test")
	req.Header.Set("Content-Type", "application/json")
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("enable: %d %s", rr.Code, rr.Body.String())
	}
	if bytes.Contains(rr.Body.Bytes(), []byte("latitude")) {
		t.Fatal("admin module GET/PUT must not embed site coordinates")
	}

	req = httptest.NewRequest(http.MethodGet, "/api/v1/agent/config", nil)
	req.Header.Set("Authorization", "Bearer "+enrolled.Credential)
	rr = httptest.NewRecorder()
	h.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK || !bytes.Contains(rr.Body.Bytes(), []byte(`"latitude":40.7`)) {
		t.Fatalf("agent config should merge site coords: %d %s", rr.Code, rr.Body.String())
	}
}
