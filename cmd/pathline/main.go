package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"

	"github.com/lwfire1413/grok/internal/clientui"
	"github.com/lwfire1413/grok/internal/control"
	"github.com/lwfire1413/grok/internal/tunnel"
	"github.com/lwfire1413/grok/internal/wgconf"
)

const version = "0.1.0"

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintf(os.Stderr, "pathline: %v\n", err)
		os.Exit(1)
	}
}

func run(args []string) error {
	if len(args) == 0 {
		usage()
		return fmt.Errorf("missing command")
	}
	switch args[0] {
	case "version", "-v", "--version":
		fmt.Println(version)
		return nil
	case "init-server":
		return cmdInitServer(args[1:])
	case "enroll":
		return cmdEnroll(args[1:])
	case "render-server":
		return cmdRenderServer(args[1:])
	case "client":
		return cmdClient(args[1:])
	case "connect":
		return cmdConnect(args[1:], true)
	case "disconnect":
		return cmdConnect(args[1:], false)
	case "status":
		return cmdStatus(args[1:])
	case "help", "-h", "--help":
		usage()
		return nil
	default:
		usage()
		return fmt.Errorf("unknown command %q", args[0])
	}
}

func usage() {
	fmt.Fprintf(os.Stderr, `Pathline %s — self-hosted WireGuard VPN

Commands:
  init-server     Create server keys on YOUR VPS (not this cloud agent)
  enroll          Add a device and write its client profile
  render-server   Write wg-quick config for the VPS data plane
  client          Open the local on/off switch UI (127.0.0.1 only)
  connect         Bring the tunnel up from the CLI
  disconnect      Tear the tunnel down
  status          Print local client status
  version         Print version

The VPN exit node must be a machine you control. Pathline will not use a
Cursor cloud agent VM as an exit, and it rejects localhost endpoints.
`, version)
}

func cmdInitServer(args []string) error {
	fs := flag.NewFlagSet("init-server", flag.ContinueOnError)
	endpoint := fs.String("endpoint", "", "public host:port of YOUR VPS, e.g. 203.0.113.10:51820")
	name := fs.String("name", "pathline", "server display name")
	out := fs.String("out", "pathline-server.json", "state file")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *endpoint == "" {
		return fmt.Errorf("--endpoint is required (your VPS host:port)")
	}
	state, err := control.InitServer(*name, *endpoint)
	if err != nil {
		return err
	}
	if err := control.SaveJSON(*out, state); err != nil {
		return err
	}
	fmt.Printf("Wrote %s\nPublicKey %s\nEnrollment token %s\n", *out, state.PublicKey, state.EnrollmentToken)
	fmt.Println("Keep the state file on the VPS. Next: pathline enroll --name <device>")
	return nil
}

func cmdEnroll(args []string) error {
	fs := flag.NewFlagSet("enroll", flag.ContinueOnError)
	name := fs.String("name", "", "device name")
	server := fs.String("server", "pathline-server.json", "server state file")
	outDir := fs.String("out-dir", ".", "directory for client profile and .conf")
	split := fs.Bool("split", false, "route only 10.7.0.0/24 instead of full tunnel")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *name == "" {
		return fmt.Errorf("--name is required")
	}
	state, err := control.LoadServer(*server)
	if err != nil {
		return err
	}
	profile, ini, err := control.EnrollDevice(state, *name, !*split)
	if err != nil {
		return err
	}
	if err := control.SaveJSON(*server, state); err != nil {
		return err
	}
	if err := os.MkdirAll(*outDir, 0o700); err != nil {
		return err
	}
	profilePath := filepath.Join(*outDir, "pathline-client-"+*name+".json")
	confPath := filepath.Join(*outDir, *name+".conf")
	if err := control.SaveJSON(profilePath, profile); err != nil {
		return err
	}
	if err := os.WriteFile(confPath, []byte(ini), 0o600); err != nil {
		return err
	}
	fmt.Printf("Enrolled %s as %s\n", *name, profile.Address)
	fmt.Printf("Client profile: %s\n", profilePath)
	fmt.Printf("WireGuard INI:  %s\n", confPath)
	fmt.Println("Copy the profile to the device, then run pathline render-server and reload WireGuard on the VPS.")
	return nil
}

