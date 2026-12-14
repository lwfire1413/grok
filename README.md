# Pathline

Self-hosted WireGuard VPN with a local on/off switch. You run the server on a
Linux VPS you control. This repository is the product; it is not an exit node.

## Product scope (v0.1)

| 项目 | 范围 |
| --- | --- |
| Protocol | WireGuard (Curve25519, ChaCha20-Poly1305). Pathline does not invent a crypto protocol. |
| Server | Your Linux VPS. Control plane: `pathline init-server` / `enroll` / `render-server`. Data plane: `deploy/` Docker or native `wg-quick`. |
| Client | Local switch UI on `127.0.0.1:8787`, plus CLI `connect` / `disconnect`. Default routing is full tunnel (`0.0.0.0/0`, `::/0`). |
| Other OS | Export `{device}.conf` into the official WireGuard app. |
| Out of scope | Using a Cursor cloud agent as the VPN exit, residential-IP laundering, obfuscation/anti-censorship, accounts/billing, multi-tenant SaaS. |

Endpoints must be `host:port` of **your** server. Loopback is rejected so a
developer VM cannot silently become the exit.

## Quick start (your VPS)

```bash
go build -o pathline ./cmd/pathline

# On the VPS, using that machine's public address:
./pathline init-server --endpoint YOUR_VPS_IP:51820
./pathline enroll --name laptop
./pathline render-server --out deploy/pathline0.conf
```

Open UDP `51820` on the VPS, then:

```bash
cd deploy
docker compose up -d --build
```

Copy `pathline-client-laptop.json` to your laptop (not the INI private key into chat).

```bash
./pathline client --profile pathline-client-laptop.json
```

Open http://127.0.0.1:8787 and flip the switch. WireGuard must be installed;
`connect` shells out to `wg-quick` and needs privilege. The page loads a
per-process token and sends it on connect, disconnect, and settings so
another website cannot flip the switch.

### Demo UI (no tunnel)

```bash
./pathline client --demo
```

Demo mode is for the switch UX only. It does not forward packets and it shows
documentation IP `203.0.113.5`, not a real exit.

## Layout

```
cmd/pathline          CLI
internal/keys         WireGuard keypairs
internal/wgconf       INI rendering
internal/control      server state, enroll
internal/tunnel       connect / disconnect
internal/clientui     local UI + API
deploy/               VPS data plane
```

## Tests

```bash
go test ./...
```
