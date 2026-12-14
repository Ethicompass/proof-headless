---
name: proof-setup
description: Set up Proof for an invited developer. Use for install, proof init, login, and proof pull.
---

# Set up Proof

Proof runs Yield and Lens headless. An invited developer gets a client id and an API key from Ethicompass. The origin is not a default.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/Ethicompass/proof-headless/main/install.sh | sh
```

`~/.local/bin` must be on `PATH`. Docker and curl are required. A GPU is not.

## Log in and pull

```sh
proof init --registry https://<mimir-host> --client-id <client-id> --actor <you@example.com>
proof pull
proof whoami
```

- The API key is prompted. It is never a flag. `MIMIR_API_KEY` is used only when stdin is not a terminal.
- `proof init` installs Vitruvio if it is missing, checks the key and the client id, stores the key at `$PROOF_HOME/mimir.key` (mode 600), and pulls brains and release images.
- `proof pull` updates the brains and the release images. It is safe to run again.
- An `http` origin is accepted only for loopback.
- Do not put the key in git, in argv, or in `secrets.env`.

Details: `docs/commands.md`.
