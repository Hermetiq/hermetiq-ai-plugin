# Hermetiq AI Plugin

Give your AI agent Bazel expertise backed by real build data from [Hermetiq](https://hermetiq.com).

The Claude Code plugin bundles a connection to the Hermetiq MCP server and the
**[`hermetiq`](plugins/hermetiq/skills/hermetiq/SKILL.md)** skill, which analyzes
build performance, cache misses, failures, and Buildbarn infrastructure using
your project's telemetry.

Installing Hermetiq yourself? The GKE and Amazon EKS install skills live with the
Helm charts in [Hermetiq/hermetiq-k8s](https://github.com/Hermetiq/hermetiq-k8s), in
[`.claude/skills/`](https://github.com/Hermetiq/hermetiq-k8s/tree/main/.claude/skills), so they match the charts and
docs you install from. Claude Code loads them when you run it in a clone of that
repository.

Claude Desktop chat and Codex can use the same skill through the manual setup below.

[Claude Code](#install-in-claude-code) · [Claude Desktop chat](#install-in-claude-desktop-chat) · [Codex](#manual-setup-in-codex) · [Upgrading](#upgrade-to-the-latest-version) · [Usage](#usage) · [Developer validation](#developer-validation)

## Marketplace packages

The `plugins/hermetiq` folder includes manifests for Claude and Cursor. The
Cursor catalog is `.cursor-plugin/marketplace.json`. OpenAI-specific manifests
are kept in `marketplace/openai/` so Claude does not load another host’s OAuth
settings. Build the ZIP for the OpenAI directory shared by ChatGPT and Codex
with `python3 scripts/build-marketplace-zip.py --output hermetiq-openai.zip`.
Public directory inclusion requires each marketplace's review and approval.
These package files alone do not mean the plugin is listed.

For the ready-to-run Buildkite and GitHub Actions starter, see
[hermetiq-demo/bazel-ci-example](https://github.com/hermetiq-demo/bazel-ci-example)
(repository access may be required).

## Capabilities

- **Diagnose slow builds** — find critical-path bottlenecks, regressions, and parallelism gaps
- **Investigate cache misses** — explain recorded miss reasons and recommend targeted fixes
- **Diagnose failures** — investigate failed or flaky tests and remote execution environment errors
- **Improve remote execution** — recommend queue, worker-sizing, and cost improvements from available evidence
- **Debug infrastructure** — investigate Buildbarn storage, scheduler, and worker fleet health
- **Audit configuration** — review `.bazelrc` flags, hermeticity, and build graph patterns
- **Explain change impact** — find the targets and tests a commit range impacts, why, and whether CI ran them
- **Track trends** — compare builds across time periods, repositories, and branches

## Prerequisites

### Build analysis

Access to a Hermetiq Cloud or self-hosted project receiving Bazel Build Event
Protocol (BEP) events. For Cloud, sign in at
[dashboard.hermetiq.io](https://dashboard.hermetiq.io); for self-hosted deployments,
use your deployment's dashboard and MCP endpoint.

Some investigations need additional data: cache-miss details require cache-event
telemetry, profile analysis requires captured Bazel profiles, and remote-action
details and parallelism require completed action logging. Infrastructure health
needs metrics; live configuration inspection needs Kubernetes access from the
server. Cost analysis is available only on deployments exposing the Cloud/OpenCost
capability. The skill reports unavailable tools or missing telemetry explicitly.

### Self-hosted installation

The GKE and Amazon EKS install skills are in the
[Hermetiq Helm chart repository](https://github.com/Hermetiq/hermetiq-k8s) under `.claude/skills/`, beside
the installation guide they follow. A new installation does not need an
existing project with build telemetry.

## Install in Claude Code

Already installed? See [Upgrade to the latest version](#upgrade-to-the-latest-version).

Run these slash commands one at a time in a Claude Code terminal session. When
the plugin details open, choose the installation scope and complete the install:

```text
/plugin marketplace add Hermetiq/hermetiq-ai-plugin
/plugin install hermetiq@hermetiq
/reload-plugins
```

Claude Code plugins also work in the desktop app's **Code** tab; use its plugin
browser as described in the [Claude Code plugin documentation](https://code.claude.com/docs/en/discover-plugins).
For Desktop **chat**, follow the [manual setup](#install-in-claude-desktop-chat).

The plugin configures the MCP connection automatically. On first use, authenticate
with your Hermetiq account. Hermetiq Cloud uses OAuth 2.0 Dynamic Client
Registration through Stytch; signing in to
[the Cloud dashboard](https://dashboard.hermetiq.io) beforehand can simplify login.
If authentication fails, open `/mcp`, select the Hermetiq server, and follow the
sign-in prompts.

### Claude Directory submission

The Cloud analytics bundle for the Claude Directory is in
[`marketplace/claude-cloud`](marketplace/claude-cloud). It includes one build
analysis skill and the OAuth MCP connection, with no local execution workflow.
Its directory listing is pending submission and approval.

### Self-hosted / on-prem

The `hermetiq` plugin connects to Hermetiq Cloud (`https://mcp.cloud-usc1.hermetiq.io`).
For a self-hosted deployment, install `hermetiq-self-hosted` instead. It ships the
same skill without the Cloud MCP server:

```text
/plugin marketplace add Hermetiq/hermetiq-ai-plugin
/plugin install hermetiq-self-hosted@hermetiq
/reload-plugins
```

Then add your deployment's MCP server in your terminal:

```bash
claude mcp add --transport http --scope user hermetiq https://mcp.hermetiq.your-domain.example/
```

Copy your deployment's **exact** MCP resource URL, including its path and any
trailing slash. In the Auth0 setup covered by the installation skill, it must
match the API identifier/audience, `api.mcpResourceUrl`, and protected-resource
metadata byte for byte. See the [Auth0 setup runbook](https://github.com/Hermetiq/hermetiq-k8s/blob/main/docs/mcp-auth0-runbook.md).
Sign in through `/mcp`. See [Claude Code's MCP setup documentation](https://code.claude.com/docs/en/mcp)
for other configuration scopes.

Skill commands for this plugin use the `/hermetiq-self-hosted:` prefix, such as
`/hermetiq-self-hosted:hermetiq`. To update it, substitute
`hermetiq-self-hosted@hermetiq` in the [upgrade commands](#upgrade-to-the-latest-version).

### MCP-only setup

To configure MCP access without the bundled skills, run this in your terminal:

```bash
claude mcp add --transport http --scope user hermetiq https://mcp.cloud-usc1.hermetiq.io
```

For self-hosted deployments, substitute the exact URL described above. Authenticate
through `/mcp` in Claude Code.

## Install in Claude Desktop chat

This installs the skills and MCP connector separately for chat.

### 1. Enable code execution

Go to **Settings > Capabilities** and enable **Code execution and file creation**.
Skills are available on Free, Pro, Max, Team, and Enterprise plans; organization
policies can restrict them. See [Claude's skill setup instructions](https://support.claude.com/en/articles/12512180-use-skills-in-claude).

### 2. Add the MCP server

Go to **Settings > Connectors**, add a custom connector with this URL, and complete
sign-in:

```text
https://mcp.cloud-usc1.hermetiq.io
```

For self-hosted deployments, use the exact configured MCP resource URL, including
any trailing slash; see [Self-hosted / on-prem](#self-hosted--on-prem).

### 3. Package and upload the skills

[Download the latest skill ZIP](https://github.com/Hermetiq/hermetiq-ai-plugin/releases/latest/download/hermetiq-ai-plugin-latest.zip)
for Claude Desktop. You can upload the downloaded file directly.

To build your own ZIP from a new checkout instead, run

```bash
git clone https://github.com/Hermetiq/hermetiq-ai-plugin
cd hermetiq-ai-plugin/plugins/hermetiq/skills
zip -r -FS hermetiq.zip hermetiq/
```

Each ZIP must contain its skill folder: for example, `hermetiq.zip` contains
`hermetiq/SKILL.md`. The `-FS` option also removes obsolete archive entries when
you rebuild a ZIP from the same directory during an upgrade.

In Claude Desktop:

1. Go to **Customize > Skills**.
2. Click **+** > **Create skill** > **Upload a skill**.
3. Upload the downloaded or locally built ZIP and enable the skill.

Ask to use the skills by name, for example, "Use the hermetiq skill to analyze my
latest build." The `/hermetiq:hermetiq` namespace applies to the Claude Code
marketplace plugin.

## Manual setup in Codex

These steps add an MCP connection and standalone skills to Codex.

### 1. Add the MCP server

```bash
codex mcp add hermetiq --url https://mcp.cloud-usc1.hermetiq.io
```

For self-hosted deployments, use the exact configured MCP resource URL, including
any trailing slash; see [Self-hosted / on-prem](#self-hosted--on-prem).
Verify the connection configuration with `codex mcp list` or `codex mcp get hermetiq`.

### 2. Authenticate

In the desktop app, open **Settings > MCP servers**, find **hermetiq**, and select
**Authenticate**. Or use the CLI:

```bash
codex mcp login hermetiq
```

For Cloud, signing in to [the dashboard](https://dashboard.hermetiq.io) first can
simplify login. See the [Codex MCP documentation](https://developers.openai.com/codex/mcp).

### 3. Install the skills

For a new checkout and installation:

```bash
git clone https://github.com/Hermetiq/hermetiq-ai-plugin
cd hermetiq-ai-plugin
mkdir -p ~/.agents/skills
cp -R plugins/hermetiq/skills/hermetiq ~/.agents/skills/
```

`~/.agents/skills` is the current documented user skill location. Earlier versions
of this README used `~/.codex/skills`; if you already installed there, follow the
[upgrade instructions](#upgrade-to-the-latest-version) for your existing location
instead of creating duplicate copies. See [Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills).

### 4. Start a new Codex session

Restart Codex to load the MCP configuration. Subsequent skill-file changes are
detected automatically; restart if an updated skill does not appear.

Ask naturally or name the skill:

```text
Use the hermetiq skill to analyze my latest build
Why is remote execution queue time high this week?
```

## Upgrade to the latest version

### Claude Code

Run these commands in your terminal to refresh the marketplace and update the
installed plugin:

```bash
claude plugin marketplace update hermetiq
claude plugin update hermetiq@hermetiq
```

For a project or local installation, run from that project and add
`--scope project` or `--scope local` to the second command, matching the scope
shown by `claude plugin list`.

Restart Claude Code, or run `/reload-plugins` inside your open session, to load
the update. Check the installed version with `claude plugin list`.

Self-hosted users upgrading from 1.3.x: the `hermetiq` plugin no longer reads
`HERMETIQ_MCP_URL` and always connects to Hermetiq Cloud. Uninstall it, then follow
[Self-hosted / on-prem](#self-hosted--on-prem).

Third-party marketplaces have automatic updates off by default. To enable them,
open `/plugin` → **Marketplaces** → **hermetiq** → **Enable auto-update**.
See [Claude Code's plugin update documentation](https://code.claude.com/docs/en/discover-plugins#keep-plugins-updated).
Updates follow the marketplace's configured branch or tag; the installation
above follows `main`, while a marketplace pinned to a release tag stays on that tag.

### Claude Desktop and Codex manual installs

In **Claude Desktop**, [download or build the new ZIP](#3-package-and-upload-the-skills).
Replace the previous upload in **Customize > Skills** and enable the updated skill.

For a manual **Codex** install, update your clone on the `main` branch and
replace the installed skill contents from the repository root.

```bash
git pull --ff-only origin main
rsync -a --delete plugins/hermetiq/skills/hermetiq/ ~/.agents/skills/hermetiq/
```

If your existing installation uses `~/.codex/skills`, substitute that destination
in the `rsync` command. Save customizations elsewhere first. This command
overwrites local edits and removes files no longer shipped in the skill folder.
Restart Codex if the updated skill does not appear.

## Usage

The agent can select the relevant skill for build performance, build/test
failures, or infrastructure questions. To select a skill
explicitly in a Claude Code marketplace installation, use its plugin namespace:

```text
/hermetiq:hermetiq analyze my latest build
/hermetiq:hermetiq why did my remote actions fail with GLIBC errors?
/hermetiq:hermetiq compare this week's builds to last week
```

Or ask naturally:

```text
Why did my build take 20 minutes today?
Show me cache miss trends for the last 7 days
Which tests have been flaky this week?
Help me validate the Helm values for a self-hosted Hermetiq deployment
```

### Canonical MCP workflow examples

The build-analysis skill uses canonical tools from the connected server's
`tools/list`. When the client supports MCP prompt retrieval, it can load a matching
server prompt; retrieving a prompt supplies instructions, not investigation
results. Otherwise, the agent follows the skill's playbooks directly.

These are starting points, not complete call sequences. The linked playbooks
cover capability checks, conditional branches, and the evidence needed for a
conclusion.

| User request | Typical starting calls | Prompt / playbook |
|---|---|---|
| "Which Hermetiq projects can I inspect?" | `list_my_projects`; selection changes only on an explicit request | [Project context](plugins/hermetiq/skills/hermetiq/SKILL.md#project-build-and-invocation-context) |
| "This build URL is slow" | Extract the opaque ID → `resolve_build_or_invocation`; for a build, `get_build_details` → `get_invocation_insights` for a returned invocation | [Slow build or invocation](plugins/hermetiq/skills/hermetiq/SKILL.md#slow-build-or-invocation) |
| "Analyze this known invocation" | `get_invocation(includeCommandLine=true)` → `get_invocation_insights`; diagnose failures before performance advice, then follow the cache and remote-capacity branches | `analyze_invocation` / [playbook](plugins/hermetiq/skills/hermetiq/SKILL.md#slow-build-or-invocation) |
| "Why did this invocation miss the cache?" | `group_cache_events(hit="miss")` and `summarize_cache_events`; inspect matching events with `find_cache_events(hit="miss")` only when groups exist | `debug_cache_misses` / [cache guidance](plugins/hermetiq/skills/hermetiq/SKILL.md#cache-effectiveness) |
| "Why did this invocation fail?" | `get_invocation` → `find_actions(result="failed")`; inspect status, aggregates, and successful-retry evidence before fetching needed `get_action_execution` details | `investigate_failure` / [playbook](plugins/hermetiq/skills/hermetiq/SKILL.md#failure-or-test-failure) |
| "How was Buildbarn health over the last hour?" | `summarize_infrastructure_health(timeRange="1h")`; inspect components whose assessment is not `healthy`, using the same window, and report missing telemetry | `infra_health` / [infrastructure guidance](plugins/hermetiq/skills/hermetiq/SKILL.md#buildbarn-infrastructure) |
| "Audit Buildbarn storage configuration" | `analyze_buildbarn_storage` without a store filter → `get_buildbarn_config` using the bare configuration filename; identify stores from content, then check available geometry, topology, and runtime health | `analyze_storage_config` / [playbook](plugins/hermetiq/skills/hermetiq/SKILL.md#storage-configuration-audit) |
| "Why did my change retest X?" / "Did CI run the tests my change affects?" | `get_change_impact`; then `explain_target_impact` for one target, or `find_impacted_targets(testsOnly=true, coverage="not_executed")` for the gap; stop on `no_snapshot` | `explain_change_impact` / [change impact reference](plugins/hermetiq/skills/hermetiq/references/change-impact.md) |

For opaque IDs, branch on the resolver's `kind`: use the invocation flow for
`invocation` and stop on `not_found`. For `build`, pass its returned ID and
partition bounds unchanged to the detail call. Cache investigations must confirm
coverage before interpreting empty groups as no misses, and compare like-for-like
history before claiming an increase. Failure investigations use build logs and
test results when action rows do not explain the failure. Empty storage findings
do not establish healthy configuration.

Project scope comes from the server-resolved default or the user's saved
`select_project` preference. Analytics tools do not accept a project override;
the skill uses the current project and switches only when explicitly requested.
Read structured results from `data` and check `truncated`/`truncatedFields` before
claiming completeness. A listed tool can still report missing telemetry; missing
or incomplete evidence is not a zero measurement or a healthy verdict.

For remote-capacity analysis, completed action logging gates remote-action
details and parallelism. Available scheduler telemetry can still be inspected
when that logging is off. See the [parallelism guidance](plugins/hermetiq/skills/hermetiq/SKILL.md#parallelism-and-critical-path)
for client `--jobs` limits, worker capacity, and scale-up evidence.

ConfigSet changes require authorization for the reviewed project, files, version,
and side effects, including the confirmation required by the connected tool.
The skill preserves authorization that covers that exact action and does not
blindly retry an ambiguous mutation.

## What's included

Build-analysis skill files, relative to [`plugins/hermetiq/skills/hermetiq/`](plugins/hermetiq/skills/hermetiq/):

| File | Description |
|---|---|
| [`SKILL.md`](plugins/hermetiq/skills/hermetiq/SKILL.md) | Tool selection, playbooks, and evidence rules |
| [`references/REFERENCE.md`](plugins/hermetiq/skills/hermetiq/references/REFERENCE.md) | Data model, MCP contracts, and Buildbarn architecture |
| [`references/build-configuration.md`](plugins/hermetiq/skills/hermetiq/references/build-configuration.md) | Configuration drift, hermeticity, stamping, toolchains, and flag audits |
| [`references/bazel-optimization.md`](plugins/hermetiq/skills/hermetiq/references/bazel-optimization.md) | Bazel flags and build graph patterns |
| [`references/infrastructure-tuning.md`](plugins/hermetiq/skills/hermetiq/references/infrastructure-tuning.md) | Storage, worker, scheduler, and scaling guidance |
| [`references/change-impact.md`](plugins/hermetiq/skills/hermetiq/references/change-impact.md) | Change-impact snapshots, tools, coverage verdicts, and CI setup |
| [`SOURCE`](plugins/hermetiq/skills/hermetiq/SOURCE) | Upstream revision and SHA-256 checksum covering both published skill bundles |

## Updating the skill

Edit the upstream Hermetiq skill source. The publisher opens a pull request
with the [full skill](plugins/hermetiq/skills/hermetiq/), the shorter
[Claude Directory skill](marketplace/claude-cloud/skills/hermetiq/), and their
shared `SOURCE` record. Review the generated changes together. If guidance
needs a correction, change it upstream and republish. The MCP catalog checks,
Bazel guidance checks, and behavior evaluations run with the source.

CI checks the layout of both skill directories and compares their contents
with `SOURCE`. It refuses symlinks, unexpected files, missing files, and edits
that change the checksum. The checksum detects drift. It does not authenticate
the publisher, so review the source revision and proposed changes before merging.

## Release versioning

All Claude, Cursor, and OpenAI manifests share one version. A skill update
raises the patch version. For a minor or major release, update the manifests
together. Pull requests that change distributed files must increase the version
relative to the current base branch.

Run this command to build the manual-install ZIP from the committed files at
`HEAD` and check both published skills and all manifest versions.

```bash
scripts/build-release-zip.sh
```

For manifest version `X.Y.Z`, the script writes two identical files in
`tmp/release-vX.Y.Z/`. Keep both names on every release so the permanent
download link continues to work.

- `hermetiq-ai-plugin-vX.Y.Z.zip` pins the download to this version.
- `hermetiq-ai-plugin-latest.zip` lets GitHub serve the [latest release](https://github.com/Hermetiq/hermetiq-ai-plugin/releases/latest/download/hermetiq-ai-plugin-latest.zip).

An optional tag argument must match `vX.Y.Z`.

To publish, check out the reviewed release commit and confirm that `origin`
and the GitHub CLI point to the intended repository. The following command
builds the archive, pushes the matching tag to `origin`, and creates a GitHub
release with both ZIPs attached. It refuses to move an existing tag.

```bash
scripts/build-release-zip.sh --publish
```

## Developer validation

Use Python 3.12 from the repository root. For a pull request, compare against
an up-to-date `origin/main`.

```bash
python3 scripts/check-skill-source.py
python3 scripts/check-plugin-version.py --base-ref origin/main
python3 -m unittest discover -s scripts -p 'test_*.py' -v
npx --yes @anthropic-ai/claude-code@2.1.231 plugin validate --strict .claude-plugin/marketplace.json
npx --yes @anthropic-ai/claude-code@2.1.231 plugin validate --strict plugins/hermetiq
npx --yes @anthropic-ai/claude-code@2.1.231 plugin validate --strict marketplace/claude-cloud
```
