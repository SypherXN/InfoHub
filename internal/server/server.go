package server

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/SypherXN/InfoHub/internal/models"
	"github.com/SypherXN/InfoHub/internal/store"
)

const (
	dashboardNotifyWait     = 1500 * time.Millisecond
	defaultHistoryMaxPoints = 120
	maxHistoryMaxPoints     = 500
)

type Server struct {
	Store  *store.Store
	Log    *slog.Logger
	WebDir string

	mu       sync.Mutex
	clients  map[chan []byte]struct{}
	notifyCh chan struct{}
}

func New(st *store.Store, log *slog.Logger, webDir string) *Server {
	s := &Server{
		Store:    st,
		Log:      log,
		WebDir:   webDir,
		clients:  map[chan []byte]struct{}{},
		notifyCh: make(chan struct{}, 1),
	}
	go s.notifyLoop()
	return s
}

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v1/healthz", s.handleHealthz)
	mux.HandleFunc("GET /api/v1/readyz", s.handleReadyz)
	mux.HandleFunc("POST /api/v1/enroll", s.handleEnroll)
	mux.HandleFunc("POST /api/v1/enroll/request", s.handleCreateEnrollRequest)
	mux.HandleFunc("POST /api/v1/enroll/request/poll", s.handlePollEnrollRequest)

	mux.HandleFunc("POST /api/v1/agent/heartbeat", s.requireRole(models.RoleAgent, s.handleHeartbeat))
	mux.HandleFunc("POST /api/v1/agent/metrics", s.requireRole(models.RoleAgent, s.handleMetrics))
	mux.HandleFunc("POST /api/v1/agent/modules", s.requireRole(models.RoleAgent, s.handleReportModules))
	mux.HandleFunc("GET /api/v1/agent/config", s.requireRole(models.RoleAgent, s.handleAgentConfig))
	mux.HandleFunc("POST /api/v1/agent/module-data", s.requireRole(models.RoleAgent, s.handleModuleData))

	mux.HandleFunc("GET /api/v1/dashboard", s.requireAny(s.handleDashboard, models.RoleKiosk, models.RoleAdmin))
	mux.HandleFunc("GET /api/v1/dashboard/stream", s.requireAny(s.handleDashboardStream, models.RoleKiosk, models.RoleAdmin))
	mux.HandleFunc("GET /api/v1/hosts", s.requireAny(s.handleListHosts, models.RoleKiosk, models.RoleAdmin))
	mux.HandleFunc("GET /api/v1/hosts/{hostId}/history", s.requireAny(s.handleHistory, models.RoleKiosk, models.RoleAdmin))

	mux.HandleFunc("POST /api/v1/admin/enrollment-tokens", s.requireRole(models.RoleAdmin, s.handleCreateEnrollmentToken))
	mux.HandleFunc("GET /api/v1/admin/enroll-requests", s.requireRole(models.RoleAdmin, s.handleListEnrollRequests))
	mux.HandleFunc("POST /api/v1/admin/enroll-requests/approve", s.requireRole(models.RoleAdmin, s.handleApproveEnrollRequest))
	mux.HandleFunc("GET /api/v1/admin/hosts/{hostId}/modules", s.requireRole(models.RoleAdmin, s.handleAdminGetModules))
	mux.HandleFunc("PUT /api/v1/admin/hosts/{hostId}/modules", s.requireRole(models.RoleAdmin, s.handleAdminUpdateModules))
	mux.HandleFunc("GET /api/v1/admin/site-config", s.requireRole(models.RoleAdmin, s.handleGetSiteConfig))
	mux.HandleFunc("PUT /api/v1/admin/site-config", s.requireRole(models.RoleAdmin, s.handlePutSiteConfig))
	mux.HandleFunc("POST /api/v1/admin/devices/{deviceId}/revoke", s.requireRole(models.RoleAdmin, s.handleRevoke))

	if s.WebDir != "" {
		fs := http.FileServer(http.Dir(s.WebDir))
		mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
			if strings.HasPrefix(r.URL.Path, "/api/") {
				http.NotFound(w, r)
				return
			}
			// SPA fallback: try file, else index.html
			path := r.URL.Path
			if path == "/" || path == "/index.html" || (path != "/" && !strings.Contains(path, ".")) {
				w.Header().Set("Cache-Control", "no-cache")
			} else if strings.HasPrefix(path, "/assets/") {
				w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
			}
			if path != "/" && !strings.Contains(path, ".") {
				http.ServeFile(w, r, s.WebDir+"/index.html")
				return
			}
			fs.ServeHTTP(w, r)
		})
	}
	return withCORS(mux)
}

func withCORS(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Access-Control-Allow-Origin", "*")
		w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type")
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		next.ServeHTTP(w, r)
	})
}

