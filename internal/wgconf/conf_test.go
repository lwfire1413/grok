package wgconf

import (
	"strings"
	"testing"
)

func TestRenderServerIncludesPeersAndNAT(t *testing.T) {
	out, err := RenderServer(ServerInput{
		PrivateKey: "server-priv",
		Address:    DefaultServerAddr,
		ListenPort: 51820,
		Peers: []Peer{
			{Name: "laptop", PublicKey: "client-pub", AllowedIPs: "10.7.0.2/32"},
		},
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{
		"[Interface]",
		"PrivateKey = server-priv",
		"ListenPort = 51820",
		"MASQUERADE",
		"# laptop",
		"PublicKey = client-pub",
		"AllowedIPs = 10.7.0.2/32",
	} {
		if !strings.Contains(out, want) {
			t.Fatalf("missing %q in:\n%s", want, out)
		}
	}
}

func TestRenderClientFullTunnel(t *testing.T) {
	out, err := RenderClient(ClientInput{
		PrivateKey:      "client-priv",
		Address:         "10.7.0.2/32",
		ServerPublicKey: "server-pub",
		Endpoint:        "vpn.example.com:51820",
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{
		"Address = 10.7.0.2/32",
		"Endpoint = vpn.example.com:51820",
		"AllowedIPs = 0.0.0.0/0, ::/0",
		"PersistentKeepalive = 25",
	} {
		if !strings.Contains(out, want) {
			t.Fatalf("missing %q in:\n%s", want, out)
		}
	}
}

func TestRenderClientRejectsLocalhostEndpoint(t *testing.T) {
	_, err := RenderClient(ClientInput{
		PrivateKey:      "client-priv",
		Address:         "10.7.0.2/32",
		ServerPublicKey: "server-pub",
		Endpoint:        "127.0.0.1:51820",
	})
	if err == nil {
		t.Fatal("expected localhost endpoint to be rejected")
	}
}

func TestNextClientAddressSkipsUsed(t *testing.T) {
	got, err := NextClientAddress([]string{"10.7.0.2/32", "10.7.0.3/32"})
	if err != nil {
		t.Fatal(err)
	}
	if got != "10.7.0.4/32" {
		t.Fatalf("got %s", got)
	}
}

func TestValidateEndpoint(t *testing.T) {
	if err := ValidateEndpoint("203.0.113.10:51820"); err != nil {
		t.Fatal(err)
	}
	if err := ValidateEndpoint("not-a-host"); err == nil {
		t.Fatal("expected error")
	}
}
