# Invited developer onboarding: proof, Vitruvio, Mimir, Yield, Lens

Status: plan only. Nothing in this document is implemented.

Audience: Alex (product), and whoever implements the milestones below.

This plan describes how an invited developer goes from an empty machine to a headless Yield and Lens stack, using this repository's `proof` CLI. It records what was read in code and what was observed on the deployed Mimir service on 2026-12-14. Anything not in those two categories is marked as a proposal or an open question. Do not treat a proposal as a fact about the current system.

The appliance stays generic ([ADR 0001](../adr/0001-the-appliance-is-generic-a-client-is-a-bundle.md)). The production Mimir origin is named here because Alex named it as the deployment to integrate with. It must not become a default in `proof` code, in `install.sh`, or in `channels.yaml`. An operator passes it, or a profile file outside the repository holds it.

## 1. Recommendation

Ship three commands, not a `proof dev` group:

| Command | Role |
|---|---|
| `proof init` | One idempotent setup: prerequisites, Vitruvio, login if needed, pull brains, pin and pull images. |
| `proof login` / `proof logout` / `proof whoami` | Mimir client credential, and optionally a separate ghcr pull credential. |
| `proof pull` | Bring brains and images forward. Safe to re-run. |

`proof skills install` is optional and off the critical path. It installs Vitruvio's own skills. It does not clone Yield or Lens.

Mapping from the earlier names:

| Earlier name | This plan |
|---|---|
| `proof dev install` | `proof init` (proof itself stays on `install.sh`) |
| `proof dev connect` | `proof login` |
| `proof dev skills` | `proof skills install` |

Do not add a device-code login, an invite-token exchange, or a self-service signup in the first milestones. Mimir already authenticates customers with an API key that an `@ethicompass.com` administrator creates and hands over once. That is the invite. A browser device flow would be a new Mimir product, and nothing in the Mimir repository implements one.

Do not route the Yield and Lens container images through Mimir in the first milestones. Mimir's publication check accepts an OCI image manifest with a `config` and `layers`. A multi-arch index (what `proof stack pin` records for these images) has neither. Images stay on `ghcr.io`, pulled by the Docker credential `proof stack pin` already uses. Brains move to Mimir.

## 2. What was verified, and what was not

### Verified in this repository

Read from the tree on `develop`:

- `proof` is a Typer CLI (`src/proof_headless/cli.py`). Groups today: `models`, `bundle`, `spec`, `run`, `stack`, `secrets`, `evidence`, `lens`, plus `doctor` and `version`. No `init`, `login`, `pull`, or `dev` command exists.
- `install.sh` installs uv when missing, installs `proof` with `uv tool install --python 3.12` into `~/.local/bin`, copies `manifests/dgx-spark/models.yaml` to `$PROOF_HOME/models.yaml` only if that file is absent, and creates `~/.config/proof/secrets.env` at mode 600 only if absent. Re-running upgrades `proof` and keeps the manifest and the secrets. It warns when `docker`, `docker compose`, or `nvidia-smi` is missing. It does not install Vitruvio.
- Image references live in `src/proof_headless/stack/channels.yaml`. Channel `release` names `ghcr.io/ethicompass/yield-api:0.1.14`, `yield-driver:0.1.12`, `yield-compute:0.1.16`, `lens-api:0.1.11`, `lens-run:0.1.13`, plus public `pgsty/minio`, `valkey/valkey`, `registry:2`, and `python:3.12-slim`. Channel `develop` uses the `:develop` tags of the five private images. The checked-in `appliance.lock` is channel `develop`, resolved 2026-11-12, and records `linux/amd64` and `linux/arm64` for the five Ethicompass images.
- `proof stack pin` resolves those tags with `docker buildx imagetools inspect`. `src/proof_headless/stack/pin.py` states that `proof` stores no registry token; the ghcr login Docker already holds is the credential. `proof stack up` pulls the pinned digests.
- Credentials for the engagement live in the secrets file (`src/proof_headless/secrets.py`, `src/proof_headless/paths.py`): dotenv, mode 600, values never printed. Compose receives the file as `--env-file`. No container is given the whole file. There is no Mimir client, no OAuth client, and no stored registry URL.
- Brains in a bundle are pushed, not pulled from a product registry. `proof bundle load` runs `vitruvio dist push` to the appliance's local registry (`localhost:5051` by default), which `proof stack` runs as `registry:2` ([ADR 0002](../adr/0002-the-stack-is-one-compose-project-rendered-from-the-lock.md)). The runbook says a bundle with brains needs `vitruvio` on `PATH`, and that the rehearsal bundle has none.
- The example bundle `examples/bundle-acme` is fictitious. Its brain repository is `acme/acme-eval`. It is not a Yield or Lens product brain.

### Verified in Ethicompass/mimir (private, default branch)

Source read on 2026-12-14. Routes below are the implemented tree, matching `skills/mimir/references/api.md` and `specs/002-mimir-v1/contracts/`.

