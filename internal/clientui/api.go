package clientui

import (
	"embed"
	"encoding/json"
	"io/fs"
	"net/http"

	"github.com/lwfire1413/grok/internal/tunnel"
)

//go:embed static/*
var staticFS embed.FS

// UI is the embedded client frontend.
func UI() fs.FS {
	sub, err := fs.Sub(staticFS, "static")
	if err != nil {
		panic(err)
	}
	return sub
}

// Server is the local Pathline client HTTP API and UI.
type Server struct {
	Ctrl *tunnel.Controller
	UI   fs.FS
}

func (s Server) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v1/status", s.status)
	mux.HandleFunc("POST /api/v1/connect", s.connect)
	mux.HandleFunc("POST /api/v1/disconnect", s.disconnect)
	mux.HandleFunc("POST /api/v1/settings", s.settings)
	if s.UI != nil {
		mux.Handle("GET /", http.FileServer(http.FS(s.UI)))
	}
	return withLocalOnly(mux)
}

// Handler returns the local-only HTTP handler.
func (s Server) Handler() http.Handler {
	return s.routes()
}

func (s Server) status(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

func (s Server) connect(w http.ResponseWriter, r *http.Request) {
	if err := s.Ctrl.Connect(); err != nil {
		writeJSON(w, http.StatusInternalServerError, s.Ctrl.Snapshot())
		return
	}
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

func (s Server) disconnect(w http.ResponseWriter, r *http.Request) {
	if err := s.Ctrl.Disconnect(); err != nil {
		writeJSON(w, http.StatusInternalServerError, s.Ctrl.Snapshot())
		return
	}
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

type settingsBody struct {
	FullTunnel *bool `json:"fullTunnel"`
}

func (s Server) settings(w http.ResponseWriter, r *http.Request) {
	var body settingsBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		http.Error(w, "invalid json", http.StatusBadRequest)
		return
	}
	if body.FullTunnel != nil {
		s.Ctrl.SetFullTunnel(*body.FullTunnel)
	}
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func withLocalOnly(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host := r.Host
		if h, _, ok := splitHost(host); ok {
			host = h
		}
		if host != "127.0.0.1" && host != "localhost" && host != "::1" {
			http.Error(w, "pathline client binds to localhost only", http.StatusForbidden)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func splitHost(hostport string) (string, string, bool) {
	for i := len(hostport) - 1; i >= 0; i-- {
		if hostport[i] == ':' {
			return hostport[:i], hostport[i+1:], true
		}
	}
	return hostport, "", false
}
