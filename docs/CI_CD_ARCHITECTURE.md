# CI/CD Pipeline Architecture

This repository tests its code and publishes its container image. It doesn't deploy:
the deployment lives in `lipkau/docker.config`, which pins the image by digest.

## Workflows

### 🔍 Continuous Integration - `.github/workflows/ci.yml`

**Triggers**: pull requests to `main`, pushes to `main`, and manual runs.

| Job                          | What it does                                                             |
| ---------------------------- | ------------------------------------------------------------------------ |
| Release classification       | Checks shipped changes for an explicit release label                     |
| Markdown Lint and Format     | Biome on all Markdown                                                    |
| Code Quality & Test Coverage | Linting, then unit tests with coverage                                   |
| Unit Tests (matrix)          | Unit tests on each Python version in the job's matrix                    |
| Integration Tests            | On pushes, and on PRs labeled `run-integration-tests`                    |
| Dockerfile Testing Target    | Builds the `testing` stage, then runs `tests/smoke.sh` on the image      |
| Image                        | Builds and pushes the image once the checks above pass                   |
| Release image                | Creates a version and promotes the digest already built on `main`        |
| CI result                    | Fails if any other job failed; the one check the `main` ruleset requires |

The `Image` job uses the shared
[container-image](https://github.com/lipkau/gh-tools/tree/main/actions/container-image) action.
[Docker Image Strategy](DOCKER_IMAGE_STRATEGY.md) lists the tags each build gets.

A new push to a PR cancels the PR's running CI. Main publication, release promotion and cleanup share a queue. When you add a job, add it to `CI result`'s `needs`.

### 🧹 Image Cleanup - `.github/workflows/image-cleanup.yml`

Runs daily and on manual request. Previews are eligible for deletion seven days after publication.
See [Image Cleanup](DOCKER_IMAGE_STRATEGY.md#image-cleanup).

### 🔒 Security Scanning - `.github/workflows/security.yml`

**Triggers**: after CI on `main`, monthly, manual.

- **Python Code Security**: static analysis with CodeQL
- **Python Audit**: bandit and pip-audit, in a job of its own because it installs packages
- **Docker Security Scan**: Trivy scan of the latest validated `main` image
- **Security Summary**: one report across the scans

See [Security Architecture](SECURITY_ARCHITECTURE.md).

## Dependency Updates

Renovate (`renovate.json`) extends the shared preset in `lipkau/gh-tools`. It opens one PR on
Monday mornings for all minor and patch updates that are at least 3 days old. Majors wait for
approval in the Dependency Dashboard issue.

## Integration Testing

Integration tests run on every push and on PRs labeled `run-integration-tests`.
They read their configuration from environment variables.

## Permissions

| Job                  | Permissions                                                 |
| -------------------- | ----------------------------------------------------------- |
| Image                | `contents: read`, `packages: write` (push to GHCR)          |
| Python Code Security | `contents: read`, `security-events: write`, `actions: read` |
| Docker security scan | `contents: read`, `security-events: write`, `actions: read` |

A job that installs packages gets `contents: read` only, because their code could use the job's token.

Security scans upload SARIF to the Security tab. Without GitHub Advanced Security the upload fails
quietly (`continue-on-error: true`), and the reports stay available as workflow artifacts.

## Releasing

CI publishes versions for classified shipped changes on `main`. See [Releasing](RELEASING.md).

## Troubleshooting

### CI failures

- Check test output in the test matrix job.
- Review linting errors in the code quality job.
- Check that the `testing` stage builds in the Dockerfile Testing Target job.

### Image not published

- The `Image` job only runs when the jobs it needs passed.
- Check that each shipped change has a valid release label.
- A PR from a fork is built but not pushed.