type ctxKey int

const deviceKey ctxKey = 1

func (s *Server) requireRole(role models.Role, next http.HandlerFunc) http.HandlerFunc {
	return s.requireAny(next, role)
}

func (s *Server) requireAny(next http.HandlerFunc, roles ...models.Role) http.HandlerFunc {
	allowed := map[models.Role]struct{}{}
	for _, r := range roles {
		allowed[r] = struct{}{}
	}
	return func(w http.ResponseWriter, r *http.Request) {
		token := bearer(r)
		if token == "" {
			writeErr(w, http.StatusUnauthorized, "missing token", "unauthorized")
			return
		}
		dev, err := s.Store.Authenticate(token)
		if err != nil {
			writeErr(w, http.StatusUnauthorized, "invalid token", "unauthorized")
			return
		}
		if _, ok := allowed[dev.Role]; !ok {
			writeErr(w, http.StatusForbidden, "forbidden", "forbidden")
			return
		}
		ctx := context.WithValue(r.Context(), deviceKey, dev)
		next(w, r.WithContext(ctx))
	}
}

func deviceFrom(ctx context.Context) *store.Device {
	d, _ := ctx.Value(deviceKey).(*store.Device)
	return d
}

func bearer(r *http.Request) string {
	h := r.Header.Get("Authorization")
	if strings.HasPrefix(strings.ToLower(h), "bearer ") {
		return strings.TrimSpace(h[7:])
	}
	return ""
}

func (s *Server) handleHealthz(w http.ResponseWriter, _ *http.Request) {
	writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
}

func (s *Server) handleReadyz(w http.ResponseWriter, r *http.Request) {
	if err := s.Store.Ready(r.Context()); err != nil {
		writeErr(w, http.StatusServiceUnavailable, "not ready", "not_ready")
		return
	}
	writeJSON(w, http.StatusOK, map[string]string{"status": "ready"})
}

func (s *Server) handleEnroll(w http.ResponseWriter, r *http.Request) {
	var req models.EnrollRequest
	if err := decodeJSON(r, &req); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	resp, err := s.Store.Enroll(req)
	if errors.Is(err, store.ErrUnauthorized) {
		writeErr(w, http.StatusUnauthorized, "invalid enrollment token", "unauthorized")
		return
	}
	if err != nil {
		s.Log.Error("enroll failed", "err", err)
		writeErr(w, http.StatusInternalServerError, "enroll failed", "internal")
		return
	}
	s.notify()
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) handleCreateEnrollRequest(w http.ResponseWriter, r *http.Request) {
	var req models.PairingCreateRequest
	if err := decodeJSON(r, &req); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	resp, err := s.Store.CreateEnrollRequest(req, 0)
	if errors.Is(err, store.ErrTooMany) {
		writeErr(w, http.StatusTooManyRequests, "too many pending enrollment requests", "too_many")
		return
	}
	if err != nil {
		s.Log.Error("enroll request failed", "err", err)
		writeErr(w, http.StatusInternalServerError, "enroll request failed", "internal")
		return
	}
	writeJSON(w, http.StatusCreated, resp)
}

