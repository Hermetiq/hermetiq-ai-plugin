# Hermetiq for Claude

Investigate Bazel build performance and reliability using your project's
recorded Hermetiq Cloud telemetry. This directory is the Cloud analytics
bundle submitted to the Claude Directory.

Sign in to Hermetiq through the connector's OAuth flow. You need a Hermetiq
account and access to a project with recorded build telemetry. Available
diagnostics depend on project permissions and the telemetry enabled.

## Examples

- Investigate my latest failed Bazel build.
- Why did my recent builds miss the remote cache?
- Look for evidence of flaky tests across my recent builds.

The bundle includes one analysis skill and the Hermetiq Cloud MCP connection
at `https://mcp.cloud-usc1.hermetiq.io`. It contains no hooks, local MCP
servers, installation scripts, or GKE provisioning skill. It does not read
credentials from local files. Configuration mutations exposed by the MCP
server require an explicit request and immediate human confirmation.

The service processes the tool inputs needed for each request and retains
service records, including saved investigations and audit metadata. See the
privacy policy for Hermetiq's data practices. This bundle does not request
conversation history or send it to another service.

- [Documentation](https://www.hermetiq.com/docs)
- [Getting started](https://www.hermetiq.com/docs/getting-started)
- [Support](https://www.hermetiq.com/contact)
- [Privacy policy](https://www.hermetiq.com/privacy-policy)
- [Terms of service](https://www.hermetiq.com/terms-of-service)

The full plugin is available in [`plugins/hermetiq`](../../plugins/hermetiq/).
Both skills are generated from the same [upstream source](../../README.md#updating-the-skill).
