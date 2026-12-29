# Terrateam Action

The Terrateam action operates based on a work specification, called a Work
Manifest, which informs which operations it should execute.  It is capable of
the following operations:

- Terraform plan
- Terraform apply

The action is meant to be executed manually (via a `workflow_dispatch` event)
rather than automatically triggered.

## Versioning and pinning

Releases are cut from `main` and tagged `vX.Y.Z`. The tag `vX` is a moving tag.
It points at the latest stable release of that major line and moves at every
stable release.

| Pin | Behaviour | Dependabot |
|-----|-----------|------------|
| `terrateamio/action@v1` | The latest stable `v1.x.y` release. Moves at every stable release, never to a breaking change. **Recommended.** | No pull requests until a `v2` tag exists. |
| `terrateamio/action@v1.4.0` | Frozen at one release. | Pull requests for `v1.4.1`, `v1.5.0`, and so on. |
| `terrateamio/action@<commit sha>` | Frozen at one commit. | Pull requests that advance the SHA and update the comment to `# v1.5.0`. |

Recommended:

```yaml
- uses: terrateamio/action@v1
```

Recommended if your policy is to pin by commit:

```yaml
- uses: terrateamio/action@a1b2c3d4e5f6...  # v1.4.0
```

Pin to an exact tag or commit when your policy requires a frozen pin. Dependabot
raises the pull request for the next release.

### Things worth knowing about the Dependabot pins

- **Pin to a commit a release tag points at**, not to an arbitrary commit. For a
  SHA that carries no tag, Dependabot advances the pin to the head of the branch
  that contains it rather than to a release, and it removes the `# v1.4.0`
  comment instead of updating it.
- **Pin `terrateamio/action` and `terrateamio/action/fips` at the same
  precision.** Dependabot treats them as one dependency and flattens to the
  coarsest precision present, so `@v1` in one workflow and `@v1.4.0` in another
  stops both from ever updating.
- A new release produces no pull request for about three days. That is
  Dependabot's default cooldown, not a broken tag.

### Version numbers

`X` changes only on a deliberate, announced break. A new major gets a new moving
tag, so a `v2.0.0` release creates `v2` and `v1` stays at the last v1 release.
`Y` increases when a release adds functionality. `Z` increases for fixes and
internal changes. Prereleases are tagged `v1.5.0-rc.1`, are marked as
prereleases, and never move a major tag. See the Releases page for the
changelog.

### What a pin actually freezes

Pinning to a release tag or to the commit it points at freezes everything the
action runs:

- the Python payload in `terrat_runner/` and the scripts in `bin/`;
- the base image, which `Dockerfile` and `Dockerfile.fips` reference by digest
  rather than by a movable tag.

A release writes nothing into the tree, so a tag names an ordinary `main`
commit and the two are interchangeable.

A CI check called `fips-pin` enforces the digest of the FIPS base image, refuses
a line whose tag and digest disagree, and comments on a pull request when a
newer base build exists. The comment does not fail the check.

### Prebuilt images

The action builds its image from `Dockerfile` on every run, and the FIPS action
from `Dockerfile.fips`. The same images are also published prebuilt, which is
faster to pull than to build.

```text
ghcr.io/terrateamio/action:v1.4.0    # one release
ghcr.io/terrateamio/action:v1        # newest release of the v1 line
ghcr.io/terrateamio/action-fips:v1   # the same for the FIPS action
```

These track releases, so `:v1` changes when a release is cut rather than on
every merge. A prerelease publishes `:v1.5.0-rc.1` only, and never moves `:v1`.

### Verifying an image

Release images have a [Sigstore](https://www.sigstore.dev/) keyless signature
and a SLSA build provenance attestation. The image of each platform also has an
SPDX SBOM attestation. Check the signature with
[cosign](https://docs.sigstore.dev/cosign/installation/):

```bash
cosign verify \
  --certificate-identity https://github.com/terrateamio/action/.github/workflows/release.yaml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/terrateamio/action:<version>
```

Read the provenance with the same identity:

```bash
cosign verify-attestation --type slsaprovenance1 \
  --certificate-identity https://github.com/terrateamio/action/.github/workflows/release.yaml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/terrateamio/action:<version> \
  | jq -r .payload | base64 -d | jq .predicate
```

Both commands also accept `ghcr.io/terrateamio/action-fips`. Images published
before signing started have no signature, and `cosign verify` fails for them.

### Cutting a release

Run the `release` workflow from the Actions tab, on the branch `main`. The run
waits until another member of the team `core` approves it, a dry run included.
It always operates on the head of `main`. It does six things:

1. computes the version from the git tags and refuses to reuse one;
2. builds and pushes both images, tagged `vX.Y.Z` and `vX`;
3. signs both images and attaches their attestations;
4. tags the `main` commit it built. The tree is untouched, so the tag is that
   commit and nothing else;
5. moves the `vX` tag to that commit. A prerelease leaves it where it is;
6. creates the GitHub Release.

The GitHub App `terrateamio-action-release` pushes the tags and creates the
release. Its id is the variable `RELEASE_APP_ID` of the environment `release`,
and its private key is the secret `RELEASE_APP_PRIVATE_KEY`.

The FIPS base image is updated separately, by the `base-fips` workflow. Run it
when the base has to change, paste the line it prints into `Dockerfile.fips`,
and open a pull request. The `fips-pin` check validates that line.

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `TERRATEAM_INFRACOST_COMPACT_LOG` | `false` | When set to `1` or `true`, replaces the full Infracost diff JSON logged to the Actions console with a single summary line (`projects`, `prev`, `curr`, `diff` monthly costs). Useful for large monorepos where the JSON output spans hundreds of thousands of lines. The full diff JSON is still computed and sent to the Terrateam API regardless of this setting. |
| `TERRATEAM_CLOUD_RUN_ID_TOKEN` | unset | For a server on Cloud Run with IAM authentication. Set to `metadata` or `github-oidc` to send a Google ID token in `X-Serverless-Authorization` on every request that the runner makes to the server. `metadata` reads the token from the metadata server of a runner on GCE or GKE. `github-oidc` exchanges the GitHub OIDC token through Workload Identity Federation and needs `id-token: write`. The runner fetches a new token before the current one expires. In this mode, tenv downloads releases from GitHub instead of through the server. Infracost with the self-hosted pricing endpoint does not send the token: set `INFRACOST_API_KEY` to use Infracost Cloud. The `stategraph` CLI, which the `stategraph` engine runs, does not send the token either: `STATEGRAPH_API_BASE` must be a URL that accepts requests without it. |
| `TERRATEAM_CLOUD_RUN_AUDIENCE` | origin of `api-base-url` | The audience of the ID token. The default is the scheme and host of `api-base-url`. Set it when the Cloud Run service has a different URL, for example behind a custom domain. |
| `TERRATEAM_CLOUD_RUN_WORKLOAD_IDENTITY_PROVIDER` | unset | Required for `github-oidc`. The full provider name, `projects/<number>/locations/global/workloadIdentityPools/<pool>/providers/<provider>`. |
| `TERRATEAM_CLOUD_RUN_SERVICE_ACCOUNT` | unset | Required for `github-oidc`. The service account email that has `roles/run.invoker` on the service. The provider principal needs `roles/iam.serviceAccountOpenIdTokenCreator` on this service account. |
