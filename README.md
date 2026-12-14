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

## Ask

```sh
proof ask "What is a run spec?"
```

```sh
proof stack up
```

That starts Yield and Lens.

## Skills

`npx skills add ethicompass/proof-headless`

`proof-setup` installs and logs in. `proof-ask` asks Yield and Lens. `proof-run` starts the stack.

Every other command is in [docs/commands.md](docs/commands.md).
