# Docker Image Strategy

This document explains when and how Docker images are built
in the Mealie Recipe Translator project.

## Image tags

| Build                   | Image tags                          |
| ----------------------- | ----------------------------------- |
| Pull request            | `pr-<number>` and `sha-<commit>`    |
| Successful `main` build | `main`, `latest` and `sha-<commit>` |
| Versioned release       | `vX.Y.Z`, `X.Y.Z`, `X.Y` and `X`    |

The image job builds for amd64 and arm64 after the required checks pass. On `main`, those checks
include integration tests. `latest` follows successful builds of `main`. Pin an exact
`vX.Y.Z` release to stay on that version, or a digest to pin the exact build.
CI builds fork PRs without pushing an image.

[Releasing](RELEASING.md) explains how CI checks labels and promotes the tested digest.

## Image cleanup

Preview images, including superseded previews, are eligible for deletion seven days after
publication. The next successful daily cleanup removes them. Cleanup also applies the shared
retention rules to older `main` builds and protects `main`, `latest`, release tags and legacy
`dev` tags. Manual cleanup runs default to dry run.

## Supply-Chain Attestation

All images are built with:

- **SLSA provenance** (`provenance: mode=max`): records builder, source, and
  build instructions.
- **SBOM** (`sbom: true`): a Software Bill of Materials.

Inspect with:

```bash
docker buildx imagetools inspect ghcr.io/lipkau/mealie_translate:latest
```

## Concurrency

A push to a PR cancels its previous CI run. Main publishing, release promotion and cleanup
share a queue.

## Related Documentation

- [CI/CD Architecture](CI_CD_ARCHITECTURE.md): full pipeline overview
- [Docker Guide](DOCKER.md): container usage and deployment
- [Development Guide](DEVELOPMENT.md): local development setup