func (s *Server) handlePollEnrollRequest(w http.ResponseWriter, r *http.Request) {
	var req models.PairingPollRequest
	if err := decodeJSON(r, &req); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	resp, err := s.Store.PollEnrollRequest(req)
	if errors.Is(err, store.ErrUnauthorized) {
		writeErr(w, http.StatusUnauthorized, "invalid enrollment request", "unauthorized")
		return
	}
	if err != nil {
		s.Log.Error("enroll poll failed", "err", err)
		writeErr(w, http.StatusInternalServerError, "enroll poll failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) handleListEnrollRequests(w http.ResponseWriter, _ *http.Request) {
	items, err := s.Store.ListEnrollRequests()
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "list failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"requests": items})
}

func (s *Server) handleApproveEnrollRequest(w http.ResponseWriter, r *http.Request) {
	var req models.PairingApproveRequest
	if err := decodeJSON(r, &req); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	resp, err := s.Store.ApproveEnrollRequest(req.Code)
	if errors.Is(err, store.ErrUnauthorized) {
		writeErr(w, http.StatusUnauthorized, "invalid pairing code", "unauthorized")
		return
	}
	if errors.Is(err, store.ErrExpired) {
		writeErr(w, http.StatusGone, "pairing code expired", "expired")
		return
	}
	if err != nil {
		s.Log.Error("approve enroll request failed", "err", err)
		writeErr(w, http.StatusInternalServerError, "approve failed", "internal")
		return
	}
	s.notify()
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) handleHeartbeat(w http.ResponseWriter, r *http.Request) {
	dev := deviceFrom(r.Context())
	var hb models.Heartbeat
	if err := decodeJSON(r, &hb); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	if err := s.Store.Heartbeat(dev.HostID, hb); err != nil {
		writeErr(w, http.StatusInternalServerError, "heartbeat failed", "internal")
		return
	}
	_ = s.Store.TouchDevice(dev.ID, dev.HostID, hb.AgentVersion)
	s.notify()
	w.WriteHeader(http.StatusNoContent)
}

func (s *Server) handleMetrics(w http.ResponseWriter, r *http.Request) {
	dev := deviceFrom(r.Context())
	var batch models.MetricBatch
	if err := decodeJSON(r, &batch); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	if err := s.Store.IngestMetrics(dev.HostID, batch); err != nil {
		s.Log.Error("ingest metrics", "err", err)
		writeErr(w, http.StatusInternalServerError, "ingest failed", "internal")
		return
	}
	_ = s.Store.TouchDevice(dev.ID, dev.HostID, "")
	s.notify()
	w.WriteHeader(http.StatusNoContent)
}

func (s *Server) handleReportModules(w http.ResponseWriter, r *http.Request) {
	dev := deviceFrom(r.Context())
	var inv models.ModuleInventory
	if err := decodeJSON(r, &inv); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	if err := s.Store.ReportModules(dev.HostID, inv); err != nil {
		writeErr(w, http.StatusInternalServerError, "report failed", "internal")
		return
	}
	s.notify()
	w.WriteHeader(http.StatusNoContent)
}

func (s *Server) handleAgentConfig(w http.ResponseWriter, r *http.Request) {
	dev := deviceFrom(r.Context())
	cfg, err := s.Store.GetHostModuleConfig(dev.HostID)
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "host not found", "not_found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "config failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, s.Store.ApplySiteSettings(cfg))
}

func (s *Server) handleModuleData(w http.ResponseWriter, r *http.Request) {
	dev := deviceFrom(r.Context())
	var payload models.ModuleDataPayload
	if err := decodeJSON(r, &payload); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	if err := s.Store.IngestModuleData(dev.HostID, payload); err != nil {
		writeErr(w, http.StatusInternalServerError, "ingest failed", "internal")
		return
	}
	s.notify()
	w.WriteHeader(http.StatusNoContent)
}

func (s *Server) handleDashboard(w http.ResponseWriter, r *http.Request) {
	dash, err := s.Store.BuildDashboard(r.Context())
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "dashboard failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, dash)
}

func (s *Server) handleDashboardStream(w http.ResponseWriter, r *http.Request) {
	flusher, ok := w.(http.Flusher)
	if !ok {
		writeErr(w, http.StatusInternalServerError, "streaming unsupported", "internal")
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")

	ch := make(chan []byte, 8)
	s.mu.Lock()
	s.clients[ch] = struct{}{}
	s.mu.Unlock()
	defer func() {
		s.mu.Lock()
		delete(s.clients, ch)
		s.mu.Unlock()
		close(ch)
	}()

	// Initial snapshot
	if dash, err := s.Store.BuildDashboard(r.Context()); err == nil {
		b, _ := json.Marshal(dash)
		_, _ = w.Write([]byte("event: dashboard\ndata: "))
		_, _ = w.Write(b)
		_, _ = w.Write([]byte("\n\n"))
		flusher.Flush()
	}

	ticker := time.NewTicker(15 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case msg := <-ch:
			_, _ = w.Write([]byte("event: dashboard\ndata: "))
			_, _ = w.Write(msg)
			_, _ = w.Write([]byte("\n\n"))
			flusher.Flush()
		case <-ticker.C:
			_, _ = w.Write([]byte(": ping\n\n"))
			flusher.Flush()
		}
	}
}

func (s *Server) notify() {
	select {
	case s.notifyCh <- struct{}{}:
	default:
	}
}

func (s *Server) notifyLoop() {
	ticker := time.NewTicker(dashboardNotifyWait)
	defer ticker.Stop()
	dirty := false
	for {
		select {
		case <-s.notifyCh:
			dirty = true
		case <-ticker.C:
			if !dirty {
				continue
			}
			dirty = false
			s.broadcastDashboard()
		}
	}
}

func (s *Server) broadcastDashboard() {
	s.mu.Lock()
	n := len(s.clients)
	s.mu.Unlock()
	if n == 0 {
		return
	}
	dash, err := s.Store.BuildDashboard(context.Background())
	if err != nil {
		return
	}
	b, err := json.Marshal(dash)
	if err != nil {
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	for ch := range s.clients {
		select {
		case ch <- b:
		default:
		}
	}
}

func (s *Server) handleListHosts(w http.ResponseWriter, _ *http.Request) {
	hosts, err := s.Store.ListHosts()
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "list failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"hosts": hosts})
}

func (s *Server) handleHistory(w http.ResponseWriter, r *http.Request) {
	hostID := r.PathValue("hostId")
	metric := r.URL.Query().Get("metric")
	if metric == "" {
		writeErr(w, http.StatusBadRequest, "metric required", "bad_request")
		return
	}
	hours := 168
	if v := r.URL.Query().Get("hours"); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 {
			hours = n
		}
	}
	maxPoints := defaultHistoryMaxPoints
	if v := r.URL.Query().Get("max_points"); v != "" {
		if n, err := strconv.Atoi(v); err == nil {
			maxPoints = n
		}
	}
	if maxPoints < 1 {
		maxPoints = defaultHistoryMaxPoints
	}
	if maxPoints > maxHistoryMaxPoints {
		maxPoints = maxHistoryMaxPoints
	}
	since := time.Now().UTC().Add(-time.Duration(hours) * time.Hour)
	resp, err := s.Store.History(hostID, metric, since)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "history failed", "internal")
		return
	}
	resp.Samples = store.DownsampleHistory(resp.Samples, maxPoints)
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) handleCreateEnrollmentToken(w http.ResponseWriter, r *http.Request) {
	var req models.CreateEnrollmentTokenRequest
	_ = decodeJSON(r, &req)
	if req.Role == "" {
		req.Role = models.RoleAgent
	}
	ttl := time.Duration(req.TTLMinutes) * time.Minute
	if ttl <= 0 {
		ttl = time.Hour
	}
	tok, err := s.Store.CreateEnrollmentToken(req.Role, req.Label, ttl)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "create token failed", "internal")
		return
	}
	writeJSON(w, http.StatusCreated, tok)
}

