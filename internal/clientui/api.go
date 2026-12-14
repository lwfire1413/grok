package clientui

import (
	"crypto/rand"
	"crypto/subtle"
	"embed"
	"encoding/hex"
	"encoding/json"
	"io/fs"
	"net"
	"net/http"
	"net/url"
	"strings"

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
	Ctrl  *tunnel.Controller
	UI    fs.FS
	Token string
}

// Handler returns the local-only HTTP handler.
// Mutating routes require X-Pathline-Token so a website cannot POST the switch.
func (s *Server) Handler() http.Handler {
	if s.Token == "" {
		s.Token = newToken()
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v1/status", s.status)
	mux.HandleFunc("GET /api/v1/session", s.session)
	mux.HandleFunc("POST /api/v1/connect", s.connect)
	mux.HandleFunc("POST /api/v1/disconnect", s.disconnect)
	mux.HandleFunc("POST /api/v1/settings", s.settings)
	if s.UI != nil {
		mux.Handle("GET /", http.FileServer(http.FS(s.UI)))
	}
	return withLocalOnly(mux)
}

func (s *Server) session(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]string{"token": s.Token})
}

func (s *Server) status(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

func (s *Server) connect(w http.ResponseWriter, r *http.Request) {
	if !s.allowMutation(w, r) {
		return
	}
	if err := s.Ctrl.Connect(); err != nil {
		writeJSON(w, http.StatusInternalServerError, s.Ctrl.Snapshot())
		return
	}
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

func (s *Server) disconnect(w http.ResponseWriter, r *http.Request) {
	if !s.allowMutation(w, r) {
		return
	}
	if err := s.Ctrl.Disconnect(); err != nil {
		writeJSON(w, http.StatusInternalServerError, s.Ctrl.Snapshot())
		return
	}
	writeJSON(w, http.StatusOK, s.Ctrl.Snapshot())
}

type settingsBody struct {
	FullTunnel *bool `json:"fullTunnel"`
}

func (s *Server) settings(w http.ResponseWriter, r *http.Request) {
	if !s.allowMutation(w, r) {
		return
	}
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

func (s *Server) allowMutation(w http.ResponseWriter, r *http.Request) bool {
	switch r.Header.Get("Sec-Fetch-Site") {
	case "", "same-origin", "none":
	default:
		http.Error(w, "cross-site request rejected", http.StatusForbidden)
		return false
	}
	if !localRequestSource(r) {
		http.Error(w, "cross-site request rejected", http.StatusForbidden)
		return false
	}
	got := r.Header.Get("X-Pathline-Token")
	if s.Token == "" || len(got) != len(s.Token) || subtle.ConstantTimeCompare([]byte(got), []byte(s.Token)) != 1 {
		http.Error(w, "missing or invalid token", http.StatusForbidden)
		return false
	}
	return true
}

func localRequestSource(r *http.Request) bool {
	if origin := r.Header.Get("Origin"); origin != "" && !localURL(origin) {
		return false
	}
	if ref := r.Header.Get("Referer"); ref != "" && !localURL(ref) {
		return false
	}
	return true
}

func localURL(raw string) bool {
	u, err := url.Parse(raw)
	if err != nil || u.Host == "" {
		return false
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return false
	}
	return isLoopbackHost(u.Hostname())
}

func withLocalOnly(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host := r.Host
		if h, _, err := net.SplitHostPort(host); err == nil {
			host = h
		}
		if !isLoopbackHost(host) {
			http.Error(w, "pathline client binds to localhost only", http.StatusForbidden)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func isLoopbackHost(host string) bool {
	host = strings.Trim(host, "[]")
	return host == "127.0.0.1" || host == "localhost" || host == "::1"
}

func newToken() string {
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		panic(err)
	}
	return hex.EncodeToString(buf)
}
