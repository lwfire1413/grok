package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestInitEnrollRender(t *testing.T) {
	dir := t.TempDir()
	cwd, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Chdir(dir); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Chdir(cwd) })

	if err := run([]string{"init-server", "--endpoint", "203.0.113.10:51820", "--name", "edge"}); err != nil {
		t.Fatal(err)
	}
	if err := run([]string{"enroll", "--name", "laptop"}); err != nil {
		t.Fatal(err)
	}
	if err := run([]string{"render-server", "--out", "pathline0.conf"}); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile("pathline0.conf")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), "ListenPort = 51820") {
		t.Fatalf("server conf:\n%s", raw)
	}
	matches, err := filepath.Glob("pathline-client-laptop.json")
	if err != nil || len(matches) != 1 {
		t.Fatalf("profile glob: %v %v", matches, err)
	}
}

func TestInitServerRequiresEndpoint(t *testing.T) {
	if err := run([]string{"init-server"}); err == nil {
		t.Fatal("expected error")
	}
}

func TestClientRejectsNonLocalListen(t *testing.T) {
	if err := checkLocalListen("0.0.0.0:8787"); err == nil {
		t.Fatal("expected error")
	}
}

func TestVersion(t *testing.T) {
	if err := run([]string{"version"}); err != nil {
		t.Fatal(err)
	}
}