func (s *Server) handleAdminGetModules(w http.ResponseWriter, r *http.Request) {
	cfg, err := s.Store.GetHostModuleConfig(r.PathValue("hostId"))
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "host not found", "not_found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "get modules failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, cfg)
}

func (s *Server) handleAdminUpdateModules(w http.ResponseWriter, r *http.Request) {
	var update models.UpdateHostModuleConfig
	if err := decodeJSON(r, &update); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	cfg, err := s.Store.UpdateHostModuleConfig(r.PathValue("hostId"), update)
	if errors.Is(err, store.ErrConflict) {
		writeErr(w, http.StatusConflict, err.Error(), "conflict")
		return
	}
	if errors.Is(err, store.ErrNotFound) {
		writeErr(w, http.StatusNotFound, "host not found", "not_found")
		return
	}
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "update failed", "internal")
		return
	}
	s.notify()
	writeJSON(w, http.StatusOK, cfg)
}

func (s *Server) handleGetSiteConfig(w http.ResponseWriter, _ *http.Request) {
	view, err := s.Store.SiteConfigView()
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "site config failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, view)
}

func (s *Server) handlePutSiteConfig(w http.ResponseWriter, r *http.Request) {
	var update models.SiteConfigUpdate
	if err := decodeJSON(r, &update); err != nil {
		writeErr(w, http.StatusBadRequest, "invalid body", "bad_request")
		return
	}
	if update.Path == nil && update.Config == nil {
		writeErr(w, http.StatusBadRequest, "path or config required", "bad_request")
		return
	}
	if update.Path != nil {
		if err := s.Store.SetSiteConfigPath(*update.Path); err != nil {
			if errors.Is(err, store.ErrConflict) {
				writeErr(w, http.StatusConflict, err.Error(), "conflict")
				return
			}
			writeErr(w, http.StatusInternalServerError, "update path failed", "internal")
			return
		}
	}
	if update.Config != nil {
		if err := s.Store.WriteSiteObject(update.Config); err != nil {
			writeErr(w, http.StatusInternalServerError, "write site config failed", "internal")
			return
		}
	}
	view, err := s.Store.SiteConfigView()
	if err != nil {
		writeErr(w, http.StatusInternalServerError, "site config failed", "internal")
		return
	}
	writeJSON(w, http.StatusOK, view)
}

func (s *Server) handleRevoke(w http.ResponseWriter, r *http.Request) {
	if err := s.Store.RevokeDevice(r.PathValue("deviceId")); err != nil {
		if errors.Is(err, store.ErrNotFound) {
			writeErr(w, http.StatusNotFound, "device not found", "not_found")
			return
		}
		writeErr(w, http.StatusInternalServerError, "revoke failed", "internal")
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func decodeJSON(r *http.Request, dest any) error {
	defer r.Body.Close()
	dec := json.NewDecoder(io.LimitReader(r.Body, 1<<20))
	dec.DisallowUnknownFields()
	return dec.Decode(dest)
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, status int, msg, code string) {
	writeJSON(w, status, models.APIError{Error: msg, Code: code})
}
