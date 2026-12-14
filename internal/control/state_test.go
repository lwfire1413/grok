package control

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestInitServerAndEnroll(t *testing.T) {
	state, err := InitServer("edge-1", "vpn.example.com:51820")
	if err != nil {
		t.Fatal(err)
	}
	if state.EnrollmentToken == "" || state.PublicKey == "" {
		t.Fatal("expected keys and enrollment token")
	}
	profile, ini, err := EnrollDevice(state, "laptop", true)
	if err != nil {
		t.Fatal(err)
	}
	if profile.Address != "10.7.0.2/32" {
		t.Fatalf("address %s", profile.Address)
	}
	if !profile.FullTunnel || !strings.Contains(ini, "0.0.0.0/0") {
		t.Fatal("expected full tunnel")
	}
	if _, _, err := EnrollDevice(state, "laptop", true); err == nil {
		t.Fatal("duplicate device should fail")
	}
	second, _, err := EnrollDevice(state, "phone", false)
	if err != nil {
		t.Fatal(err)
	}
	if second.Address != "10.7.0.3/32" {
		t.Fatalf("second address %s", second.Address)
	}
	wg, err := RenderDataPlane(state)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(wg, state.Peers[1].PublicKey) {
		t.Fatal("server config missing second peer")
	}
}

func TestInitServerRejectsLocalhost(t *testing.T) {
	if _, err := InitServer("x", "localhost:51820"); err == nil {
		t.Fatal("expected error")
	}
}

func TestSaveAndLoadRoundTrip(t *testing.T) {
	dir := t.TempDir()
	state, err := InitServer("edge-1", "203.0.113.10:51820")
	if err != nil {
		t.Fatal(err)
	}
	serverPath := filepath.Join(dir, "server.json")
	if err := SaveJSON(serverPath, state); err != nil {
		t.Fatal(err)
	}
	loaded, err := LoadServer(serverPath)
	if err != nil {
		t.Fatal(err)
	}
	if loaded.PublicKey != state.PublicKey {
		t.Fatal("public key mismatch")
	}
	profile, _, err := EnrollDevice(loaded, "dev", true)
	if err != nil {
		t.Fatal(err)
	}
	clientPath := filepath.Join(dir, "client.json")
	if err := SaveJSON(clientPath, profile); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(clientPath)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Fatalf("permissions %v", info.Mode().Perm())
	}
	got, err := LoadClient(clientPath)
	if err != nil {
		t.Fatal(err)
	}
	if got.Name != "dev" {
		t.Fatalf("name %s", got.Name)
	}
}
