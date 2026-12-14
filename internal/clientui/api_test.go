package clientui

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/lwfire1413/grok/internal/control"
	"github.com/lwfire1413/grok/internal/tunnel"
	"github.com/lwfire1413/grok/internal/wgconf"
)

func TestConnectDisconnectAPI(t *testing.T) {
	profile := &control.ClientProfile{
		Name:            "laptop",
		PrivateKey:      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
		Address:         "10.7.0.2/32",
		DNS:             "1.1.1.1",
		ServerPublicKey: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=",
		Endpoint:        "vpn.example.com:51820",
		AllowedIPs:      wgconf.FullTunnelAllowedIPs(),
		FullTunnel:      true,
	}
	ctrl := tunnel.NewController(profile, &tunnel.FakeRunner{}, true, t.TempDir())
	srv := httptest.NewServer(Server{Ctrl: ctrl}.Handler())
	defer srv.Close()

	req, err := http.NewRequest(http.MethodPost, srv.URL+"/api/v1/connect", nil)
	if err != nil {
		t.Fatal(err)
	}
	req.Host = "127.0.0.1:8787"
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("status %d", resp.StatusCode)
	}
	var st tunnel.Status
	if err := json.NewDecoder(resp.Body).Decode(&st); err != nil {
		t.Fatal(err)
	}
	if st.State != tunnel.StateConnected {
		t.Fatalf("state %s", st.State)
	}

	req, err = http.NewRequest(http.MethodPost, srv.URL+"/api/v1/settings", strings.NewReader(`{"fullTunnel":false}`))
	if err != nil {
		t.Fatal(err)
	}
	req.Host = "127.0.0.1:8787"
	req.Header.Set("Content-Type", "application/json")
	resp, err = http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
}

func TestServesIndex(t *testing.T) {
	profile := &control.ClientProfile{
		Name:            "laptop",
		PrivateKey:      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
		Address:         "10.7.0.2/32",
		ServerPublicKey: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=",
		Endpoint:        "vpn.example.com:51820",
		AllowedIPs:      wgconf.FullTunnelAllowedIPs(),
		FullTunnel:      true,
	}
	ctrl := tunnel.NewController(profile, &tunnel.FakeRunner{}, true, t.TempDir())
	h := Server{Ctrl: ctrl, UI: UI()}.Handler()
	req := httptest.NewRequest(http.MethodGet, "/", nil)
	req.Host = "127.0.0.1:8787"
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("code %d body %s", rec.Code, rec.Body.String())
	}
	if !strings.Contains(rec.Body.String(), "Pathline") {
		t.Fatalf("body %s", rec.Body.String())
	}
}

func TestRejectsNonLocalHost(t *testing.T) {
	profile := &control.ClientProfile{
		Name:            "laptop",
		PrivateKey:      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
		Address:         "10.7.0.2/32",
		ServerPublicKey: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=",
		Endpoint:        "vpn.example.com:51820",
		AllowedIPs:      wgconf.FullTunnelAllowedIPs(),
		FullTunnel:      true,
	}
	ctrl := tunnel.NewController(profile, &tunnel.FakeRunner{}, true, t.TempDir())
	h := Server{Ctrl: ctrl}.Handler()
	req := httptest.NewRequest(http.MethodGet, "/api/v1/status", nil)
	req.Host = "example.com"
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("code %d body %s", rec.Code, rec.Body.String())
	}
	_ = io.Discard
}
