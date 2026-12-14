# proof

Proof is the Ethicompass product that runs Yield and Lens, headless.

You need Docker and curl, and `~/.local/bin` on your `PATH`.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/Ethicompass/proof-headless/main/install.sh | sh
```

## Start

Ethicompass sends you a client id and an API key.

```sh
proof init --registry https://<mimir-host> --client-id <client-id> --actor <you@example.com>
```

The key is prompted. It is not a flag. `proof pull` updates the brains and the release images.

```sh
proof stack up
```

That starts Yield and Lens.

Every other command is in [docs/commands.md](docs/commands.md).
