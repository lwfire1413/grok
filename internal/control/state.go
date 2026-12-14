package control

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"github.com/lwfire1413/grok/internal/keys"
	"github.com/lwfire1413/grok/internal/wgconf"
)

const currentVersion = 1

// ServerState is the operator-side source of truth. It never belongs on this
// development VM as a live exit node; deploy it on a VPS you control.
type ServerState struct {
	Version         int    `json:"version"`
	Name            string `json:"name"`
	Endpoint        string `json:"endpoint"`
	ListenPort      int    `json:"listenPort"`
	Address         string `json:"address"`
	PrivateKey      string `json:"privateKey"`
	PublicKey       string `json:"publicKey"`
	DNS             string `json:"dns"`
	EnrollmentToken string `json:"enrollmentToken"`
	Peers           []Peer `json:"peers"`
	CreatedAt       string `json:"createdAt"`
}

// Peer is one enrolled client device.
type Peer struct {
	Name      string `json:"name"`
	PublicKey string `json:"publicKey"`
	Address   string `json:"address"`
	CreatedAt string `json:"createdAt"`
}

// ClientProfile is copied to a user device. It is enough to bring the tunnel up.
type ClientProfile struct {
	Version         int      `json:"version"`
	Name            string   `json:"name"`
	PrivateKey      string   `json:"privateKey"`
	Address         string   `json:"address"`
	DNS             string   `json:"dns"`
	ServerPublicKey string   `json:"serverPublicKey"`
	Endpoint        string   `json:"endpoint"`
	AllowedIPs      []string `json:"allowedIPs"`
	FullTunnel      bool     `json:"fullTunnel"`
	KillSwitch      bool     `json:"killSwitch"`
}

// InitServer creates a new server state for the operator's VPS.
func InitServer(name, endpoint string) (*ServerState, error) {
	if name == "" {
		name = "pathline"
	}
	if err := wgconf.ValidateEndpoint(endpoint); err != nil {
		return nil, err
	}
	pair, err := keys.Generate()
	if err != nil {
		return nil, err
	}
	token, err := randomHex(16)
	if err != nil {
		return nil, err
	}
	return &ServerState{
		Version:         currentVersion,
		Name:            name,
		Endpoint:        endpoint,
		ListenPort:      wgconf.DefaultListenPort,
		Address:         wgconf.DefaultServerAddr,
		PrivateKey:      pair.Private,
		PublicKey:       pair.Public,
		DNS:             wgconf.DefaultDNS,
		EnrollmentToken: token,
		Peers:           []Peer{},
		CreatedAt:       time.Now().UTC().Format(time.RFC3339),
	}, nil
}

// EnrollDevice adds a named peer and returns a client profile plus wg-quick INI.
func EnrollDevice(state *ServerState, deviceName string, fullTunnel bool) (*ClientProfile, string, error) {
	if deviceName == "" {
		return nil, "", fmt.Errorf("device name is required")
	}
	for _, p := range state.Peers {
		if p.Name == deviceName {
			return nil, "", fmt.Errorf("device %q is already enrolled", deviceName)
		}
	}
	used := make([]string, 0, len(state.Peers))
	for _, p := range state.Peers {
		used = append(used, p.Address)
	}
	addr, err := wgconf.NextClientAddress(used)
	if err != nil {
		return nil, "", err
	}
	pair, err := keys.Generate()
	if err != nil {
		return nil, "", err
	}
	allowed := wgconf.FullTunnelAllowedIPs()
	if !fullTunnel {
		allowed = wgconf.SplitTunnelAllowedIPs()
	}
	peer := Peer{
		Name:      deviceName,
		PublicKey: pair.Public,
		Address:   addr,
		CreatedAt: time.Now().UTC().Format(time.RFC3339),
	}
	state.Peers = append(state.Peers, peer)
	profile := &ClientProfile{
		Version:         currentVersion,
		Name:            deviceName,
		PrivateKey:      pair.Private,
		Address:         addr,
		DNS:             state.DNS,
		ServerPublicKey: state.PublicKey,
		Endpoint:        state.Endpoint,
		AllowedIPs:      allowed,
		FullTunnel:      fullTunnel,
		KillSwitch:      false,
	}
	ini, err := wgconf.RenderClient(wgconf.ClientInput{
		PrivateKey:      profile.PrivateKey,
		Address:         profile.Address,
		DNS:             profile.DNS,
		ServerPublicKey: profile.ServerPublicKey,
		Endpoint:        profile.Endpoint,
		AllowedIPs:      profile.AllowedIPs,
	})
	if err != nil {
		return nil, "", err
	}
	return profile, ini, nil
}

// RenderDataPlane returns the server wg-quick config for the current peer list.
func RenderDataPlane(state *ServerState) (string, error) {
	peers := make([]wgconf.Peer, 0, len(state.Peers))
	for _, p := range state.Peers {
		peers = append(peers, wgconf.Peer{
			Name:       p.Name,
			PublicKey:  p.PublicKey,
			AllowedIPs: p.Address,
		})
	}
	return wgconf.RenderServer(wgconf.ServerInput{
		PrivateKey: state.PrivateKey,
		Address:    state.Address,
		ListenPort: state.ListenPort,
		Peers:      peers,
	})
}

// SaveJSON writes v with 0600 permissions.
func SaveJSON(path string, v any) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil && filepath.Dir(path) != "." {
		return err
	}
	raw, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	raw = append(raw, '\n')
	return os.WriteFile(path, raw, 0o600)
}

// LoadServer reads operator state from disk.
func LoadServer(path string) (*ServerState, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var s ServerState
	if err := json.Unmarshal(raw, &s); err != nil {
		return nil, err
	}
	if s.PrivateKey == "" || s.Endpoint == "" {
		return nil, fmt.Errorf("server state %s is incomplete", path)
	}
	return &s, nil
}

// LoadClient reads a device profile from disk.
func LoadClient(path string) (*ClientProfile, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var c ClientProfile
	if err := json.Unmarshal(raw, &c); err != nil {
		return nil, err
	}
	if c.PrivateKey == "" || c.Endpoint == "" {
		return nil, fmt.Errorf("client profile %s is incomplete", path)
	}
	if err := wgconf.ValidateEndpoint(c.Endpoint); err != nil {
		return nil, err
	}
	return &c, nil
}

func randomHex(n int) (string, error) {
	buf := make([]byte, n)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return hex.EncodeToString(buf), nil
}
