# Invited developer onboarding: proof, Vitruvio, Mimir, Yield, Lens

Status: decisions recorded from Alex on 2026-12-14. This file is the plan. The commands and the Mimir image work land in separate pull requests. Nothing here publishes to production Mimir or to GitHub Packages.

The appliance stays generic ([ADR 0001](../adr/0001-the-appliance-is-generic-a-client-is-a-bundle.md)). The production origin is named because Alex named it. It is not a default in code, in `install.sh`, or in `channels.yaml`.

## Decisions

| # | Decision |
|---|---|
| 1 | The invite is an admin-issued Mimir `clientId` and client API key, handed over out of band. No device flow and no invite link. |
| 2 | Product brains are the GitHub container packages named below. Runtime images move to Mimir; developers get no ghcr credential. |
| 3 | `proof init` does not serve models. No NVIDIA GPU and no Hugging Face token on this path. `proof models` stays as it is for the appliance. |
| 4 | Alex signs governed brains on his own computer. One signer, quorum 1. CI never holds the signing key. |
| 5 | There is no staging Mimir. Tests and CI use a local Mimir or fakes. They do not call `https://mimir-production-9ebe.up.railway.app`. |
| 6 | `proof init` / `proof pull` pin the `release` channel. Public images (MinIO, Valkey, `registry`, Python) stay on their upstream registries. The five Yield and Lens images are pulled from Mimir. |

## Verified packages

Looked up on 2026-12-14 with `gh api --method GET /orgs/Ethicompass/packages/container/<name>` and `.../versions`. `GET /orgs/Ethicompass/packages?package_type=container` returns HTTP 400 for this token. `package_type=docker` returns an empty list. Direct GET by name works. Repository package lists (`/repos/Ethicompass/{yield,lens,mimir}/packages`) return 404. The three brains are organization packages with `"repository": null` and `"visibility": "internal"`.

| Package | Newest tag | Digest of that tag | Updated |
|---|---|---|---|
| `ghcr.io/ethicompass/yield-brain` | `0.4.11` | `sha256:6379c107f3d686038b895393c880465a4b1bd55610d4e32026731bb39032206d` | 2026-11-03 |
| `ghcr.io/ethicompass/ethicompass-lens` | `v0.18` | `sha256:924e22a073a853ba244d8696214c981ce668868bfc773359e691c1afd0e876f7` | 2026-10-21 |
| `ghcr.io/ethicompass/mimir-brain` | `latest` | `sha256:3b33204b5652bf9a5164fd7b1453ddfe0a07cbf8acd778df1ef7f39a95959a5c` | 2026-12-12 |

`yield-brain` also has `0.4.10` down to `0.1.0`. `ethicompass-lens` also has `v0.17` down to `v0.2`, and a bare `v1` (2026-09-03) which the Lens docs say to ignore. `mimir-brain` also has `vitruvio-preflight` (2026-10-13). That tag is Vitruvio's registry probe, not the brain.

`GET /orgs/Ethicompass/packages/container/<name>` returned **404 Package not found** for `yield-api`, `yield-driver`, `yield-compute`, `lens-api`, and `lens-run`. The same token could read the three brain packages. The image names are still the ones the repositories publish: Yield's and Lens's `.github/workflows/images-develop.yml` and `release-please.yml` push `ghcr.io/ethicompass/yield-{api,driver,compute}` and `ghcr.io/ethicompass/lens-{api,run}`, and `channels.yaml` pins the release tags below. A ghcr manifest fetch with this token was `403 DENIED`, so this lookup cannot prove the image packages are absent. Alex copies whatever those workflows last pushed.

Release tags `proof pull` will ask Mimir for, from `src/proof_headless/stack/channels.yaml`:

| Image | Release reference today | Mimir reference after the move |
|---|---|---|
| yield-api | `ghcr.io/ethicompass/yield-api:0.1.14` | `<mimir-host>/yield-api:0.1.14` and `:latest` |
| yield-driver | `ghcr.io/ethicompass/yield-driver:0.1.12` | `<mimir-host>/yield-driver:0.1.12` and `:latest` |
| yield-compute | `ghcr.io/ethicompass/yield-compute:0.1.16` | `<mimir-host>/yield-compute:0.1.16` and `:latest` |
| lens-api | `ghcr.io/ethicompass/lens-api:0.1.11` | `<mimir-host>/lens-api:0.1.11` and `:latest` |
| lens-run | `ghcr.io/ethicompass/lens-run:0.1.13` | `<mimir-host>/lens-run:0.1.13` and `:latest` |

`<mimir-host>` is the host of the registry URL passed to `proof login`. For production that host is `mimir-production-9ebe.up.railway.app`.

Brain repositories the CLI pulls, tag `latest`, because that is the tag Mimir's customer gateway serves:

| Brain name in the local project | Mimir repository |
|---|---|
| `yield` | `yield-brain` |
| `lens` | `ethicompass-lens` |
| `mimir` | `mimir-brain` |

