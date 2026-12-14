package keys

import (
	"encoding/base64"
	"testing"
)

func TestGenerateDistinctKeypairs(t *testing.T) {
	a, err := Generate()
	if err != nil {
		t.Fatal(err)
	}
	b, err := Generate()
	if err != nil {
		t.Fatal(err)
	}
	if a.Private == b.Private || a.Public == b.Public {
		t.Fatal("generated identical key material")
	}
	if _, err := base64.StdEncoding.DecodeString(a.Private); err != nil {
		t.Fatal(err)
	}
	if _, err := base64.StdEncoding.DecodeString(a.Public); err != nil {
		t.Fatal(err)
	}
}

func TestPublicFromPrivateMatchesGenerate(t *testing.T) {
	pair, err := Generate()
	if err != nil {
		t.Fatal(err)
	}
	pub, err := PublicFromPrivate(pair.Private)
	if err != nil {
		t.Fatal(err)
	}
	if pub != pair.Public {
		t.Fatalf("derived public key %s, want %s", pub, pair.Public)
	}
}

func TestPublicFromPrivateRejectsBadInput(t *testing.T) {
	if _, err := PublicFromPrivate("not-base64"); err == nil {
		t.Fatal("expected error")
	}
	if _, err := PublicFromPrivate(base64.StdEncoding.EncodeToString([]byte("short"))); err == nil {
		t.Fatal("expected length error")
	}
}
