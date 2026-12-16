# server-browser

A Chrome that Claude and the owner share on the home server, started only when needed. Claude starts it, works in it and keeps it alive; the owner watches or takes over in the browser at the app's address (noVNC), for example to sign in. Everything stays behind Cloudflare Access.

A small controller (`app/ctl.py`, Python standard library) always runs behind Caddy. Xvfb, x11vnc, websockify and Chrome run only between a start and a stop:

| Request | What it does |
|---|---|
| `GET /` | Start page: Start, Stop, open the viewer |
| `GET /vnc.html?path=websockify&autoconnect=1&resize=remote` | The noVNC viewer |
| `GET /healthz` | `ok <version>`, whether or not Chrome runs |
| `GET /ctl/status` | `{"running", "viewers", "idle_stop_in", "hard_stop_in"}` (seconds) |
| `POST /ctl/start` | Starts Chrome (about 1 s), or counts as a keepalive if it runs |
| `POST /ctl/keepalive` | Pushes both stops back; `409` if Chrome is not running |
| `POST /ctl/stop` | Stops Chrome and the display |

Chrome stops by itself after `IDLE_MINUTES` (15) with no connected viewer and no start or keepalive, and at the latest `MAX_MINUTES` (60) after the last start or keepalive. The profile in `/profile` keeps sign-ins between runs.

## Port

3000 (the `PORT` variable overrides it). Caddy listens there and sends `/`, `/healthz` and `/ctl/*` to the controller on 127.0.0.1:8081, `/websockify` to websockify on 127.0.0.1:6081, and the rest to the noVNC files. x11vnc listens on 127.0.0.1:5900 only, with no password: Cloudflare Access is the lock.

## Volumes

- `/profile`: Chrome's profile (cookies, sign-ins, history). It is not backed up: signing in again is the restore. Treat it like a password store all the same.

## Dependencies

None inside the platform. Chrome needs outbound HTTPS (443) and HTTP (80) to browse.

## Memory

About 80 MB with Chrome stopped (20 MB anonymous). With Chrome on `about:blank` about 230 MB anonymous, with one article page about 300 MB anonymous plus about 100 MB page cache [local test, Podman, `--read-only --cap-drop=all --userns=auto`, 2026-12-16]. More tabs cost more. Set the stack's `memory` to `1536m`: room for a few tabs, and a runaway page is stopped by the limit instead of the host.

## Exceptions to the hardened runtime

- **Chrome runs with `--no-sandbox`.** Its own sandbox needs to create namespaces, which the container's dropped capabilities and `NoNewPrivileges` forbid (tested: "Zygote process exited prematurely ... (namespace sandbox)"). The container itself is the sandbox: read-only root, no capabilities, its own user namespace, its own Linux user. Set `CHROME_FLAGS` to drop the flag where namespaces are allowed.
- **`tini` is the entrypoint**, to reap the processes Chrome leaves behind; without it they stay as zombies.

## Secrets

None.

## CI

`.github/workflows/release.yml` calls the shared build in `ArachneDev/app-pipeline`: pull requests build, scan and run the contract test; a version tag such as `v1.0.0` also pushes the image to ghcr.io, and moves `:prod` after the owner approves the `production` deployment.

## Before the first commit

Install the gitleaks hook: `pip install pre-commit && pre-commit install`. Turn on GitHub push protection for the repo.

Keep `AGENTS.md`: it carries the container contract for you and your agents.
