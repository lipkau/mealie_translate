# Releasing

Changes to the shipped image need one release label. Review what the change means for existing
deployments before choosing a level.

| Label           | Use it for                                                                 |
| --------------- | -------------------------------------------------------------------------- |
| `release:patch` | Compatible fixes and maintenance                                           |
| `release:minor` | Compatible new features                                                    |
| `release:major` | Changes that require users to change an existing deployment or integration |

Explain the compatibility impact in the PR and apply the label before merging. Leave the PR
unlabeled and ask if the level is unclear. Replace Renovate's `release:review` marker with a
compatible level after review. Use a squash or merge commit so CI can match the commit to its PR.

CI checks the labels on the PR and again before publishing from `main`. On success, the release
job uses the highest level among unpublished shipped changes, creates the Git tag and promotes
the digest built on `main`. The Git tag lists the PR classifications. Exact release tags keep
their digest on retries.

If CI rejects a label, correct it on the PR and rerun the failed jobs. When a missing label
blocks several merged PRs, correct the labels and rerun the newest blocked `main` run. An
unmatched shipped commit needs a reviewed baseline tag on `main` and an approved default-branch
CI run. See [Docker Image Strategy](DOCKER_IMAGE_STRATEGY.md) for the tags users can pull.