## Governance

A ghcr blob pull of these packages was denied (`403`), so the trust root inside each snapshot was **not** read. What is known without the bytes:

- Lens `docs/brain/access.md` states that the Lens documentation brain is ungoverned. Vitruvio cannot add governance to that same brain later (`docs/onboarding/governed-or-ungoverned.mdx` in getsfumato/vitruvio).
- Yield `docs/brain/access.md` and `docs/brain/maintenance.md` tell the reader to run `auth attribution` when the brain is governed, and not to call an ungoverned brain signed. They do not say whether tag `0.4.11` is governed.
- Nothing in Ethicompass/mimir states whether `mimir-brain:latest` is governed.

`proof pull` refuses a brain whose `vitruvio auth status` reports a null `trust_root`, unless `--allow-ungoverned` is passed. Publishing a governed copy is Alex's manual step, below. The CLI does not sign.

## What the developer runs

`proof` itself still comes from `install.sh`. Then:

```sh
proof init \
  --registry https://mimir-production-9ebe.up.railway.app \
  --client-id <client-uuid> \
  --actor <alex-issued-identity>
```

The API key is prompted with the terminal echo off, or read from `MIMIR_API_KEY` when there is no terminal. It is not a flag.

`proof init` is idempotent. It installs Vitruvio when `vitruvio` is missing (`https://vitruvio.sh/install.sh`, extra `keyring`), stores the credential, pulls the three brains, and pins and pulls the `release` images. It does not start the stack and it does not run `proof models`.

```sh
proof login --registry https://mimir-production-9ebe.up.railway.app --client-id <uuid> --actor <id>
proof whoami
proof pull                 # brains and release images
proof pull --brains
proof pull --images
proof logout
proof stack up             # existing command, after the lock points at Mimir
```

`proof whoami` prints the registry host, the client id, the actor, and `key: present` or `absent`. It never prints the key.

Logout deletes the local key and the Docker credential-helper entry for that host. It does not revoke the key at Mimir. Revocation stays `DELETE /api/v1/clients/{clientId}/api-key` with an administrator session.

## Credential storage

| Secret | Where | Never |
|---|---|---|
| Mimir API key | `$PROOF_HOME/mimir.key`, mode 600 | `secrets.env`, `registry.toml`, argv, logs, evidence |
| Client id, actor, registry URL | `$PROOF_HOME/registry.toml`, mode 600 | a container |
| Docker's view of the key | `docker-credential-proof`, which reads `mimir.key` | Docker's `auths` base64 store |

`proof login` sets `credHelpers` for the Mimir host (and `https://` plus that host) to `proof`, and installs `docker-credential-proof` on `~/.local/bin`. Docker and `docker buildx imagetools` then ask the helper. The helper returns the client id and the API key as the Basic pair Mimir's token route already accepts. Docker exchanges that for the 15-minute pull token. The long-lived key is not placed on a command line.

Vitruvio is given `VITRUVIO_REGISTRY_USERNAME` and `VITRUVIO_REGISTRY_TOKEN` in the environment of that one subprocess, which is the precedence in Vitruvio ADR 0007. The values are stripped from any output `proof` prints. They are not copied into `secrets.env`, so Compose cannot substitute them into a container.

## Brains

Under `$PROOF_HOME/brains`, one Vitruvio project `proof-brains`. Each brain is added with `--reference <host>/<repository> --no-publish`, so a later `dist push` is refused.

For each repository in the catalog:

1. `GET /api/v1/catalog` with `Authorization: Bearer <api key>`.
2. If `brains.lock` already has that digest, run `brain verify` locally and skip the transfer.
3. Otherwise `dist plan-pull <host>/<repository> --tag latest`, then `dist pull`, then `brain verify`, then `auth status`.
4. Refuse a null `trust_root`.
5. Write `brains.lock` only for a brain that verified.

These are documentation brains. They are not pushed to the local `registry:2` on port 5051, and they are not a run's `kb_ref`. A bundle's brains still go through `proof bundle load`.

## Images

`proof pull --images` reads the `release` channel (or `--channel develop` if asked; the default is `release`). References that start with `ghcr.io/ethicompass/` are rewritten to `<mimir-host>/<repository>:<tag>`, keeping the tag from `channels.yaml`. The other images are left alone. `proof stack pin`'s resolver (`docker buildx imagetools inspect`) resolves them, the lock is written to `$PROOF_HOME/appliance.lock` as `reference@digest`, and each image is `docker pull`ed. `proof stack up` then uses that lock.

`proof stack pin` with no profile still resolves `channels.yaml` as written, which is ghcr. That remains the appliance path until Alex points the appliance at Mimir too. A developer refreshes images with `proof pull`, not with a bare `proof stack pin`, or the lock would name ghcr again.

## Mimir work

Customer auth does not change: one active API key, pull-only OCI token, 15 minutes, checked again on every request, revoke and rotate immediate.

What has to change so the images can move:

