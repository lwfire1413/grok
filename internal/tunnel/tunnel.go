// Package tunnel brings a WireGuard interface up and down.
package tunnel

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/lwfire1413/grok/internal/control"
	"github.com/lwfire1413/grok/internal/wgconf"
)

// State is the client switch position.
type State string

const (
	StateDisconnected State = "disconnected"
	StateConnecting   State = "connecting"
	StateConnected    State = "connected"
	StateError        State = "error"
)

// Status is what the local UI polls.
type Status struct {
	State         State  `json:"state"`
	Demo          bool   `json:"demo"`
	FullTunnel    bool   `json:"fullTunnel"`
	KillSwitch    bool   `json:"killSwitch"`
	DeviceName    string `json:"deviceName"`
	TunnelAddress string `json:"tunnelAddress"`
	Endpoint      string `json:"endpoint"`
	ExitIP        string `json:"exitIP"`
	Message       string `json:"message"`
	Error         string `json:"error"`
}

// Runner applies or removes a wg-quick config.
type Runner interface {
	Up(confPath string) error
	Down(iface string) error
}

// Controller is the local client engine behind the power switch.
type Controller struct {
	mu      sync.Mutex
	profile *control.ClientProfile
	runner  Runner
	demo    bool
	confDir string
	status  Status
}

// NewController builds a client engine. demo never moves packets.
func NewController(profile *control.ClientProfile, runner Runner, demo bool, confDir string) *Controller {
	msg := "Traffic uses your own network."
	if demo {
		msg = "Demo mode. The switch is real; no packets are tunneled."
	}
	c := &Controller{
		profile: profile,
		runner:  runner,
		demo:    demo,
		confDir: confDir,
		status: Status{
			State:         StateDisconnected,
			Demo:          demo,
			FullTunnel:    profile.FullTunnel,
			KillSwitch:    profile.KillSwitch,
			DeviceName:    profile.Name,
			TunnelAddress: profile.Address,
			Endpoint:      profile.Endpoint,
			Message:       msg,
		},
	}
	return c
}

// Snapshot returns a copy of the current status.
func (c *Controller) Snapshot() Status {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.status
}

// Connect brings the tunnel up. Full-tunnel profiles route 0.0.0.0/0 and ::/0.
func (c *Controller) Connect() error {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.status.State = StateConnecting
	c.status.Error = ""
	c.status.Message = "Connecting…"

	if c.demo {
		c.status.State = StateConnected
		c.status.ExitIP = "203.0.113.5"
		c.status.Message = "Demo connected. Exit IP is documentation range 203.0.113.5 — not a real tunnel."
		return nil
	}

	path, err := c.writeConfLocked()
	if err != nil {
		return c.failLocked(err)
	}
	if err := c.runner.Up(path); err != nil {
		return c.failLocked(err)
	}
	c.status.State = StateConnected
	c.status.ExitIP = ""
	c.status.Message = "Connected. All listed AllowedIPs go through your VPS."
	return nil
}

// Disconnect tears the tunnel down.
func (c *Controller) Disconnect() error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.demo {
		c.status.State = StateDisconnected
		c.status.ExitIP = ""
		c.status.Message = "Demo mode. The switch is real; no packets are tunneled."
		c.status.Error = ""
		return nil
	}
	if err := c.runner.Down(wgconf.InterfaceName); err != nil {
		return c.failLocked(err)
	}
	c.status.State = StateDisconnected
	c.status.ExitIP = ""
	c.status.Error = ""
	c.status.Message = "Traffic uses your own network."
	return nil
}

// SetFullTunnel updates routing mode. It takes effect on the next Connect.
func (c *Controller) SetFullTunnel(on bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.profile.FullTunnel = on
	if on {
		c.profile.AllowedIPs = wgconf.FullTunnelAllowedIPs()
	} else {
		c.profile.AllowedIPs = wgconf.SplitTunnelAllowedIPs()
	}
	c.status.FullTunnel = on
}

func (c *Controller) writeConfLocked() (string, error) {
	if err := os.MkdirAll(c.confDir, 0o700); err != nil {
		return "", err
	}
	ini, err := wgconf.RenderClient(wgconf.ClientInput{
		PrivateKey:      c.profile.PrivateKey,
		Address:         c.profile.Address,
		DNS:             c.profile.DNS,
		ServerPublicKey: c.profile.ServerPublicKey,
		Endpoint:        c.profile.Endpoint,
		AllowedIPs:      c.profile.AllowedIPs,
	})
	if err != nil {
		return "", err
	}
	path := filepath.Join(c.confDir, wgconf.InterfaceName+".conf")
	if err := os.WriteFile(path, []byte(ini), 0o600); err != nil {
		return "", err
	}
	return path, nil
}

func (c *Controller) failLocked(err error) error {
	c.status.State = StateError
	c.status.Error = err.Error()
	c.status.Message = "Could not change tunnel state."
	return err
}

// WgQuickRunner shells out to wg-quick. Requires WireGuard installed and privilege.
type WgQuickRunner struct {
	Binary string
}

// Up implements Runner.
func (r WgQuickRunner) Up(confPath string) error {
	bin := r.Binary
	if bin == "" {
		bin = "wg-quick"
	}
	cmd := exec.Command(bin, "up", confPath)
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("%s up: %w: %s", bin, err, strings.TrimSpace(string(out)))
	}
	return nil
}

// Down implements Runner.
func (r WgQuickRunner) Down(iface string) error {
	bin := r.Binary
	if bin == "" {
		bin = "wg-quick"
	}
	cmd := exec.Command(bin, "down", iface)
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("%s down: %w: %s", bin, err, strings.TrimSpace(string(out)))
	}
	return nil
}

// FakeRunner records up/down for tests.
type FakeRunner struct {
	Ups   int
	Downs int
	Fail  bool
}

// Up implements Runner.
func (f *FakeRunner) Up(string) error {
	if f.Fail {
		return fmt.Errorf("fake up failed")
	}
	f.Ups++
	return nil
}

// Down implements Runner.
func (f *FakeRunner) Down(string) error {
	if f.Fail {
		return fmt.Errorf("fake down failed")
	}
	f.Downs++
	return nil
}

// WaitConnected is a small helper for tests.
func WaitConnected(c *Controller, d time.Duration) bool {
	deadline := time.Now().Add(d)
	for time.Now().Before(deadline) {
		if c.Snapshot().State == StateConnected {
			return true
		}
		time.Sleep(10 * time.Millisecond)
	}
	return false
}
