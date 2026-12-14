package tunnel

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/lwfire1413/grok/internal/control"
	"github.com/lwfire1413/grok/internal/wgconf"
)

func testProfile() *control.ClientProfile {
	return &control.ClientProfile{
		Name:            "laptop",
		PrivateKey:      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
		Address:         "10.7.0.2/32",
		DNS:             "1.1.1.1",
		ServerPublicKey: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=",
		Endpoint:        "vpn.example.com:51820",
		AllowedIPs:      wgconf.FullTunnelAllowedIPs(),
		FullTunnel:      true,
	}
}

func TestDemoSwitchDoesNotCallRunner(t *testing.T) {
	fake := &FakeRunner{}
	c := NewController(testProfile(), fake, true, t.TempDir())
	if err := c.Connect(); err != nil {
		t.Fatal(err)
	}
	st := c.Snapshot()
	if st.State != StateConnected {
		t.Fatalf("state %s", st.State)
	}
	if st.ExitIP != "203.0.113.5" {
		t.Fatalf("exit IP %s", st.ExitIP)
	}
	if !strings.Contains(st.Message, "Demo") {
		t.Fatalf("message %s", st.Message)
	}
	if err := c.Disconnect(); err != nil {
		t.Fatal(err)
	}
	if fake.Ups != 0 || fake.Downs != 0 {
		t.Fatalf("demo must not call wg-quick: %+v", fake)
	}
	if c.Snapshot().State != StateDisconnected {
		t.Fatal("expected disconnected")
	}
}

func TestRealConnectWritesConfigAndCallsRunner(t *testing.T) {
	fake := &FakeRunner{}
	dir := t.TempDir()
	c := NewController(testProfile(), fake, false, dir)
	if err := c.Connect(); err != nil {
		t.Fatal(err)
	}
	if fake.Ups != 1 {
		t.Fatalf("ups %d", fake.Ups)
	}
	raw, err := os.ReadFile(filepath.Join(dir, wgconf.InterfaceName+".conf"))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), "AllowedIPs = 0.0.0.0/0, ::/0") {
		t.Fatalf("config:\n%s", raw)
	}
	c.SetFullTunnel(false)
	if err := c.Disconnect(); err != nil {
		t.Fatal(err)
	}
	if fake.Downs != 1 {
		t.Fatalf("downs %d", fake.Downs)
	}
	if err := c.Connect(); err != nil {
		t.Fatal(err)
	}
	raw, err = os.ReadFile(filepath.Join(dir, wgconf.InterfaceName+".conf"))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), wgconf.DefaultNetwork) {
		t.Fatalf("split tunnel config:\n%s", raw)
	}
}

func TestConnectSurfacesRunnerError(t *testing.T) {
	fake := &FakeRunner{Fail: true}
	c := NewController(testProfile(), fake, false, t.TempDir())
	if err := c.Connect(); err == nil {
		t.Fatal("expected error")
	}
	if c.Snapshot().State != StateError {
		t.Fatalf("state %s", c.Snapshot().State)
	}
}
