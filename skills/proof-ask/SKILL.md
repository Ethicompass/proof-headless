---
name: proof-ask
description: Ask the local Yield and Lens brains with proof ask. Use for questions about Yield or Lens knowledge. Do not call Mimir.
---

# Ask Yield and Lens

`proof ask` searches the brains `proof pull` stored under `$PROOF_HOME/brains`. It is local. Do not call Mimir, and do not pass the API key to Vitruvio.

```sh
proof ask "What is a run spec?"
proof ask "What is a run spec?" --brain yield
proof ask "What is a run spec?" --json
```

- No `--brain` searches Yield and Lens (`vitruvio compound search --brains yield,lens`).
- `--brain yield` or `--brain lens` searches that brain (`vitruvio query search` with `--brain`).
- `mimir` is pulled and is not searched by `proof ask`.
- The result is retrieved blocks, not generated prose. Each match names the brain, a title, the block id, and a source locator when the block cites one.
- `--json` prints `question`, `brains`, and `matches` for an agent.
- Exit 2 and `Run proof init` means there is no login. Exit 2 and `Run proof pull` means the brain is not in `$PROOF_HOME/brains/vitruvio.toml`.

To call Vitruvio yourself, use `--config $PROOF_HOME/brains/vitruvio.toml --json` and do not set `VITRUVIO_REGISTRY_TOKEN`.
