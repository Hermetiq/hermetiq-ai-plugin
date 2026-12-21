# Hermetiq

Investigate Bazel build performance, cache misses, failures, and remote execution
with your project's Hermetiq telemetry, using the `hermetiq` build-analysis
skill. The GKE and Amazon EKS install skills are in
[Hermetiq/hermetiq-k8s](https://github.com/Hermetiq/hermetiq-k8s) under `.claude/skills/`.

## Connect

The Cloud plugin connects to https://mcp.cloud-usc1.hermetiq.io using OAuth.
Sign in with your Hermetiq account when the client requests authentication.
Cloud analytics require access to a project receiving build telemetry.
See the [Getting Started guide](https://www.hermetiq.com/docs/getting-started).

The [Bazel CI example](https://github.com/hermetiq-demo/bazel-ci-example) contains
Buildkite and GitHub Actions setup. Repository access may be required.

## Try it

- Investigate my latest failed Bazel build.
- Why did my remote cache hit rate drop?
- Explain remote execution queue time for my latest build.

The skills use the tools available from your connected deployment and distinguish
missing evidence from measured zero values. Configuration mutations require
explicit confirmation. Installation guidance may use local Git, Helm, kubectl,
Google Cloud, and Auth0 tools when you ask to install a self-hosted deployment.
Those actions can contact GitHub, Google Cloud, your Kubernetes cluster and your
Auth0 tenant; review the proposed commands and target environment first.

## Support and policies

- [Documentation](https://www.hermetiq.com/docs)
- [Support](https://www.hermetiq.com/contact)
- [Privacy policy](https://www.hermetiq.com/privacy-policy)
- [Terms of service](https://www.hermetiq.com/terms-of-service)
- [Source and installation instructions](https://github.com/Hermetiq/hermetiq-ai-plugin)

Licensed under Apache-2.0. Hermetiq names and logos remain Hermetiq trademarks.
