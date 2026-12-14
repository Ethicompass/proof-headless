---
name: proof-run
description: Run Yield and Lens with the Proof CLI after proof pull. Use for proof stack up and proof doctor. The appliance model path is separate.
---

# Run Yield and Lens

After `proof pull`, the lock names Mimir. Start the stack from that lock.

```sh
proof stack up
proof doctor --no-models --stack
```

- `proof stack up` starts Yield, Lens, and the brain registry.
- `proof doctor --no-models --stack` checks those services. It does not serve models.
- Do not run `proof stack pin` with no Mimir profile. That command resolves `channels.yaml`, which names ghcr, and would replace the Mimir lock.
- `proof models` and a Hugging Face token are the appliance path, not this one.

A full engagement loads a bundle, renders specs, and queues runs:

```sh
proof stack up --bundle <bundle>
proof bundle load <bundle>
proof spec render <bundle>
proof run queue <bundle>
```

Flags, ports, and the evidence export are in `docs/commands.md`. The appliance order is in `docs/runbook-dgx-spark.md`.