func cmdRenderServer(args []string) error {
	fs := flag.NewFlagSet("render-server", flag.ContinueOnError)
	server := fs.String("server", "pathline-server.json", "server state file")
	out := fs.String("out", "pathline0.conf", "wg-quick config path")
	if err := fs.Parse(args); err != nil {
		return err
	}
	state, err := control.LoadServer(*server)
	if err != nil {
		return err
	}
	ini, err := control.RenderDataPlane(state)
	if err != nil {
		return err
	}
	if err := os.WriteFile(*out, []byte(ini), 0o600); err != nil {
		return err
	}
	fmt.Printf("Wrote %s for interface %s\n", *out, wgconf.InterfaceName)
	return nil
}

func cmdClient(args []string) error {
	fs := flag.NewFlagSet("client", flag.ContinueOnError)
	profilePath := fs.String("profile", "pathline-client.json", "client profile")
	listen := fs.String("listen", "127.0.0.1:8787", "local UI bind address")
	demo := fs.Bool("demo", false, "UI only; do not create a tunnel")
	confDir := fs.String("conf-dir", ".", "directory for generated wg-quick config")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if err := checkLocalListen(*listen); err != nil {
		return err
	}
	profile, err := loadOrDemoProfile(*profilePath, *demo)
	if err != nil {
		return err
	}
	var runner tunnel.Runner = tunnel.WgQuickRunner{}
	ctrl := tunnel.NewController(profile, runner, *demo, *confDir)
	srv := &http.Server{
		Addr:    *listen,
		Handler: (&clientui.Server{Ctrl: ctrl, UI: clientui.UI()}).Handler(),
	}
	fmt.Printf("Pathline client on http://%s\n", *listen)
	if *demo {
		fmt.Println("Demo mode: flipping the switch does not move packets.")
	}
	return srv.ListenAndServe()
}

func cmdConnect(args []string, up bool) error {
	fs := flag.NewFlagSet("connect", flag.ContinueOnError)
	profilePath := fs.String("profile", "pathline-client.json", "client profile")
	confDir := fs.String("conf-dir", ".", "directory for generated wg-quick config")
	demo := fs.Bool("demo", false, "do not call wg-quick")
	if err := fs.Parse(args); err != nil {
		return err
	}
	profile, err := loadOrDemoProfile(*profilePath, *demo)
	if err != nil {
		return err
	}
	ctrl := tunnel.NewController(profile, tunnel.WgQuickRunner{}, *demo, *confDir)
	if up {
		if err := ctrl.Connect(); err != nil {
			return err
		}
	} else {
		if err := ctrl.Disconnect(); err != nil {
			return err
		}
	}
	return printStatus(ctrl.Snapshot())
}

func cmdStatus(args []string) error {
	fs := flag.NewFlagSet("status", flag.ContinueOnError)
	profilePath := fs.String("profile", "pathline-client.json", "client profile")
	demo := fs.Bool("demo", false, "report demo controller")
	if err := fs.Parse(args); err != nil {
		return err
	}
	profile, err := loadOrDemoProfile(*profilePath, *demo)
	if err != nil {
		return err
	}
	ctrl := tunnel.NewController(profile, tunnel.WgQuickRunner{}, *demo, ".")
	return printStatus(ctrl.Snapshot())
}

func loadOrDemoProfile(path string, demo bool) (*control.ClientProfile, error) {
	if demo {
		if _, err := os.Stat(path); err != nil {
			return &control.ClientProfile{
				Name:            "demo-device",
				PrivateKey:      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
				Address:         "10.7.0.2/32",
				DNS:             wgconf.DefaultDNS,
				ServerPublicKey: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=",
				Endpoint:        "vpn.example.com:51820",
				AllowedIPs:      wgconf.FullTunnelAllowedIPs(),
				FullTunnel:      true,
			}, nil
		}
	}
	return control.LoadClient(path)
}

func checkLocalListen(addr string) error {
	host, _, err := net.SplitHostPort(addr)
	if err != nil {
		return fmt.Errorf("listen address: %w", err)
	}
	if host != "127.0.0.1" && host != "localhost" && host != "::1" {
		return fmt.Errorf("client UI must bind to localhost, got %s", host)
	}
	return nil
}

func printStatus(st tunnel.Status) error {
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	return enc.Encode(st)
}