Mimir is a Next.js service. It is the public OCI gateway. Harbor and PostgreSQL stay private; Harbor blobs are on Cloudflare R2 (stated in `specs/002-mimir-v1/contracts/oci-flow.md`, not re-checked against Railway's live network).

Administrator:

- Better Auth, Google sign-in, verified `@ethicompass.com` only. Session cookie. No password stored for administrators.
- Admin UI route `/admin` exists (`src/app/(admin)/admin/`).
- `POST /api/v1/clients` creates a client, assigns catalogs, and returns the first API key once. Body: `name`, `catalogIds` (one or more UUIDs), `expiresAt` (UTC timestamp at least 30 days ahead, or `null`). Requires `Idempotency-Key`.
- `POST /api/v1/clients/{clientId}/api-key/rotate` and `DELETE /api/v1/clients/{clientId}/api-key` rotate and revoke. `docs/operations/client-api-keys.md` says the admin console does not do these two operations; they are HTTP with the admin session.
- Publisher keys (`/api/v1/admin/me/publisher-key`) are personal to an administrator and can push. A customer key cannot.

Customer:

- One active API key per client. Format documented as `mimir_<keyId>_<secret>`. Only an HMAC verifier is stored. Rotation and revocation invalidate the previous key immediately, including OCI bearer tokens already issued for it (checked on each new OCI request).
- `GET /api/v1/catalog` with `Authorization: Bearer <client-api-key>` lists repositories the client's catalogs expose. Each item includes `repository`, `version`, `digest`, and `pullUrl` of the form `{host}/{repository}:latest` (`src/features/catalog/customer-catalog.service.ts`).
- `GET /api/v1/oci/token` with HTTP Basic (`clientId` as username, API key as password) returns a 15-minute HS256 JWT. A client token is `pull` only, for one repository, regardless of the scope string the client asked for. `service` must be the host of `BETTER_AUTH_URL`.
- OCI distribution is `GET/HEAD/PUT` under `/v2/`. Customers can pull the tag `latest` and the digest of the current publication. Older version tags and older digests are specified to return `404 MANIFEST_UNKNOWN`. Mimir does not issue a refresh token.
- A code search for `invite` in Ethicompass/mimir returned no matches. There is no device-code route, no end-user signup, and no email delivery of keys. The schema has `client_status` `active | disabled`; the v1 route table documents create, rotate, and revoke, not a status-update route. Revoke is the control that is specified.

Publication validation (`src/features/publications/validation.ts`) requires OCI image manifest schema version 2, a `config` descriptor, and at least one `layer`. An OCI index (multi-arch manifest list) does not match that shape.

The Mimir repository contains no string `ghcr.io` (code search on 2026-12-14, zero hits). The repository does not name a GitHub Packages brain.

### Verified against the deployed service

Base URL Alex gave: `https://mimir-production-9ebe.up.railway.app`. Probes were unauthenticated, on 2026-12-14.

| Request | Result |
|---|---|
| `GET /api/health` | `200` `{"status":"ok"}`. `server: railway-hikari`. |
| `GET /admin` | `200`, HTML (Next.js). |
| `GET /` | `404` HTML. |
| `GET /api/auth/ok` | `200` `{"ok":true}` (Better Auth's own check, not a session). |
| `GET /api/auth/get-session` | `200` body `null`. |
| `GET /api/v1/catalog` | `401` `{"error":{"code":"invalid_api_key",...}}`. |
| `GET /api/v1/oci/token?...` | `401` `invalid_api_key`. |
| `GET /v2/` | `200`, header `Docker-Distribution-Api-Version: registry/2.0`, empty body. |
| `GET /v2/<name>/manifests/latest` | `401` with `WWW-Authenticate: Bearer realm="https://mimir-production-9ebe.up.railway.app/api/v1/oci/token",service="mimir-production-9ebe.up.railway.app",scope="repository:<name>:pull"`. Same for `yield`, `lens`, `mimir`, `ethicompass/yield`, and a name that is not a real repository. A 401 here does not mean the repository exists. |
| `GET /v2/<name>/tags/list` and `GET /v2/_catalog` | `404` `NAME_UNKNOWN` for every name tried (`yield`, `lens`, `yield-brain`, `ethicompass-lens`, `mimir`, `ethicompass/yield-brain`). This does not prove those repositories are absent: the tag list and catalog routes may be unimplemented. The v1 contract tells customers to start from `GET /api/v1/catalog`, not from `/v2/_catalog`. |

No client key was available, so production catalog contents, published digests, and admin UI contents were not observed. No Google login was attempted.

### Verified in getsfumato/vitruvio (public)

- Install, from `docs/get-started/install.mdx`: `curl -fsSL https://vitruvio.sh/install.sh | sh`. Wheels are GitHub release assets, not PyPI. `uv tool install vitruvio` and `pipx install vitruvio` do not resolve. The installer bootstraps uv and a Python. The command lands in `~/.local/bin`. Pins: `VITRUVIO_VERSION`, `VITRUVIO_EXTRAS` (`keyring` among them), `VITRUVIO_BIN_DIR`. Update: `vitruvio update`. A source checkout refuses `vitruvio update`.
- Skills, from `docs/get-started/skills.mdx`: `vitruvio skills install` copies the skills that ship inside the wheel (default `.claude/skills/`). `npx skills add getsfumato/vitruvio` is the other path. Eleven skills, including `vitruvio-dist` and `vitruvio-onboarding`.
- Registry credentials, ADR 0007 (accepted): a prior `docker login` does not authenticate Vitruvio. Vitruvio isolates itself from Docker's credential helper. Precedence is `--username` / `--token-stdin`, then `VITRUVIO_REGISTRY_USERNAME` / `VITRUVIO_REGISTRY_TOKEN` (and `DOCKER_USERNAME` / `DOCKER_TOKEN`), then its own store (system keyring if the `keyring` extra is installed, otherwise `$XDG_CONFIG_HOME/vitruvio/credentials.json` at mode 0600), then anonymous. Tokens are never taken from argv. `vitruvio.toml` holds reference, tag, and `insecure`, never a credential.
- Commands that matter here: `vitruvio registry login <host> --username <user> --token-stdin`, `vitruvio registry whoami`, `vitruvio dist plan-pull`, `vitruvio dist pull`, `vitruvio dist tags`, `vitruvio brain verify`, `vitruvio auth status`, `vitruvio auth attribution`.
- Governance, from `docs/onboarding/governed-or-ungoverned.mdx`: governed or ungoverned is chosen at genesis and cannot be added to that same brain later. Governed means a trust root names the keys whose signatures consumers may accept. Signing uses an Ed25519 key already in `ssh-agent`. `brain init` defaults to ungoverned. After a pull, `auth status` reports `trust_root`; null means ungoverned.

Mimir's own publish skill tells a publisher to run `vitruvio dist push {baseUrl}/{repository} --tag latest` with Vitruvio's registry configured for HTTP Basic against that host. That is the documented join between Vitruvio and Mimir. It was not executed against production in this investigation (no publisher key).

### Verified in Ethicompass/yield and Ethicompass/lens (private)

Documentation brains, named in each repo's `docs/brain/access.md`:

| Product | Reference the docs name | Tag scheme the docs name | Governance the docs state |
|---|---|---|---|
| Yield | `ghcr.io/ethicompass/yield-brain` | Highest stable semver, not the string `latest`. | Not stated. The access doc says to run `auth attribution` when the pulled brain is governed, and not to call an ungoverned brain signed. `docs/brain/maintenance.md` says to publish only that reference, and that signing requires an explicit choice. |
| Lens | `ghcr.io/ethicompass/ethicompass-lens` | `v0.N`, and ignore a bare `v1` tag. Not `latest`. | Stated: "The Lens brain is ungoverned." |

Yield's access doc also says a run's `kb_ref` is the assistant's evaluation knowledge base, and that the documentation brain must not be substituted for it. These brains describe the products. They are not the brain a bundle pushes into the local `registry:2` for a measurement.

Runtime images, named in this repo's `channels.yaml` and the DGX runbook: private `ghcr.io/ethicompass/yield-api`, `yield-driver`, `yield-compute`, `lens-api`, `lens-run`. The runbook says the operator needs a GitHub user with package read and a PAT with `read:packages`, passed to `docker login ghcr.io`.

Anonymous `GET https://ghcr.io/v2/ethicompass/<name>/manifests/latest` returned `401` authentication required for `yield-api`, `yield-brain`, `lens-api`, `ethicompass-lens`, `mimir`, `ethicompass-mimir`, and `mimir-brain`. GitHub returns that 401 for private packages and, often, for names that do not exist. So this confirms anonymous pull is refused. It does not by itself prove each package exists. Existence of `yield-brain` and `ethicompass-lens` is taken from the product docs, not from a successful manifest fetch. No Mimir brain package name was found in Ethicompass/mimir. The GitHub packages list API rejected the call used here (`400 Invalid argument` on the org packages route; `403` on the authenticated-user route), so the org package inventory was not listed.

### Not verified

- Contents of the production Mimir catalog, and whether any brain is published there.
- That a Vitruvio `registry login` against the production host completes a pull with a real client key. The Mimir contract says the OCI client uses HTTP Basic on the token route; Vitruvio's credential store is the place that Basic pair would live. The round trip was not run.
- Whether `yield-brain` on ghcr is governed. The bytes were not pulled.
- The package name of a Mimir brain on ghcr, if one exists.
- Harbor's live reachability, R2 layout, and which catalogs an administrator has created.
- macOS behavior of `install.sh` and of `proof stack up`. The scripts are POSIX shell and the lock lists `linux/arm64`, which is what Docker Desktop on Apple silicon runs. That is a reading of the files, not a run on a Mac.

## 3. Current path, and the gap

What an operator does today, from the README and `docs/runbook-dgx-spark.md`:

```sh
curl -fsSL https://raw.githubusercontent.com/Ethicompass/proof-headless/main/install.sh | sh
proof secrets set HF_TOKEN
docker login ghcr.io
proof models up && proof doctor          # NVIDIA GPU, DGX-shaped manifest
proof stack pin --channel release
proof stack up --bundle <bundle>
proof bundle load <bundle>               # needs vitruvio already on PATH when the bundle has brains
```

Gaps against the flow Alex described:

1. `proof` does not install Vitruvio.
2. `proof` does not speak to Mimir. There is no client-key storage, no catalog read, and no brain pull.
3. Product brains are documented on ghcr, with tag schemes Mimir's customer gateway does not serve (`v0.N`, semver). Mimir customers get `latest` and the current digest only.
4. The Lens documentation brain is documented as ungoverned. Governance cannot be turned on for that same brain later.
5. Container images are private on ghcr. A Mimir client key does not pull them. `proof` will not hold a ghcr token; Docker does.
6. "Run workloads" on this CLI means models plus stack plus a bundle. Models need an NVIDIA GPU and a Hugging Face token for gated weights. A laptop without that GPU can still bring the stack up; it cannot serve the DGX manifest.
7. The documentation brains are not the `kb_ref` a Yield run uses. Pulling them does not load a bundle.

## 4. Target experience

The transcript below is a proposal for the commands to implement. It is not output captured from a build.

Assumptions for the transcript: macOS or Linux, Docker running, the developer was given a client id and a client API key out of band, and an Ethicompass administrator has published the two brains into a catalog that key can read. Image pull still needs a ghcr read credential until that split is closed (section 6).

```sh
curl -fsSL https://raw.githubusercontent.com/Ethicompass/proof-headless/main/install.sh | sh
```

Proposed installer epilogue (stderr), after `proof version`:

```text
Next:
  proof init --registry https://mimir-production-9ebe.up.railway.app
```

`install.sh` keeps doing what it does now. It does not call Mimir and it does not embed that URL.

```sh
proof init --registry https://mimir-production-9ebe.up.railway.app
```

Proposed stdout, first run, after the prompts:

```text
proof 0.1.x
python 3.12.x
docker 29.x
compose v2.x
nvidia-smi not found. Model serving needs an NVIDIA GPU. The stack can still start.

vitruvio installed (x.y.z)

Mimir client id: 3f2a…            # typed, echoed; it is an id, not a secret
Mimir API key:                   # hidden prompt, or stdin when not a terminal
ghcr username:                   # optional; empty skips image pull
ghcr token:                      # hidden; read:packages; never echoed

catalog
  yield-brain   1.4.2   sha256:…   up to date
  lens-brain    1.2.0   sha256:…   up to date
  both governed

images
  channel release
  yield-api, yield-driver, yield-compute, lens-api, lens-run
  pinned and pulled

Next:
  proof stack up
  proof doctor --no-models --stack
  proof models up                  # only on a host with an NVIDIA GPU
```

A second `proof init` prints the same table and changes nothing when the catalog digests and the image lock already match. Exit 0.

Login and pull stay separate so a credential rotation does not re-pull, and a pull does not prompt.

```sh
proof login --registry https://mimir-production-9ebe.up.railway.app
proof whoami
proof pull
proof pull --brains
proof pull --images --channel release
proof logout
```

Proposed `proof whoami` (no secrets):

```text
registry   mimir-production-9ebe.up.railway.app
client     3f2a9c1e-…            # client id
key        present               # never the secret, never a prefix of it
catalogs   2 repositories
ghcr       logged in             # from `docker` credential presence, not from printing the token
```

Proposed `proof logout`: removes the Vitruvio credential for that host and the non-secret profile. It does not delete `secrets.env`, the image lock, or pulled brains. It does not revoke the key at Mimir; revocation is an administrator action. A flag `--ghcr` also runs a Docker logout for `ghcr.io`.

`proof pull` failures go to stderr and leave the previous lock in place:

```text
yield-brain: Mimir rejected the API key (invalid_api_key).
The key was not printed. Ask an Ethicompass administrator to rotate it, then run proof login again.
```

```text
lens-brain: the key is valid and this repository is not in its catalogs (403).
```

```text
yield-api: ghcr.io denied the pull. Run proof login --ghcr, or docker login ghcr.io.
Mimir credentials do not pull container images.
```

After init, the developer uses the commands that already exist. A workload is a bundle, which still lives outside this repository:

```sh
proof stack up --bundle <bundle>
proof bundle load <bundle>          # pushes that bundle's brains to localhost:5051
proof spec render <bundle>
proof run queue <bundle>
```

`proof init` does not load a bundle, does not start models, and does not push the documentation brains into the local registry. Yield's own access doc forbids using the documentation brain as a run's `kb_ref`.

### `proof skills install`

```sh
proof skills install                 # vitruvio skills into .claude/skills/
proof skills install --into <dir>
```

This shells out to `vitruvio skills install`. It does not install Yield or Lens skills. Those skills live in private repositories. Installing them needs GitHub access this invite does not include. See open question 4.

## 5. Architecture

### 5.1 CLI

New modules beside the existing command groups. No client name, model id, or Mimir origin in code defaults. The origin is `--registry` or the profile written by `proof login`.

Profile, mode 600, under `$PROOF_HOME` (default `~/.proof/registry.toml`):

```toml
registry = "https://mimir-production-9ebe.up.railway.app"
client_id = "3f2a9c1e-...."
```

The API key is not in this file. `proof login` pipes it to:

```sh
vitruvio registry login <host> --username <client_id> --token-stdin
```

with the key on stdin. `<host>` is the registry host from the origin (`mimir-production-9ebe.up.railway.app`), which is the `service` value Mimir puts in `WWW-Authenticate`. Vitruvio stores it in the keyring when the `keyring` extra is installed, otherwise in its mode-0600 credentials file. `proof` does not copy the key into `secrets.env`. Compose interpolates that file, and a Mimir key has no reason to be one substitution away from a container.

`proof init` installs Vitruvio by executing the official installer when `vitruvio` is missing, with `VITRUVIO_EXTRAS=keyring`. When `vitruvio` is already on `PATH`, it leaves it, prints `vitruvio update --check` on stderr, and does not upgrade unless `--upgrade-vitruvio` is passed. A checkout-installed Vitruvio refuses `vitruvio update`; `proof` must surface that message rather than hide it.

Brain pull, per catalog item:

1. `GET /api/v1/catalog` with the bearer key. The key is read from Vitruvio's store or passed by asking Vitruvio to perform the pull, so `proof` does not need a second copy. If reading the key back is impossible, `proof` keeps the bearer call inside a small HTTP client that receives the key only in memory for that process, obtained from the operator's prompt or from the Vitruvio credential file it already trusts. It never logs the `Authorization` header.
2. For each repository in the dev allowlist (section 5.3), compare `digest` with `$PROOF_HOME/brains.lock`.
3. On change, `vitruvio dist plan-pull <pullUrl-without-tag> --tag latest --json`, then `dist pull` of that tag, then `brain verify`, then `auth status`. Refuse the pull when `trust_root` is null (`--allow-ungoverned` overrides, default off). When governed, also run `auth attribution` and print unvouched actors; do not fail the pull on attribution alone unless `--strict-attribution` is set (default off, because Vitruvio's own dist skill says merges can introduce an actor the head's signer did not vouch for).
4. Write `brains.lock` only after verify succeeds: repository, version, digest, governed flag, local project path. A failed pull does not replace the lock or the previous local brain.

Local layout: `$PROOF_HOME/brains/<repository>/` as a Vitruvio project created with `project add <name> --reference <host>/<repository> --no-publish`. `publish = false` so a later `dist push` cannot fork the product brain (Vitruvio exits 6 `PUBLISH_FORBIDDEN`).

Image pull reuses `proof stack pin --channel release` and then `docker compose pull` on the rendered stack, which is what `proof stack up` already does. `proof pull --images` stops before `up`, so images are present and the stack is not started. Default channel for this flow is `release`. `develop` remains available and is not the onboarding default. "Latest" for images means the tags in the `release` block of `channels.yaml`, then the digest `pin` writes. It does not mean the Docker tag `:latest`, which these images are not published under in this repo.

`proof` keeps rendering with Rich. `whoami`, `pull`, and `init` accept `--json`. Secrets never appear in either stream. A non-interactive `init` reads the key from stdin or from `MIMIR_API_KEY` in the environment for that process only, and refuses to take the key as a flag.

Idempotency:

| Step | Second run |
|---|---|
| `install.sh` | Upgrades `proof`. Keeps manifest and secrets. |
| Vitruvio install | Skipped when the command resolves. |
| `proof login` | Replaces the credential for that host. |
| Brain pull | No network transfer when the catalog digest matches `brains.lock` and `brain verify` still passes. |
| Image pin | Rewrites `appliance.lock` only when a channel tag's digest changed. |
| `proof stack up` | Re-renders and starts; existing volumes stay. |

Failure and offline:

- DNS or TLS failure: non-zero, name the host, leave locks untouched. Say that `proof stack up` can still start from images already pulled.
- `401 invalid_api_key`: stop. Do not retry in a loop. Do not fall back to anonymous.
- `403`: the identity is valid; the catalog assignment is wrong. Print the repository name, not the key.
- Docker daemon down: `init` reports it and still installs Vitruvio and logs in, then skips image pull with a non-zero exit if `--images` was requested. Brains do not need the daemon.
- Partial brain set: one repository failing does not roll back a repository that already verified. The command's exit status is non-zero and the table shows which row failed.
- Vitruvio's daily update check on stderr is suppressed under `--json` by Vitruvio itself. `proof --json` must not let that line into stdout.

### 5.2 Mimir

No new auth protocol for the first customer milestone. The invite is:

1. An administrator signs in at `/admin` with Google (`@ethicompass.com`).
2. They create a catalog, for example a single catalog `developers`, and assign the product brain repositories to it.
3. `POST /api/v1/clients` with that catalog id, a name (the developer's name or company, not a secret), and an expiry.
4. They copy the API key from the one response that contains it and deliver it plus the `clientId` through a channel they already trust. Mimir does not email it.
5. Lost key: rotate. The old key stops working, including pulls in progress at the next request. Compromise: `DELETE .../api-key`. The client row remains, so the same `clientId` can receive a new key.

What Mimir is missing for this flow:

| Gap | Why it matters | Proposed handling |
|---|---|---|
| No invite object, no device flow, no self-service. | The developer cannot enroll from a link. | Accept the admin-issued key as the invite. A link that itself carries a secret would be a second credential to leak. Build a device flow only if Alex wants the developer to authenticate with a browser identity Mimir does not have today. |
| Customer pull is `latest` plus the current digest. | Yield and Lens brains on ghcr are version-tagged, and Lens tells consumers to ignore `latest`. | Publishers push the release to Mimir's `latest` (the publish skill already uses `--tag latest`). Consumers record `version` and `digest` from the catalog. They pull `latest`, then check the digest matches the catalog. They do not ask Mimir for `v0.14`. |
| No container-image product. | Index manifests fail publication validation. A Mimir key cannot `docker pull` ghcr. | Keep images on ghcr for this plan. Extending Mimir to store and serve multi-arch indexes is a separate design: range requests already exist, the publication rule does not. |
| Tag list and `/v2/_catalog` are not a supported discovery API. | A client that probes `/v2` learns nothing reliable. | Discovery is `GET /api/v1/catalog` only. |
| Client has no email, no per-repository scope narrower than a catalog, no push. | Least privilege is "every current publication in the assigned catalogs". | One catalog that contains only the developer brains. Do not assign a catalog that also holds unpublished or internal repositories. |
| `disabled` exists on the row and is not a documented route. | An operator may think disabling the row is possible from the API. | Use revoke. If a status route exists in the console and was not found in the contract, confirm it before documenting it. |
| Production catalog was not readable from here. | The plan cannot name digests that are live. | First Mimir milestone is an administrator publishing the two brains and confirming `GET /api/v1/catalog` with a test client key. |

Scopes to implement, using tables that already exist:

- Catalog `developers` (name is a proposal).
- Repositories `yield-brain` and `lens-brain` (names are a proposal; they must match what Vitruvio pushes). Final names are open question 2.
- Client key: `pull` only, via the existing token rule. No publisher key is given to a developer.
- OCI token TTL stays 15 minutes. `proof` does not cache that JWT. Vitruvio asks for a new one per transfer, which is what the bearer challenge is for.

### 5.3 Registry, brains, images

Two registries, on purpose:

| Registry | What it stores | Who pulls | Credential |
|---|---|---|---|
| Mimir (`/v2/` on the Railway host) | Product documentation brains, OCI artifacts. | `vitruvio dist pull` from the developer machine, into `$PROOF_HOME/brains`. | Client id + client API key. Pull only. |
| Local `registry:2` on `127.0.0.1:5051` | The bundle's evaluation brains, pushed by `proof bundle load`. Yield compute pulls `brain-registry:5000` during a run. | Already implemented. | None on the loopback port; plain HTTP, as the runbook states. |
| `ghcr.io` | Yield and Lens runtime images, private. Also, today, the documentation brains. | `docker` via `proof stack pin` / `up`. | GitHub PAT `read:packages`, Docker's credential store. Not a Mimir key. |

The ghcr copies of the brains remain the publishers' current release line until a brain has been pushed to Mimir and `auth status` shows a trust root. After that, `proof pull` reads Mimir only. It does not fall back to ghcr, because a fallback would need the broader GitHub credential and would hide a catalog miss.

Governed means, in this plan: `vitruvio auth status` after the pull reports a non-null trust root, and `brain verify` passes. The Lens brain that exists on ghcr does not meet that bar, by Lens's own documentation. Shipping it unchanged would make `proof pull` refuse it, which is the correct failure. The Lens team publishes a new governed brain (a new genesis, or `brain migrate` into a governed destination). The old ungoverned history can stay on ghcr for the Lens team. It is not what developers pull.

Yield's published brain has no governance statement in the docs that were read. The same gate applies. If `auth status` shows a trust root, it can be pushed to Mimir as is. If not, it needs a governed publication before `proof pull` will accept it.

The Mimir brain Alex described was not found in Ethicompass/mimir and was not pulled from ghcr. It is out of scope until its reference and governance are known (open question 3). `proof init` does not pull it.

Images: `proof pull --images` runs the existing pin path for channel `release`. Updating "to latest" is re-running pin, which moves the lock when the release tags move. Those tags move when someone edits `channels.yaml`. A developer on an older `proof` stays on the release tags that version knows. That is the pin model ADR 0002 already chose. Do not add a floating `:latest` image tag beside it.

### 5.4 Credential storage

| Secret | Where | Written by | Read by | Never |
|---|---|---|---|---|
| Mimir API key | Vitruvio credential store (keyring, else mode 0600 file) | `vitruvio registry login --token-stdin` | Vitruvio, on the token request | `secrets.env`, `registry.toml`, `vitruvio.toml`, argv, logs, evidence export |
| Mimir client id, registry origin | `$PROOF_HOME/registry.toml` mode 600 | `proof login` | `proof` | a container |
| ghcr PAT | Docker's credential store | `docker login --password-stdin` | Docker / buildx | `secrets.env`, argv |
| Engagement secrets (`HF_TOKEN`, bundle `secret_ref`s) | `secrets.env` mode 600 | `proof secrets set` | Compose, by the names the bundle declares | logs, specs, evidence (existing scan) |

`proof login --ghcr` is a thin prompt in front of `docker login ghcr.io --password-stdin`. It exists so the developer is not told to paste a token into a shell that records history. It is a second invite material: a GitHub user or machine user with `read:packages` on the five images. It is not derived from the Mimir key.

Logout deletes the Vitruvio entry for the host. It cannot delete a keyring entry it did not write if the keyring extra is missing; in that case it deletes the file entry and says so.

### 5.5 OS and prerequisites

| Requirement | macOS | Linux | Notes |
|---|---|---|---|
| `curl`, POSIX `sh` | yes | yes | `install.sh` and the Vitruvio installer. |
| Host Python | not required | not required | Both installers fetch a Python via uv. `proof` asks for 3.12. |
| uv | installed by the scripts | same | |
| Docker Engine and Compose v2 | Docker Desktop | Engine plus the user in the `docker` group | `proof` talks to the local daemon. No rootless design is specified beyond what Docker already allows. |
| Platform | `linux/arm64` via Docker Desktop | `linux/amd64` or `linux/arm64` | The release images are published for both, per `channels.yaml`. `pin` refuses a lock this host cannot run. |
| NVIDIA driver, container toolkit | not available on Apple silicon | required for `proof models` | `init` warns and continues. |
| Windows | unsupported | | `install.sh` is `sh`. No claim is made. |
| Disk | stack images are on the order of the runbook's 27 GB plus brains | same | The runbook's 90 GB figure includes model weights, which `init` does not download. |
| Network | HTTPS to the Mimir host, `ghcr.io`, `vitruvio.sh`, GitHub (proof install), Docker Hub (minio, valkey, registry, python), astral.sh | same | Hugging Face only when serving models. |

## 6. Security

Invite-only, as the system works today:

- There is no public registration. `GET /api/v1/catalog` without a key is `401`, observed on production.
- Administrator enrollment is Google accounts in `@ethicompass.com` with a verified email. That is the only way a client key is minted.
- A client key pulls the current publications of its catalogs and nothing else. The token service derives `pull` from the key type. Asking for `push` in the scope does not grant push.
- Harbor credentials never leave Mimir. The developer is not given a Harbor robot account. This is the security model in `docs/brain-ingestion/mimir-security-model-v1.md`.

Token lifecycle:

- Shown once, at create or rotate. `proof` stores it and never prints it back. `whoami` says `present` or `absent`.
- Expiry is chosen by the administrator, at least 30 days out, or `null`. `proof whoami` should print `expires` when the catalog or a future key-introspection route provides it. No such customer route exists today, so expiry is not visible to the CLI until Mimir adds one (open question 6). The CLI must not decode a JWT to guess, because the long-lived credential is the API key, not the 15-minute OCI token.
- Revoke and rotate take effect on the next OCI request, including a request that still holds an unexpired JWT. `proof pull` surfaces `invalid_api_key` and stops.
- Logout on the laptop deletes the local copy. It does not revoke the server-side key. Document that in the command help, so a lost laptop is handled by revoke, not by hoping `logout` was run.

Least privilege for pulls:

- One catalog containing the two product brains.
- Pull, not push. Local Vitruvio projects are `publish = false`.
- ghcr PAT is `read:packages` only, on a machine user if Alex accepts that, not a personal token with `repo` or `write:packages`.
- The PAT and the Mimir key are different secrets in different stores. Leaking one does not grant the other.
- Evidence export already refuses a package that contains a secrets-file value. The Mimir key is deliberately not placed in that file. Add the Vitruvio credential file and `registry.toml` to the list of paths the export must not read. `registry.toml` holds a client id; that id is not a secret, but the export has no reason to copy a developer profile into an engagement package.

What this plan refuses to do:

- Put the Railway origin in source defaults.
- Pass secrets as CLI flags.
- Log `Authorization` or `WWW-Authenticate` challenges that echo a token (the challenges observed did not echo one; keep it that way).
- Fall back from Mimir to anonymous ghcr.
- Weaken `auth status` to accept the current ungoverned Lens brain.

## 7. Work breakdown

Ordered. Each milestone is mergeable on its own. Later ones depend on earlier ones. Repository names are the GitHub repositories that hold the change.

### M0. Decisions

No pull request. Alex answers the open questions in section 9 that block M1, in particular catalog and repository names, whether the ghcr image pull stays, and whether a laptop without a GPU is a supported "running" host.

### M1. Mimir: a developer catalog and a test client

Repository: `Ethicompass/mimir`. May be configuration only, if the admin API is enough. A code change is required only if publishing or listing is broken against the contract.

Acceptance:

- An administrator can create a catalog and assign two repositories with the existing routes.
- A publisher can `vitruvio dist push https://<host>/<repository> --tag latest` and `POST /api/v1/publications` for a fixture artifact.
- A client key for that catalog can `GET /api/v1/catalog` and receive `pullUrl`, `version`, and `digest`.
- `GET /v2/<repository>/manifests/latest` with the OCI token returns the manifest. A version tag other than `latest` returns `404`.
- Rotate and revoke cause the next pull to fail with `401`.
- A key with no catalog assignment receives `403` on the token route.
- No new public route. No device flow.

Tests: extend `tests/integration/oci-distribution.test.ts` and `tests/contract/client-api.test.ts` only if a code change is required. If the milestone is operational, record the test-client procedure in the Mimir repo's operations doc, without a live key.

### M2. Publish governed Yield and Lens brains to Mimir

Repositories: `Ethicompass/yield`, `Ethicompass/lens`. Vitruvio itself should not need a change; its login and pull commands already exist.

Acceptance:

- Each product has a brain whose `auth status` reports a trust root. For Lens this is a new genesis or a migrate into a governed brain, not a flag on the current ungoverned brain.
- The brain is pushed to the Mimir repository from M1 under `latest`, and the catalog digest matches `vitruvio dist` output.
- A clean Vitruvio install can `plan-pull`, `pull`, `brain verify`, and `auth status` using only the client key.
- The ghcr release line is left intact for the teams that already pin `v0.N` or semver tags. Mimir is an additional publication, not a deletion.
- The documentation brain is not referenced as a run `kb_ref`.

Tests: the publish is a manual, reviewed release on each repo's existing brain maintenance path, plus a scripted pull from a clean directory in CI only if a test key is available as a CI secret. Do not put a production key in a workflow log. Prefer a staging Mimir if one exists; none was found in this investigation.

### M3. `proof login`, `proof whoami`, `proof logout`, `proof pull` for brains

Repository: `Ethicompass/proof-headless`.

Acceptance:

- Commands match section 4, including `--json` and stderr for operator text.
- Registry origin comes from `--registry` or `registry.toml`, never from a constant.
- The API key is not in `secrets.env`, not in `registry.toml`, and not in process arguments. A test inspects the argv of the Vitruvio subprocess.
- Re-running `proof pull` with an unchanged digest does not call `dist pull`.
- A null `trust_root` fails the pull unless `--allow-ungoverned`.
- `publish = false` on the local project.
- `brains.lock` updates only after `brain verify` succeeds.
- Unit tests fake the catalog HTTP response and the Vitruvio runner, the same way `tests/test_pin.py` fakes the registry. No network in the default pytest mark.

### M4. `proof pull --images` and `proof login --ghcr`

Repository: `Ethicompass/proof-headless`.

Acceptance:

- `--images` runs `stack pin` for `--channel` (default `release`) and pulls those digests, without starting the stack.
- A missing Docker login produces the stderr in section 4 and a non-zero exit. The brain lock is untouched.
- The ghcr token is passed with `--password-stdin` and is absent from argv.
- `proof pull` with no flags runs brains and images. `--brains` and `--images` narrow it.
- Existing `proof stack pin` tests still pass. Appliance-marked tests stay excluded from the default run.

### M5. `proof init` and `proof skills install`

Repository: `Ethicompass/proof-headless`. Small doc change in the README and `docs/commands.md` so the new commands are findable. `install.sh` epilogue gains the `proof init` line without embedding the origin.

Acceptance:

- `init` is idempotent across the steps in section 5.1.
- Missing Docker, missing GPU, and missing `~/.local/bin` on `PATH` are warnings or errors as section 4 states, and the command says which steps it skipped.
- Non-interactive: key from stdin or `MIMIR_API_KEY`. A key in the environment is not copied into a file by `proof` beyond Vitruvio's store, and is not printed.
- `proof skills install` delegates to `vitruvio skills install` and fails with a clear message when Vitruvio is absent.
- README still does not claim a client, a model, or a default Mimir host.

### M6. End-to-end from a clean machine

Repository: `Ethicompass/proof-headless` for the script and the doc; the run itself uses Mimir and ghcr.

Acceptance, on a Linux VM and, if a Mac is available, on macOS, both with Docker and without relying on a previous `~/.proof`, `~/.config/proof`, or `~/.local/bin/vitruvio`:

1. Run `install.sh` from the release the milestone is testing.
2. `proof init --registry <origin>` with a test client key and a read-only ghcr token.
3. Confirm `proof whoami` prints no secret.
4. Confirm both brains verify and are governed.
5. `proof stack up` reaches healthy on loopback (`proof doctor --no-models --stack`).
6. Rotate the test key in Mimir. `proof pull` fails with `invalid_api_key` and does not replace `brains.lock`.
7. `proof login` with the new key, then `proof pull` reports up to date.
8. `proof logout`, then `proof pull` fails closed.
9. Revoke the test key.

GPU and a full `proof run queue` stay on the DGX runbook. They are not part of this end-to-end. If Alex requires a workload in the clean-machine test, that is a DGX (or any NVIDIA Linux host) added as a second scenario, using `examples/bundle-rehearsal`, which has no brain.

The default CI command remains `uv run pytest -q -m "not appliance"`. The clean-machine script is manual or a scheduled job with secrets, not a pull-request job, for the same reason Vitruvio's ghcr check is `workflow_dispatch`: it needs credentials and it mutates a registry.

## 8. Test plan

| Layer | Where | What |
|---|---|---|
| Unit | `proof-headless` `tests/` | Catalog parsing, digest skip, governed refusal, argv has no token, lock file not updated on failure, `--json` shapes. Fake HTTP and a fake `vitruvio`. |
| Unit | `mimir` existing Vitest | Only if M1 changes code. Token stays pull-only. Revoke rejects the next request. |
| Contract | a recorded fixture | One sanitized `GET /api/v1/catalog` body (no key) checked in as a test fixture so the CLI parser does not drift from the fields `customer-catalog.service.ts` returns: `catalogIds`, `repository`, `version`, `digest`, `pullUrl`. |
| Integration | optional `appliance` mark | `proof pull --images` against a local registry, not ghcr. |
| Manual release | yield, lens | Governed pull from Mimir on a clean Vitruvio, `brain verify`, `auth status`. |
| End to end | section 7, M6 | Clean home directory, Linux, and macOS when a machine exists. Includes rotate, logout, revoke. |
| Regression | existing suite | `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q -m "not appliance"` on `proof-headless`. |

Negative cases the unit tests must include: `401`, `403`, catalog entry whose digest does not match the pulled manifest, ungoverned brain, Vitruvio missing, Docker missing, daemon down, `latest` moved, second `init` with the same digests, key on the command line rejected.

## 9. Risks

| Risk | Why it is real | Mitigation in this plan |
|---|---|---|
| Lens cannot be "made governed" in place. | Vitruvio's onboarding doc: governance is fixed at genesis. Lens's access doc: the published brain is ungoverned. | New governed publication. `proof pull` refuses the old one. |
| Yield's brain may also be ungoverned. | The docs do not say which, and the artifact was not pulled. | Same gate. M2 checks `auth status` before calling the milestone done. |
| Developers still need ghcr. | Images are private there. Mimir's publication check rejects multi-arch indexes. A Mimir key does not imply a GitHub identity. | Separate `read:packages` credential. Do not block brain pull on it. |
| `latest` hides the version Yield and Lens already publish. | Customer `pullUrl` is always `:latest`. Older digests are specified to 404. | Store catalog `version` and `digest` in `brains.lock`. Abort if the pulled manifest digest differs. |
| A 15-minute token plus revocation-on-every-request. | A long pull of a large brain can be cut if the key is rotated mid-transfer. | Surface the error and leave the previous brain. Document that rotate aborts in-flight pulls. Do not lengthen the token in this plan. |
| Two brains get confused. | The documentation brain and the bundle brain are both "the Yield brain" in conversation. Yield's access doc distinguishes them. | `proof pull` writes under `$PROOF_HOME/brains` and does not push to port 5051. Bundle load stays the only writer of the local registry. |
| ADR 0001 violation by convenience. | Hardcoding the Railway host would make this repository about one deployment. | Origin is a flag and a mode-600 profile. This plan is the place the host is written down. |
| `install.sh` and Vitruvio both install uv and both use `~/.local/bin`. | Order is safe if `proof init` runs after `install.sh`. A developer who only clones the repo and runs `uv sync` never hits `install.sh`. | `proof init` checks for `vitruvio` and for `proof` on `PATH`, and prints the installer line when `proof` was installed editable and that is fine. |
| Production catalog is empty or private to publishers. | Unauthenticated discovery cannot see it, and tags/list is not evidence. | M1 is done only when a test client key lists the two repositories. |
| Apple silicon GPU story. | Models are NVIDIA vLLM. The stack images have arm64 builds. | `init` warns. Do not claim `proof models up` works on a Mac. |
| Key in the shell environment. | `MIMIR_API_KEY` helps CI and leaks via `docker inspect` if someone forwards the environment. | `proof` does not pass its environment wholesale into compose. The existing stack path already passes only named secrets. Add a test that the rendered compose environment does not contain `MIMIR_API_KEY`. |

## 10. Open questions for Alex

1. Is the invite the existing admin-issued client API key, delivered out of band? This plan assumes yes. A device flow, a one-time invite URL, or a signup needs a Mimir design that does not exist in the repository.
2. What are the Mimir repository names and the catalog name for the Yield and Lens brains? This plan suggests a catalog `developers` and repositories `yield-brain` and `lens-brain`. Nothing in production was listable to confirm or deny those names.
3. Where is the Mimir brain package? Ethicompass/mimir does not mention `ghcr.io`. Anonymous ghcr requests cannot prove a package exists. Should developers pull it at all? This plan leaves it out.
4. Do invited developers get GitHub access to the private Yield and Lens repositories (for skills and source), or only a Mimir key plus a ghcr `read:packages` token? Skills install in this plan covers Vitruvio's skills only.
5. Is a second secret (ghcr `read:packages`) acceptable for image pulls, or is routing images through Mimir required before any developer is invited? Routing images through Mimir means teaching the publication path to accept OCI indexes, which it currently rejects. This plan keeps ghcr for images.
6. Should the client see key expiry? There is no customer route that returns it. The administrator chooses it at create time. Options: leave it invisible, or add a customer `GET` that returns `expiresAt` and `clientId` and not the secret.
7. Is "running" a stack on a laptop (`proof stack up`, `proof doctor --no-models --stack`) enough, or must onboarding include `proof models up` and a rehearsal bundle? The latter needs an NVIDIA GPU, a Hugging Face token, and the gated-weight license. The DGX runbook already describes that host.
8. Who holds the governed-brain signing keys for Yield and Lens, and is the quorum greater than one? Vitruvio warns that a single `govern` key and a quorum of one cannot be recovered inside the protocol.
9. Is there a staging Mimir, or is `mimir-production-9ebe.up.railway.app` the only environment? Publishing test artifacts to production during M1 needs an explicit yes.
10. Should `proof init` default the image channel to `release` (this plan) or to `develop` (what `proof stack pin` defaults to today, per ADR 0002's note that the default stays `develop` until a promotion)? The release tags in `channels.yaml` are the ones a non-Ethicompass developer should run, if those tags are the supported line.
