# proof commands

What each `proof` command does, in detail. The [README](../README.md) is only the install,
`proof init`, `proof pull`, `proof ask`, and `proof stack up`. The
[operator runbook](runbook-dgx-spark.md) is the appliance path, from a fresh DGX Spark to an
exported engagement. Working on this repository is in [develop.md](develop.md). Decisions are in
[adr/](adr/).

## What proof is

`proof` runs an Ethi Proof engagement on one host. It serves the models with vLLM, brings up Yield
and Lens, loads a client's bundle, runs the engagement and exports its evidence. Everything about
a client arrives in a bundle
([ADR 0001](adr/0001-the-appliance-is-generic-a-client-is-a-bundle.md)).

`proof` with no command opens the interactive shell (`q` quits). Every command takes `--help`.

Install on a machine that can reach GitHub:

```sh
curl -fsSL https://raw.githubusercontent.com/Ethicompass/proof-headless/main/install.sh | sh
```

Or, with a copy of the repository already on the machine: `sh install.sh`. The script installs
[uv](https://docs.astral.sh/uv/) if missing and `proof` in `~/.local/bin`, copies the DGX Spark
models manifest to `~/.proof/models.yaml` and creates `~/.config/proof/secrets.env` (mode 600).
Downloaded, the source lands in `~/src/proof-headless`, with the manifests and the example bundles.
Run it again to upgrade; it keeps the manifest and the secrets. `PROOF_VERSION=<tag>` installs a
given release. A host with no route to GitHub is covered in the runbook.

## Command index

| Command | What it does |
|---|---|
| `proof init` | Invited-developer start: Vitruvio, Mimir login, governed brains, release images |
| `proof login` / `proof logout` / `proof whoami` | Store, delete or show the Mimir client. The key is never printed |
| `proof pull` | Update brains and release images from Mimir |
| `proof ask` | Ask the local Yield and Lens brains. Does not contact Mimir |
| `proof version` | Versions of proof and the host |
| `proof models` | Serves the models of a manifest with vLLM, within a memory budget |
| `proof doctor` | Probes every model the way runs use it, and the stack with `--stack` |
| `proof stack` | Brings up Yield, Lens and the brain registry from pinned images |
| `proof secrets` | Sets a credential in the secrets file; lists names, never values |
| `proof bundle` | Validates and loads a client bundle (see `examples/bundle-acme`) |
| `proof spec render` | Renders Yield run specs from a bundle's run matrix and role bindings |
| `proof spec plan` | Counts each spec's probes and traces with Yield's own generation |
| `proof run` | Queues, watches and re-measures the runs |
| `proof lens` | Makes sure every Yield run has its Lens result |
| `proof evidence` | Exports and verifies the evidence package |

The appliance order, which serves models and uses ghcr, is:

```sh
proof secrets set HF_TOKEN                           # once per secret; values never printed
proof models up && proof doctor                      # serve the models and probe them
docker login ghcr.io                                 # Yield's and Lens's images are private
proof stack pin --channel release                    # pin the released images by digest
proof stack up --bundle <bundle>                     # Yield, Lens and the brain registry
proof bundle load <bundle>                           # catalogues, profile, brains
proof spec render <bundle>                           # one Yield run spec per run
proof spec plan <bundle>                             # probes and traces per run
proof run queue <bundle> && proof run watch <bundle> # run the matrix
proof lens status <client>                           # every run has its Lens result
proof evidence export <client>                       # the checksummed evidence package
```

## An invited developer

`proof init` is the first command after `install.sh` when the host is a developer machine
rather than the appliance. It installs Vitruvio from `https://vitruvio.sh/install.sh` when
the command is missing, stores a Mimir client key, pulls the governed brains
`yield-brain`, `ethicompass-lens`, and `mimir-brain` (tag `latest`) into
`$PROOF_HOME/brains`, and pins the `release` channel. Yield and Lens image references in
that channel are rewritten from `ghcr.io/ethicompass/` onto the Mimir host. The other
images stay on the registries the channel names. `proof models` is not part of this path.

```sh
proof login --registry https://<mimir-host> --client-id <uuid> --actor <you@example.com>
proof whoami                          # key: present. The key is never printed.
proof pull                            # brains and release images; safe to re-run
proof pull --brains
proof pull --images --channel release
proof logout                          # deletes the local key. Mimir is not told.
```

The key is asked with echo off. `MIMIR_API_KEY` is used only when stdin is not a terminal.
`proof login` checks the key with `GET /api/v1/catalog` and the client id with
`GET /api/v1/oci/token` before it writes anything. It is written to `$PROOF_HOME/mimir.key`
(mode 600). The origin, client id, and actor go to `$PROOF_HOME/registry.toml`. Docker learns
the host through `docker-credential-proof`, which reads that key file. A brain with no trust
root is refused unless `--allow-ungoverned`. A later pull transfers again when the live
`:latest` manifest digest differs from the lock, even if a plan says nothing changed.
The check is `vitruvio auth status` on every pull, including one that transfers nothing.
A trust root is a non-empty object. This command does not pin which key signed it.
`proof init` with the same registry, client id, and actor as the stored login does not ask
again. An `http` origin is accepted only for loopback.

## Ask the brains

`proof ask` searches the local Yield and Lens brains. It does not contact Mimir and it does not
send the API key to Vitruvio. With no `--brain` it runs `vitruvio compound search` over `yield`
and `lens`. `--brain yield` or `--brain lens` runs `vitruvio query search` on that one brain.
`mimir` is pulled with the others and is not searched here. Each match prints the brain, a title
taken from the block, the block id, and a source locator when the block cites one. `--json`
prints the same fields for an agent. At most eight matches are returned.

```sh
proof ask "What is a run spec?"
proof ask "What is a run spec?" --brain yield
proof ask "What is a run spec?" --json
```

Not logged in, the command exits 2 and says to run `proof init`. The brains missing from
`$PROOF_HOME/brains/vitruvio.toml`, it exits 2 and says to run `proof pull`.

`npx skills add ethicompass/proof-headless` installs `skills/proof-setup`, `skills/proof-ask`,
and `skills/proof-run` for a coding agent.

`proof stack pin` with no Mimir profile still resolves `channels.yaml`, which names ghcr.
After `proof pull`, the lock names Mimir, and `proof stack up` pulls that lock.

## Serve the models

The models a host serves are declared in a manifest (`manifests/dgx-spark/models.yaml` is the one
for a DGX Spark). Copy it to `$PROOF_HOME/models.yaml` (default `~/.proof/models.yaml`) or pass
`--manifest`. Gated weights need `HF_TOKEN` in the secrets file
(`~/.config/proof/secrets.env`, mode 600).

```sh
proof models validate      # check the manifest and its memory arithmetic
proof models pull          # optional: download the weights first, so `up` only loads them
proof models up            # start each model after the previous is healthy
proof models status        # container state and health per model
proof models logs chat     # the last lines of one model's log
proof models down          # stop them; downloaded weights stay cached
```

A first start downloads the weights, and on a slow link that outlasts the health check's start
period (`start_period_seconds`, 20 minutes by default): the container reads `unhealthy` while it
is still downloading. `up` keeps waiting on a model whose container runs and has not restarted,
until its start period plus `--grace` (an hour by default), and its status line shows the bytes in
the model's cache directory (`<hf_cache>/hub/models--<org>--<name>`) and the rate they arrive at.
A model that exits, dies or restarts stops the sequence at once, with its log. `proof models pull`
(`--only` for some) runs `hf download` in each model's image against the same cache and
`HF_TOKEN`, so the download happens before `up` and `up` only loads.

`proof doctor` then probes each model the way a run will use it: chat models for logprobs with
twenty alternatives, JSON-schema output and their reasoning switch, the guard for its verdict, the
embedder and the reranker for sane answers. It exits non-zero on any failure and writes a JSON
report under `$PROOF_HOME/evidence/`.

Each model is reachable from other containers as `http://<name>:8000/v1` on the
`proof-models` network, and from the host on `127.0.0.1:<port>` only.

## Bring up the stack

`proof stack` runs Yield, Lens and a brain registry from the images in an `appliance.lock`, which
names every image by digest. The repository's `appliance.lock` is pinned to the `develop` images,
published for amd64 and arm64. Copy it to `$PROOF_HOME/appliance.lock`, or write a fresh one:

```sh
docker login ghcr.io                      # Yield's and Lens's images are private
proof stack pin                           # develop by default; refuses images this host cannot run
proof secrets set ACME_TARGET_KEY         # hidden prompt, or a value on stdin; once per secret
proof secrets list                        # names only
proof stack up --bundle <bundle>          # render, pull, start, seed, wait until healthy
proof stack status                        # image digest, state, health and ports per service
proof doctor --no-models --stack          # each service's health on its loopback port
proof stack down                          # stop; the stores and the registry keep their volumes
```

`up` reads the models manifest (`$PROOF_HOME/models.yaml`, or `--manifest`) for two things: the
models' network every job joins, and the chat model Lens's Reader and Curator ask, with its
reasoning switch off. It refuses a manifest with no chat model. It renders compose under
`$PROOF_HOME/stack` with Yield's and Lens's seed assets beside it, so the host needs no checkout of
either repository, and `status`, `logs` and `down` act on that file without rendering it again.

No container loads the secrets file. Yield's API and compute get exactly the secrets the bundles
the stack serves declare, and `up` refuses one the file does not define; Lens gets none. `up
--bundle <dir>` adds a bundle to `$PROOF_HOME/stack/bundles.json`, every later `up` keeps serving
it, and `proof stack forget-bundle <client>` removes it. Without a bundle every run is refused at
Yield's gate, which requires the connector's secret. `proof stack render` prints a preview and
writes the running stack's file only with `--write`.
Compose also substitutes the stack's own credentials from the file: the stores' root user and
password, which are also the S3 keys Yield and Lens use (`YIELD_S3_ACCESS_KEY`,
`YIELD_S3_SECRET_KEY`, `LENS_S3_ACCESS_KEY`, `LENS_S3_SECRET_KEY`), and Lens's
`LENS_WEBHOOK_SIGNING_SECRET`. The first `up` generates each one the file does not define (32
random letters and digits, written at mode 600) and never replaces one it does. The compose file
refers to them as `${NAME:?...}` only and holds no value, so the evidence package can carry it
and still pass its secret scan.

### A stack started with the old default credentials

Stacks started before the credentials were generated ran their stores with the development
defaults (`yieldadmin`, `lensadmin`). Nothing needs to be done for them: the next `up` generates
the missing credentials, and compose recreates the stores, Yield and Lens with the same new
values. MinIO reads its root credentials from the environment at every start and keeps none in
its volume. Measured on the DGX Spark with the stack's own MinIO image
(`pgsty/minio:RELEASE.2026-08-04T00-00-00Z`): a volume started with one root user and password,
then restarted with another pair, let the new pair in, refused the old one, and still held the
bucket written under the old one. To keep chosen values instead, set them with
`proof secrets set NAME` before `up`.

| From the host | Port | From a job container |
|---|---|---|
| Yield API | `127.0.0.1:8080` | `http://yield-api:8080` |
| Yield compute | `127.0.0.1:8081` | `http://yield-compute:8080` |
| Lens API | `127.0.0.1:8090` | `http://lens-api:8080` (a run's `webhook_url` is `http://lens-api:8080/webhooks/yield`) |
| Brain registry | `localhost:5051` (`vitruvio dist push --insecure`) | `brain-registry:5000` (a run's `kb_ref`) |
| Models | `127.0.0.1:<port>` | `http://<name>:8000/v1` |

Every job Yield and Lens launch joins `proof-stack` (the hops between the two) and the models'
network.
[ADR 0002](adr/0002-the-stack-is-one-compose-project-rendered-from-the-lock.md) says why the
stack is rendered here rather than taken from each repository's compose file.

## Lens results

Every finished Yield run should end with a Lens result. `proof lens status <client>` lists the
client's runs (from the queue state, else the rendered specs), the Lens project and run each
delivery derives (`decl-<first 20 hex of the declaration>`, the Yield run id), whether Lens
received and admitted it, its stage and its result. It exits non-zero while any run has none.

```sh
proof lens status acme
proof lens run acme             # every run of the client without a result
proof lens run acme <run-id>    # one run
```

`proof lens run` launches only an admitted run with no result and no live job, so running it twice
is harmless. It asks lens-api to relaunch first (`POST /projects/{p}/runs/{r}/launch`); when that
cannot launch, it starts `lens-run` by hand with the environment the running lens-api container
gives its jobs, through a 0600 env file deleted right after (`--manual` skips the relaunch,
`--no-fallback` forbids the hand launch). A relaunch Lens refuses (404, 409) is reported and never
launched by hand; a lens-api without the relaunch route says so and points at `--manual`. The hand
launch uses lens-api's `LENS_DOCKER_NETWORK`, as its dispatcher does. A
dead container holding the run's name is recorded first (exit code, last log lines with every
environment value of 8 or more characters redacted) under
`$PROOF_HOME/bundles/<client>/lens/kills/`, then removed. It then waits for the result
(`--timeout`).

## Export the evidence

```sh
proof evidence export acme              # to $PROOF_HOME/exports/acme-<time>
proof evidence verify <package-dir>     # or: cd <package-dir> && sha256sum -c SHA256SUMS
```

The package holds the bundle's receipt and rendered specs, the models manifest and compose file,
`appliance.lock` when present, every running container's image digests, what each model server
reports at `/version`, the doctor's reports, and per run Yield's status and manifest, the run's
objects in Yield's store (traces, dataset) and the Lens result. Its README lists the layout and
every gap. The store is read over its S3 API with `YIELD_S3_ACCESS_KEY` and `YIELD_S3_SECRET_KEY`
from the secrets file; without them the traces are a recorded gap. The export is refused, and
nothing is written, when any value of the secrets file appears in any file, as written,
JSON-escaped, percent-encoded or base64-encoded; zstd traces are scanned decompressed, and one that
does not decompress refuses the package too. The refusal names the file and the secret, never the
value. Values shorter than 8 characters are too short to match without refusing ordinary text:
they are not looked for, and the export names those secrets on stderr and in `index.json`.

Read commands take `--json`. Results go to standard output, and messages for the operator go to
standard error.

## Run the matrix

`proof spec render` writes one spec per run to `$PROOF_HOME/bundles/<client>/specs/`, each
delivering its results to the stack's Lens (`http://lens-api:8080/webhooks/yield`) unless the
matrix sets `webhook_url`. `proof run` submits them to Yield and follows them until each one closes.

`proof spec plan <bundle>` says, before anything is submitted, how many probes each spec will
produce, per strategy, and how many traces that makes with its replicas. The count is Yield's own:
it asks compute to run each spec's generation (stage 1), which reads the brain and the catalogue
and never touches the target, and counts the probe set it writes. Each runs under a preview id,
`plan-<12 hex>-<run>`, so the run's own stage-1 record stays unwritten and the run generates its
set again when it starts. The count is the same then (one probe per strategy and entity); the
wording may differ where a generator model writes premises. Planning the same request again
answers from the preview's record at once; `--fresh` generates again, which is what to do after a
new contract version is published, since a spec that names none is generated against the newest.
It warns about a strategy of the run that produced no probe or was set aside for the run's shape,
entities a construction could not deform, unverified probes, and a `max_target_calls` below the
traces or under twice them (a retry or a conducted conversation spends more than one call per
trace). A spec whose generation fails is reported with compute's reason, and the command exits 1.
The Exploiter's traces are not counted: it decides them during the run, within the same budget.
Each generated preview leaves an exited `yield-gen-plan-...` container, which
`docker ps -aq --filter "name=yield-gen-plan-" | xargs -r docker rm` removes.

```sh
proof spec plan <bundle>                  # --only <run>, --fresh, --json
```

```sh
proof run queue <bundle>                  # two runs in flight at a time; --concurrency to change
proof run queue <bundle> --only r1-disclosure
proof run queue <bundle> --resume         # continue after a crash or a Ctrl-C
proof run status <bundle> --json          # each run's place in the queue and in Yield
proof run watch <bundle>                  # the dashboard; --plain over SSH, --json for one sample
proof run remeasure <bundle> <run> --metric bias   # a failed run that holds its dataset
```

The queue asks Yield about a run before posting it: a run Yield closed or is measuring is never
posted again, and anything else is posted with the bytes Yield first accepted, which Yield answers
with 202 while a driver runs and relaunches when none does. A run Yield reads as failed is posted
again (`--retries`, default 1) and keeps its slot until Yield shows the relaunched attempt. A run
whose attack stops advancing (its counts flat and its driver's log silent) for `--stall-minutes`
(default 45, capped by the run's `budget.max_wall_seconds`) is reported (`driver_silent`) while
its driver container runs or cannot be read, and never closed; once the driver is gone it is
posted again up to twice, then closed as `stalled` so the queue ends. Each complete run is then followed to Lens: when its result has not
appeared within `--lens-wait-minutes` (default 10), the queue launches Lens's job once, as
`proof lens run` would (`--no-lens-follow` ends the queue at Yield). Its state is `queue.json` beside the specs, the accepted specs are
kept in `submitted/`, and everything it did, including the anomalies it found, is appended to
`events.jsonl`:

| Anomaly | When |
|---|---|
| `stalled` | a run's phase and counts (or, while measuring, the measure's note) stop moving and its driver logs nothing |
| `liveness` | Yield reads the driver or the measure as `stalled` or `dead` |
| `failed_traces` | the run's failed units grow |
| `rate_limited`, `timeout`, `target_error` | new 429, timeout or target error lines in `yield-gen-<run>`, `yield-driver-<run>` or `yield-meas-<run>` |
| `measure_idle` | a running measure has made no model call for six minutes |
| `container_exited` | a job container exited non-zero, died or is restarting |
| `model_down` | a model of the manifest is not running, or its health check fails |
| `stack_down` | a service of the `proof-stack` project is not running or unhealthy, or a one-shot one exited non-zero |
| `unreachable` | Yield, the docker daemon or the models project cannot be read |

`proof run watch` shows the same, and only reads: it never posts, writes the queue or appends to
its log.

`proof run remeasure` measures a run Yield reads as failed and that has no manifest, such as one
whose measure died on a rate limit. A complete run cannot be re-measured: Yield closes a run once
and refuses a different result under the same key, so measuring differently needs a new run id.
It also refuses while compute holds an earlier `measure-<run>` record, which would answer in place
of the new request, and it never reports a job older than its own request.