- Accept an OCI index (`application/vnd.oci.image.index.v1+json`) and a Docker manifest list (`application/vnd.docker.distribution.manifest.list.v2+json`), and a Docker image manifest (`application/vnd.docker.distribution.manifest.v2+json`), in addition to an OCI image manifest. Publication today requires `config` and `layers`, which an index does not have.
- Remember the tag used on `PUT /v2/<name>/manifests/<tag>` (the release tags above, and `latest`).
- `GET` of that tag, of `latest`, of `publication.version`, and of the publication digest returns the manifest.
- `GET` of a child manifest digest referenced by the current index, and `GET` of the config and layer blobs of that child, succeed. Without the child manifests a multi-arch `docker pull` stops after the index.
- A tag or digest that is not the current publication still returns `404 MANIFEST_UNKNOWN`.
- The client token stays pull-only. Harbor stays private.

Tests for that behavior run against a local Mimir, never production.

## What Alex does by hand

No pull request in this repository performs these steps. CI does not have the signing key.

### 1. Signing key, once

On your computer:

```sh
ssh-add ~/.ssh/id_ed25519
vitruvio auth keys
```

The `SHA256:` fingerprint is what `--sign-with` takes. Quorum 1, and you are the only `govern` holder. Vitruvio will warn that losing this key freezes governance. There is no recovery inside the protocol. Keep the private key on this computer. Do not put it in GitHub Actions.

### 2. Governed brains

For each of `yield-brain` (`0.4.11`), `ethicompass-lens` (`v0.18`), and `mimir-brain` (`latest`):

```sh
vitruvio --actor <you> dist pull ghcr.io/ethicompass/<repository> --tag <tag>
vitruvio --actor <you> brain verify
vitruvio --actor <you> auth status
```

Read `trust_root`.

- If it is null, this brain cannot be declared governed in place. `brain migrate --to <new>` into a governed destination, or `brain init --governed --sign-with <fingerprint> --govern-quorum 1`, and carry the content across with the Vitruvio migrate or reconcile flow you choose. The Lens brain is in this case according to its own docs. Do not publish `vitruvio-preflight` as `mimir-brain`.
- If `trust_root` is set, you may push that snapshot.

Push to production only when you mean to, with your publisher key (HTTP Basic, administrator id and publisher key), not with a developer client key:

```sh
vitruvio registry login mimir-production-9ebe.up.railway.app \
  --username <administrator-id> --token-stdin
vitruvio dist push \
  mimir-production-9ebe.up.railway.app/<repository> --tag latest
```

Then `POST /api/v1/publications` with that repository and the digest Mimir returned, as the Mimir publish skill describes. Assign the repository to the catalog the developer client can read (`PUT /api/v1/catalogs/{catalogId}/repositories/{repository}`).

Create the client with `POST /api/v1/clients` (`name`, `catalogIds`, `expiresAt`, `Idempotency-Key`). The response contains the API key once. Send the `clientId` and the key to the developer. You cannot read the key back.

### 3. Images

You need a ghcr login. Developers do not. For each release image:

```sh
docker pull ghcr.io/ethicompass/yield-api:0.1.14
docker tag ghcr.io/ethicompass/yield-api:0.1.14 \
  mimir-production-9ebe.up.railway.app/yield-api:0.1.14
docker tag ghcr.io/ethicompass/yield-api:0.1.14 \
  mimir-production-9ebe.up.railway.app/yield-api:latest
docker push mimir-production-9ebe.up.railway.app/yield-api:0.1.14
docker push mimir-production-9ebe.up.railway.app/yield-api:latest
```

Repeat for `yield-driver:0.1.12`, `yield-compute:0.1.16`, `lens-api:0.1.11`, and `lens-run:0.1.13`. Push the index, not a single-architecture retag that drops the other platform. Then publish each digest through `POST /api/v1/publications` and assign the repository to the same catalog. Confirm with a test client key that `GET /v2/<name>/manifests/<release-tag>` returns the index, and that a child manifest digest from that index also returns.

Do this only after the Mimir change that accepts indexes is deployed. This plan does not deploy it.

### 4. Check

On a clean machine, with the test client key:

```sh
proof init --registry https://mimir-production-9ebe.up.railway.app \
  --client-id <uuid> --actor <identity>
proof whoami
proof stack up
proof doctor --no-models --stack
```

Rotate the test key afterwards if it was only for the check. `proof pull` must fail with `invalid_api_key` and leave `brains.lock` in place until `proof login` with the new key.

## Tests

| Where | What |
|---|---|
| `proof-headless` unit tests | Reference rewrite, catalog parsing, governed refusal, key absent from argv and from `registry.toml`, `whoami` redacts, second pull skips an unchanged digest. No network. |
| `mimir` Vitest | Index publication, tag GET, child manifest GET, child blob GET, pull-only token. Local database. |
| Not in CI | Any call to production Mimir, any `docker push` to ghcr, any brain publish. |

The default proof check stays `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q -m "not appliance"`.
