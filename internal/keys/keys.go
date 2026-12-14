// Package keys generates WireGuard Curve25519 keypairs.
package keys

import (
	"crypto/rand"
	"encoding/base64"
	"fmt"

	"golang.org/x/crypto/curve25519"
)

// Pair is a WireGuard-compatible X25519 keypair, stored as standard base64.
type Pair struct {
	Private string
	Public  string
}

// Generate returns a clamped Curve25519 keypair suitable for WireGuard.
func Generate() (Pair, error) {
	var priv [32]byte
	if _, err := rand.Read(priv[:]); err != nil {
		return Pair{}, fmt.Errorf("generate private key: %w", err)
	}
	// WireGuard/X25519 clamping.
	priv[0] &= 248
	priv[31] &= 127
	priv[31] |= 64

	pub, err := curve25519.X25519(priv[:], curve25519.Basepoint)
	if err != nil {
		return Pair{}, fmt.Errorf("derive public key: %w", err)
	}
	return Pair{
		Private: base64.StdEncoding.EncodeToString(priv[:]),
		Public:  base64.StdEncoding.EncodeToString(pub),
	}, nil
}

// PublicFromPrivate derives the public key for a base64 private key.
func PublicFromPrivate(privateB64 string) (string, error) {
	raw, err := decode32(privateB64)
	if err != nil {
		return "", err
	}
	pub, err := curve25519.X25519(raw[:], curve25519.Basepoint)
	if err != nil {
		return "", fmt.Errorf("derive public key: %w", err)
	}
	return base64.StdEncoding.EncodeToString(pub), nil
}

func decode32(b64 string) ([32]byte, error) {
	var out [32]byte
	raw, err := base64.StdEncoding.DecodeString(b64)
	if err != nil {
		return out, fmt.Errorf("decode key: %w", err)
	}
	if len(raw) != 32 {
		return out, fmt.Errorf("key must be 32 bytes, got %d", len(raw))
	}
	copy(out[:], raw)
	return out, nil
}
