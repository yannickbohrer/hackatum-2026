# Deploy

Faultline runs as one Python process (`faultline web --serve`): the page from the committed `web/dist`, plus the API that clones repos, analyses them and asks the LLM. No Node, Docker or database on the server.

## Container

A Proxmox VM or LXC container with **Debian 13 or Ubuntu 24.04** (Python 3.12 or newer), behind the existing HAProxy.

- 4 vCPU, 8 GB RAM, 40 GB disk is a comfortable start (an estimate: the three repos' clones are about 2 GB, results grow with each run and timeline).
- Outbound HTTPS to GitHub and to the LLM endpoint.
- Port 8724 reachable from the HAProxy host only (container firewall).

## Install

The repo is private, so the container gets its own read-only **deploy key** (your personal SSH key stays on your machine). On the container, as root:

```sh
apt-get update && apt-get install -y git openssh-client
useradd --system --home-dir /var/lib/faultline --create-home --shell /usr/sbin/nologin faultline
install -d -m 700 -o faultline -g faultline /var/lib/faultline/.ssh
runuser -u faultline -- ssh-keygen -t ed25519 -N "" -C faultline-deploy -f /var/lib/faultline/.ssh/id_ed25519
cat /var/lib/faultline/.ssh/id_ed25519.pub
```

Add that public key on GitHub: repo → Settings → Deploy keys → Add deploy key (leave "Allow write access" off). Then:

```sh
runuser -u faultline -- ssh -o StrictHostKeyChecking=accept-new -T git@github.com   # "successfully authenticated"
runuser -u faultline -- git clone git@github.com:yannickbohrer/hackatum-2026.git /tmp/faultline
REPO_URL=git@github.com:yannickbohrer/hackatum-2026.git bash /tmp/faultline/deploy/install.sh
```

The script ends with `local check: HTTP 200`. Updates pull over the same key.

Then put the LLM key into `/etc/faultline/env` (`LLM_API_KEY=...` or `GEMINI_API_KEY=...`) and run `systemctl restart faultline`. Without a key, judgments are placeholders.

| Where | What |
|---|---|
| `/opt/faultline` | checkout, `.venv`, `out/` (runs, timelines) |
| `/var/lib/faultline/cache` | clones and LLM cache (`FAULTLINE_CACHE`) |
| `/etc/faultline/env` | LLM key |
| `journalctl -u faultline` | logs |

## HAProxy

Add `deploy/haproxy.cfg` to the existing config (host name, container address, password hash). The API has no login of its own, so the whole site sits behind HTTP basic auth: without it anyone could clone repos, spend LLM credit or delete runs. Keep `timeout server` long: an analysis answers only when it is done.

## Update

```sh
bash /opt/faultline/deploy/install.sh
```

Pulls `main`, updates the dependencies and restarts the service. Runs and clones stay.

## First data

The page starts on the Repositories list. Add Artemis, Nextcloud and OpenStreetMap by their Git URLs and analyse them there, or copy an existing `out/<repo>/` folder to `/opt/faultline/out/` (owned by `faultline`).
