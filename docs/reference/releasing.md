# Publishing releases

## The server image

`.github/workflows/publish-image.yml` builds the image for both processors and publishes it when a
tag `server-v<version>` is pushed. It refuses a tag that doesn't match `version` in `Cargo.toml`, and
tags nothing unless both images run and report that version. Run by hand from the Actions tab, it
does all of that and publishes nothing.
Set a new version with `make bump VERSION=x.y.z` (see [Publishing a release](../reference/releasing.md#the-python-sdk)).

It needs setting up once:

1. On Docker Hub, create the public repository, and a personal access token with read and write
   access.
2. In the GitHub repository's Settings → Secrets and variables → Actions, add the secrets
   `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`, and the variable `DOCKERHUB_REPOSITORY`, such as
   `madproton/losscape`.

```sh
git tag server-v0.6.0
git push origin server-v0.6.0
```

## The Python SDK

`.github/workflows/publish-sdk.yml` builds the wheels and publishes them when a tag `sdk-v<version>`
is pushed. It refuses a tag that doesn't match `version` in `Cargo.toml`, and PyPI never accepts the
same version twice, so bump the version first: `make bump VERSION=x.y.z` sets it everywhere it's
written (`scripts/bump_version.py`, which can also commit it with `--commit`). Say what changed in
[What's new](whats-new.md) first. Run by hand from the
Actions tab, the workflow builds and checks the wheels without publishing, which is a good first test.

It stores no password: PyPI trusts this workflow directly. That needs setting up once, on
[PyPI's publishing page](https://pypi.org/manage/account/publishing/), as a pending publisher:

| Field | Value |
| --- | --- |
| PyPI project name | `losscape-sdk` |
| Owner | `BoyeGuillaume` |
| Repository name | `losscape` |
| Workflow name | `publish-sdk.yml` |
| Environment name | `pypi` |

Also create the `pypi` environment under the repository's Settings → Environments. Requiring a
reviewer there means every release waits for your approval.

```sh
git tag sdk-v0.6.0
git push origin sdk-v0.6.0
```
