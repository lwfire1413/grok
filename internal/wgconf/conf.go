// Package wgconf renders WireGuard INI configs for Pathline servers and clients.
package wgconf

import (
	"fmt"
	"net"
	"strings"
)

const (
	DefaultNetwork    = "10.7.0.0/24"
	DefaultServerAddr = "10.7.0.1/24"
	DefaultListenPort = 51820
	DefaultDNS        = "1.1.1.1"
	InterfaceName     = "pathline0"
)

// ServerInput is the data plane config for the operator's VPS.
type ServerInput struct {
	PrivateKey string
	Address    string
	ListenPort int
	Peers      []Peer
}

// ClientInput is the config installed on a user device.
type ClientInput struct {
	PrivateKey          string
	Address             string
	DNS                 string
	ServerPublicKey     string
	Endpoint            string
	AllowedIPs          []string
	PersistentKeepalive int
}

// Peer is a single enrolled device on the server.
type Peer struct {
	Name       string
	PublicKey  string
	AllowedIPs string
}

// FullTunnelAllowedIPs routes all IPv4 and IPv6 through the VPN.
func FullTunnelAllowedIPs() []string {
	return []string{"0.0.0.0/0", "::/0"}
}

// SplitTunnelAllowedIPs only routes the Pathline overlay.
func SplitTunnelAllowedIPs() []string {
	return []string{DefaultNetwork}
}

// RenderServer writes a wg-quick compatible server config.
func RenderServer(in ServerInput) (string, error) {
	if in.PrivateKey == "" {
		return "", fmt.Errorf("server private key is required")
	}
	if in.Address == "" {
		in.Address = DefaultServerAddr
	}
	if in.ListenPort == 0 {
		in.ListenPort = DefaultListenPort
	}
	var b strings.Builder
	fmt.Fprintf(&b, "[Interface]\n")
	fmt.Fprintf(&b, "Address = %s\n", in.Address)
	fmt.Fprintf(&b, "ListenPort = %d\n", in.ListenPort)
	fmt.Fprintf(&b, "PrivateKey = %s\n", in.PrivateKey)
	fmt.Fprintf(&b, "PostUp = iptables -t nat -A POSTROUTING -s 10.7.0.0/24 -j MASQUERADE; iptables -A FORWARD -i %s -j ACCEPT; iptables -A FORWARD -o %s -j ACCEPT\n", InterfaceName, InterfaceName)
	fmt.Fprintf(&b, "PostDown = iptables -t nat -D POSTROUTING -s 10.7.0.0/24 -j MASQUERADE; iptables -D FORWARD -i %s -j ACCEPT; iptables -D FORWARD -o %s -j ACCEPT\n", InterfaceName, InterfaceName)
	for _, p := range in.Peers {
		if p.PublicKey == "" || p.AllowedIPs == "" {
			return "", fmt.Errorf("peer %q is missing public key or allowed IPs", p.Name)
		}
		fmt.Fprintf(&b, "\n[Peer]\n")
		if p.Name != "" {
			fmt.Fprintf(&b, "# %s\n", p.Name)
		}
		fmt.Fprintf(&b, "PublicKey = %s\n", p.PublicKey)
		fmt.Fprintf(&b, "AllowedIPs = %s\n", p.AllowedIPs)
	}
	return b.String(), nil
}

// RenderClient writes a wg-quick compatible client config.
func RenderClient(in ClientInput) (string, error) {
	if in.PrivateKey == "" || in.ServerPublicKey == "" {
		return "", fmt.Errorf("client private key and server public key are required")
	}
	if in.Address == "" {
		return "", fmt.Errorf("client address is required")
	}
	if in.Endpoint == "" {
		return "", fmt.Errorf("server endpoint is required")
	}
	if err := ValidateEndpoint(in.Endpoint); err != nil {
		return "", err
	}
	if len(in.AllowedIPs) == 0 {
		in.AllowedIPs = FullTunnelAllowedIPs()
	}
	if in.PersistentKeepalive == 0 {
		in.PersistentKeepalive = 25
	}
	dns := in.DNS
	if dns == "" {
		dns = DefaultDNS
	}
	var b strings.Builder
	fmt.Fprintf(&b, "[Interface]\n")
	fmt.Fprintf(&b, "Address = %s\n", in.Address)
	fmt.Fprintf(&b, "PrivateKey = %s\n", in.PrivateKey)
	fmt.Fprintf(&b, "DNS = %s\n", dns)
	fmt.Fprintf(&b, "\n[Peer]\n")
	fmt.Fprintf(&b, "PublicKey = %s\n", in.ServerPublicKey)
	fmt.Fprintf(&b, "Endpoint = %s\n", in.Endpoint)
	fmt.Fprintf(&b, "AllowedIPs = %s\n", strings.Join(in.AllowedIPs, ", "))
	fmt.Fprintf(&b, "PersistentKeepalive = %d\n", in.PersistentKeepalive)
	return b.String(), nil
}

// ValidateEndpoint requires host:port, rejecting empty or Pathline-dev placeholders
// that would accidentally target an agent VM.
func ValidateEndpoint(endpoint string) error {
	host, port, err := net.SplitHostPort(endpoint)
	if err != nil {
		return fmt.Errorf("endpoint %q must be host:port", endpoint)
	}
	if host == "" || port == "" {
		return fmt.Errorf("endpoint %q is missing host or port", endpoint)
	}
	if host == "127.0.0.1" || host == "localhost" || host == "::1" {
		return fmt.Errorf("endpoint must be your own public VPN server, not localhost")
	}
	return nil
}

// NextClientAddress allocates the next /32 in 10.7.0.0/24 after used addresses.
func NextClientAddress(used []string) (string, error) {
	taken := map[string]struct{}{"10.7.0.0": {}, "10.7.0.1": {}, "10.7.0.255": {}}
	for _, addr := range used {
		ip, _, err := net.ParseCIDR(addr)
		if err != nil {
			ip = net.ParseIP(strings.TrimSpace(addr))
			if ip == nil {
				return "", fmt.Errorf("parse used address %q: %w", addr, err)
			}
		}
		taken[ip.String()] = struct{}{}
	}
	for i := 2; i < 255; i++ {
		candidate := fmt.Sprintf("10.7.0.%d", i)
		if _, ok := taken[candidate]; !ok {
			return candidate + "/32", nil
		}
	}
	return "", fmt.Errorf("no free addresses left in %s", DefaultNetwork)
}
