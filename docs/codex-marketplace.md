# Hermetiq in Codex

## Distribution and public-directory submission

The repository catalog at `.agents/plugins/marketplace.json` points to the
complete portable package at `plugins/hermetiq`. It contains the shared build
analysis and on-premises installation skills, public brand assets, and a remote
Hermetiq Cloud MCP connection. This is a Git-backed source for users who choose
to add it. It is separate from OpenAI's reviewed universal public directory.

For a branch preview before merge:

```bash
codex plugin marketplace add Hermetiq/hermetiq-ai-plugin --ref feat/codex-marketplace-ready
```

After this change is merged, omit `--ref` to follow `main`. Select the Hermetiq
source in the Plugins Directory, install the plugin, authenticate with Hermetiq
and start a new chat. This package does not require an OpenAI API key.
Your Codex account's own plan and usage limits still apply.

## First safe prompt

> Confirm my selected Hermetiq project and the build data available to me. Do not
> change projects or configuration. Show my five most recent builds.

Hermetiq Cloud sign-in requires a real user account and access to a project.
The connection uses OAuth; the host handles authentication credentials. The
package contains no token, password, client secret or customer data. Repository
installs discover OAuth endpoints and supported scopes from the server's standard
discovery metadata. The public-submission ZIP also declares the production
authorization, token and dynamic-registration endpoints and the identity scopes
`openid`, `email`, and `profile`. The package adds no `offline_access` request;
the host controls its OAuth flow. Available server permissions still follow the
authenticated account.

Build analysis reads the selected project's available telemetry through
`https://mcp.cloud-usc1.hermetiq.io`. Some server tools can change saved
configuration; those changes need explicit current confirmation. Missing or
disabled telemetry must be reported as unavailable, not zero. An MCP connection
does not grant repository or terminal access. The optional on-premises
installation skill gives local/cloud administration guidance only when
requested; review its proposed commands and target before execution.

## Build and validate

```bash
python3 scripts/build-marketplace-zip.py --sync-repo-package --output /tmp/hermetiq-openai.zip
python3 -m unittest discover -s scripts -p 'test_*.py' -v
python3 scripts/check-codex-package.py
```

`marketplace/openai` is the source of OpenAI metadata. The sync flag refreshes
the two portable entry points; repository `mcp.json` omits the server-level
`extensions` that current Codex clients reject. The ZIP retains those required
submission settings. A normal build refuses stale generated files and incomplete
OAuth endpoints. The Codex check uses the real app server to require both skills
and the MCP connection, then installs the package in a disposable profile without
initiating OAuth. CI runs it against pinned clients. Both distributed forms use
the same shared skills, assets and license. No hooks or local MCP executable are
included.

## Public-directory status and remaining qualification

On December 8, 2026 the submission portal required a verified developer identity
before upload. This account's business-verification screen required adding and
setting a default payment method. No payment method was added and no API billing
was activated. The package has not been uploaded or submitted to the universal
directory. OpenAI Trusted Access/Daybreak is a separate defensive-security
program and does not replace marketplace publisher verification.

Once OpenAI provides an eligible no-card publisher route, the remaining steps are:

1. Upload this package under the correct verified Hermetiq publisher identity.
2. Complete the portal's real domain-ownership challenge without replacing any
   existing plugin challenge, connect OAuth and inspect the tool scan.
3. Provide a dedicated reviewer identity with synthetic data and immediate
   login. Never share Jake's account or customer telemetry.
4. Run the five positive and three negative review cases using that identity;
   the package contains planned cases, not proof they have passed. Record the
   walkthrough and provide a reviewer-accessible video URL. Company-only Drive
   links must not be represented as accessible to external reviewers.
5. Resolve blocking findings, review the actual policy attestations and submit.
   After approval, publication remains a separate step.

First-time OAuth sign-in without cached credentials and live reviewer qualification
remain unverified by the automated package checks. No support email or contact
form was sent as part of this work. An existing OpenAI support case is recorded
separately; this change does not claim that case has been resolved.

Official requirements:
[Package your plugin](https://developers.openai.com/plugins/build/plugins) and
[Upload and submit your plugin](https://developers.openai.com/plugins/deploy/submission).
