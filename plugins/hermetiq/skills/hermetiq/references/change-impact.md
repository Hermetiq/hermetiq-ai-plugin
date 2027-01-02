# Change impact

Reference topic for the Hermetiq plugin skill: what a change-impact snapshot
is, the five read-only tools that read it, the intent map, when to delegate
to Barn Owl, and the CI setup that produces the snapshots.

## What a snapshot is

A snapshot is the `bazel-diff` hash file and dep-edges file of one git tree,
stored once per tree hash and config fingerprint. CI uploads the head tree's
snapshot (and the base tree's when the server lacks it), then links the
invocation to the pair. Hermetiq computes the impacted targets, their
dependency and package distances, the root-cause explanation of each impacted
target, and the coverage join against the invocation's own BEP targets and
tests. The impacted set CI computed with its live Bazel is the authoritative
one for that change key (`impactSource: ci`); a set the server computed from
the pair alone is `impactSource: server`, and a changed module graph
under-approximates it.

Everything below is read-only build data: the tools carry no live-evidence
gate and list to public and assistant sessions alike. They register only on a
deployment with the target graph service; `get_change_impact` is absent on a
server without it, and so is the `explain_change_impact` prompt.

## The tools

| Tool | Call it for | Read |
| --- | --- | --- |
| `get_change_impact(invocationId)` | an invocation-level impact question, first | `snapshot.available` before anything else; `counts`; `coverage.invocation` and `coverage.build`, each with its own verdict (`covered`, `gap`, `build_failed`, `not_assessable`, `no_tests_impacted`), split non-execution counts and at most 25 nearest `gapTargets`; `distanceHistogram` (at most 16 buckets); the first 10 `directChanges`; `cacheMisses` |
| `find_impacted_targets(invocationId, ...)` | the list behind a count: `testsOnly=true, coverage=not_executed` to inspect not_run, blocked, excluded and unknown reasons, `coverage=failed` for failed impacted targets, `impact=direct` for the changes themselves, `maxPackageDistance` or `maxTargetDistance` for the nearest | rows ordered by target distance, package distance, label, each with `notExecutedReason` when a test did not run; `totalCount`, `hasMore` and `nextOffset` (20 rows by default, at most 100) |
| `explain_target_impact(invocationId, target)` | one target: the one the user named, or a failed impacted one | `rootCauses` with a `path` from the root cause down to the target; `rootCauseTotal` beside the rows, `truncated`, `searchBounded`; `removed` |
| `find_unexplained_cache_misses(invocationId)` | cache misses on targets the change did not touch: hermeticity leaks; call it when `get_change_impact` reports `cacheMisses.notImpactedChanged` above 0 | `classCounts`; only individually verified `leak` misses are findings (the previous hit ran at this change's base or head tree with matching snapshot fingerprint and captured build configuration); `unverified` includes unmatched or unchecked baselines; `baselineChecksTruncated` marks unchecked candidates due to the 25-miss budget or concurrent updates; miss totals come from the cache rollups, and misses counted there but not kept as individual events come back as `NOT_RECORDED` groups classed `not_assessable`, with no rows in `find_cache_events`; `complete` remains false without a cache-ingestion barrier, including after the invocation finishes (`cache_ingestion_unknown`) |
| `get_change_impact_trends(lookback, sections, ...)` | where uncached test time went across the project's CI invocations bound to change impact: recoverable opportunities, required-test hot spots, full-run rules and suspected unrelated failures | `summary` always (`boundInvocations`, `computedInvocations`, `time`, non-execution and failure counts) and daily `buckets`; `sections` adds `outsideTests` and `insideTests` rankings with `outsideRanking` / `insideRanking` coverage, `fullRunRules` and `outsideFailures`. `limit` caps every ranked list (20 by default, at most 100); read `truncatedFields` and `unavailableFields`. |

When `get_change_impact` fails with `no_snapshot`, or `snapshot.available` is
false, stop. `pending_snapshots` and `computing` mean the pair is still
arriving or being compared: say when to retry. `no_snapshot`, `config_mismatch`
and `failed` are CI setup gaps: give the setup below (on Hermetiq Cloud,
`get_hermetiq_setup` returns it as the `changeImpact` block). Never infer
impact from the targets the invocation built or tested, and do not call its
target-list, explain or miss tools. `get_change_impact_trends` is a separate,
project-wide scope that takes no invocation: it errors with `not_configured`
when the project has no change-impact setup, which is a CI setup step and not
a measured zero.

Readings that are expected, not contradictions:

- `executedTestsNotImpacted` is the shape of a full run; `snapshot.selection`
  says whether CI ran the full set or the impacted one. It is waste evidence
  only when CI selected.
- An impacted target whose row shows `cached: true` under `queryMode: query`:
  query mode ignores configuration and over-approximates, and the cache hit is
  Bazel confirming the target was unchanged in the configuration that built.
- `snapshot.everyTargetChanged: true` means the whole snapshot reads as directly
  changed. bazel-diff adds its seed files to every target's hash, so an edit to
  one of them does this. `snapshot.changedSeedFiles` names the ones that CI
  recorded, and is empty when CI recorded none. The counts are then the size of the
  snapshot and `directChanges` is empty: say that the snapshots cannot tell which
  files changed or what the change reaches, and compare `snapshot.baseCommit` with
  `headCommit` for the files. Never report the counts as the change's reach.
- `moduleGraphChanged: true` can widen the true set beyond the hash-based one.
  With `impactSource: server`, the listed set is an under-approximation; with
  `impactSource: ci`, the CI result remains authoritative because its live Bazel
  can resolve the module-graph change.
- `targetDistance` and `packageDistance` are dependency hops and package
  boundaries crossed from the nearest direct change, never time.
- `counts.tests` is 0 when CI uploaded no kinds; the coverage counts then carry
  the test figures. `unattributedIndirect` targets report distance 0 because no
  dep edge attributes them.
- `coverage.build` unions the executed tests of every invocation of the build
  that shares the snapshot pair (`invocationIds` names them), so a test one
  lane skipped but another ran counts as covered there only.
- `covered` means every impacted test in the lane's selection ran. Impacted
  tests outside that selection did not run and are counted in
  `impactedTestsExcluded`, so say covered for the selection, not for the change.
- `cacheMisses.notImpactedExternal` counts misses on external repository
  targets. The dependency graph models an external repository as a whole, so
  they are not assessable: misses outside the change's dependency graph are
  `notImpacted` minus `notImpactedExternal`. Zero misses means none observed,
  not complete cache ingestion.
- `snapshot.baseCommit` and `headCommit` name the commit that last uploaded
  each tree's snapshot. Snapshots are keyed by git tree, so either can be
  another commit with the same content (a squash merge, a merge-queue commit).
- `distanceHistogram` leaves out `counts.unattributedIndirect`, whose zero
  distance is not measured.

## Reading coverage

The canonical impacted set is selected once per project, base tree, head tree
and configuration. A CI-computed set outranks the server fallback; conflicting
sets are never unioned. Each invocation still has its own test inventory.
`not_run` is a selection gap, `blocked` is a build failure, `excluded` is an
intentional lane exclusion, and `unknown` cannot establish coverage. The old
not-executed counter includes all four; absent split counters are unmeasured.
Barn Owl keeps `failed_impacted` above `build_failed` while the coverage verdict
itself remains about which impacted tests ran.

Use **outside the change's dependency graph**, never "could not be affected"
or "safe to skip". A failed inside test is **failed inside the change**, never
"caused by the change". A test that failed outside the impact is a **suspected
unrelated failure**, never proof that it is flaky.

## Reading the trends

`get_change_impact_trends` covers CI invocations bound to change impact over
`lookback` `3d`, `7d` (default), `15d` or `30d`. It filters by `repository`,
`branch`, `commands`, `statuses` and the CI fields (`ciProvider`, `ciPipeline`,
`ciWorkflow`, `ciJobName`, `ciStepKey`); it has no target-pattern or label
filter. Without `sections` it returns the summary and daily buckets only.
Request `outside_tests`, `inside_tests`, `full_run_rules` or `outside_failures`
only when the question needs them: each scans per-test findings.

- Compare `summary.computedInvocations` with `boundInvocations`. Invocations
  not computed yet are left out of every figure, never counted as zero, and
  `summary.time` is absent when nothing is computed.
- Time is uncached test time in milliseconds, split four ways: `insideMs` for
  tests the change's dependency graph reaches, and three outside figures by
  the change's policy. `outsideRecoverableMs` ran under a selectable policy,
  `outsideFullRunRuleMs` is the cost of a full-run rule and is not waste, and
  `outsideUnknownPolicyMs` has no known policy. Never add the three together.
  `testsTimeIncomplete` counts tests whose time is a lower bound.
- `insideTestsNotRun` is the selection gap; `insideTestsBlocked`,
  `insideTestsExcluded` and `insideTestsUnknown` are not gaps.
- `outsideFailuresSuspected` counts outside failures on selectable changes and
  `outsideFailuresWeak` the rest. Invocations with mass failures are excluded
  and counted in `massFailureInvocations`.
- `outsideTests` and `insideTests` rows carry `label`, the four-way `time`,
  `uncachedAttempts`, `invocations` and `failures`. Each ranking's
  `rankedShare` is the side's time kept in findings before the response limit,
  so it describes `durationFloorMs` and per-invocation cap coverage
  (`truncatedInvocations`), not the share explained by the rows returned.
- `fullRunRules` rows carry `rule` (a global path pattern, `module graph
  changed` or `seed files changed`), `invocations` and `outsideUncachedMs`. An
  invocation forced by several rules counts under each, so do not sum them.
- `outsideFailures` rows carry `label`, `failures`, `suspected`, `weak`,
  `uncachedMs`, `lastSeen` and at most three `exampleInvocationIds`.
- No cost, priced time or worker time is returned. Rank and compare by time;
  counts are supporting context.

## Reading unexplained cache misses

`find_unexplained_cache_misses` groups misses by target, mnemonic, miss reason,
class and previous-hit baseline. Each group carries `misses`, and for checked
groups `previousHitInvocationId`, `previousHitTree` and `exampleActionDigest`.
Groups come leaks first, then unverified, pending, cold and not assessable,
each by descending misses; no execution time or cost is returned. A changed
action key alone is not a proven leak. Preserve pending, cold, unverified and
not-assessable distinctions, and do not read zero leaks as a final clean
result while `complete` is false.

## Intent map

| The user asks | Do |
| --- | --- |
| "Why did my change rebuild/retest X?" | `get_change_impact`, then `explain_target_impact` with `target` set to X; report the root causes nearest first, each path left to right, and `rootCauseTotal` beside the rows |
| "Did CI run the tests my change affects?" | the `explain_change_impact` prompt, which reports both coverage verdicts and pages the gap; or `check_change_coverage(invocation_id)`, when the server lists it, for a durable, shared verdict (a Barn Owl investigation record the team can reopen later) |
| "What did this commit range touch?" | `get_change_impact` for the counts and `directChanges`, then `find_impacted_targets(impact=direct)` when more than the first ten are needed |
| "Which impacted targets are closest to the change?" | `find_impacted_targets(maxPackageDistance=N)` or `maxTargetDistance`; the rows are already ordered by distance |
| "Which impacted targets failed, and why?" | `find_impacted_targets(coverage=failed)`, then `explain_target_impact` for up to three of them |
| "Why did unchanged targets miss the cache?" / "Do we have a hermeticity leak?" | `get_change_impact`, then `find_unexplained_cache_misses`; for each `leak` group, `find_cache_events(target=..., hit=miss, includeMissAnalysis=true)` names the part of the action key that moved (environment, command, inputs) |
| "Which expensive tests could selective CI skip?" | `get_change_impact_trends(lookback="7d", sections=["outside_tests"])`; report recoverable time separately from full-run-rule and unknown-policy time, with `outsideRanking` coverage; outside does not mean safe to skip |
| "Which tests do real changes keep triggering?" | `get_change_impact_trends(sections=["inside_tests"])`; these are required tests, so they are speed-up candidates, not skip candidates |
| "What do our full-run rules cost?" | `get_change_impact_trends(sections=["full_run_rules"])`; the time is the price of the rule, not waste |
| "Which failures are probably unrelated?" | `get_change_impact_trends(sections=["outside_failures"])`; report `suspected` separately from `weak`, with the example invocations, without attributing causation or calling the test flaky |
| "Did this PR run the tests it affects?" | `list_invocations(ciPullRequestNumber="...")` to find the pull request's invocations, then `get_change_impact` on the one in question and read both coverage verdicts; no tool reports on a whole pull request |
| "Set up change impact for my CI" | on Hermetiq Cloud, `get_hermetiq_setup` and its `changeImpact` block; otherwise the setup below |

## Delegation rule

Delegate to Barn Owl (`check_change_coverage`, listed only where Barn Owl
investigations are enabled) when the result will be shared or revisited: a
verdict for a pull request thread, a CI dashboard, or a question someone will
ask again next week. The record is durable, replays exactly, and needs no
model. Stay local with the read-only tools for a single target, a one-off
lookup, or exploration that will not outlive the conversation. Expect and
retry the one-active-turn and cooldown responses a delegated run can return.
Read a saved record later with `get_barn_owl_investigation` and its `id`;
`list_barn_owl_investigations` finds the `id` after a disconnect. Once
`payloadAvailable` is false the verdict has expired and only the record's
identity remains.

## CI setup

The facts below are the ones Hermetiq's own CI client uses and the ones
`get_hermetiq_setup` returns.

**Binary.** `Tinder/bazel-diff` release `v68.0.0`, commit
`2a72f73c51d0d8f728b1ef02609bfa943b174f40`, asset `bazel-diff-rust-linux-amd64`,
SHA-256 `dbe9dfff5eb276c04a987d0b34d1cc28e9c98453c23861cfaf09b3f98f8c8c23`,
from `https://github.com/Tinder/bazel-diff/releases/download/v68.0.0/bazel-diff-rust-linux-amd64`.
Verify the digest before installing. Base and head must be hashed with the
same pin and the same flags.

**Order of operations.** Hash the head tree, run the build, hash the base tree
only when `HEAD` of its snapshot says the server lacks it, then upload. Nothing
invokes Bazel concurrently with the build.

**Hashing**, once per tree, from the checkout with the project's own Bazel:

```text
bazel-diff generate-hashes <hashes.json> -w <workspace> -b bazel \
  -s <seed-filepaths.txt> --contentHashPath <content-hashes.json> \
  -d <dep-edges.json> --excludeExternalTargets --includeTargetType -k
```

- `--excludeExternalTargets --includeTargetType -k` on every tree.
- `-d`/`--depEdgesFile` on every tree: distances, explanations and the
  server-side compare need the edges.
- `--contentHashPath`: a JSON object from tracked path to git blob id, built
  from `git ls-tree -r -z <revision>` keeping blob entries only, so file
  hashing reads git rather than the working tree.
- `-s`/`--seed-filepaths`: a file listing, one per line, the paths whose
  content seeds every target hash: `.bazelrc`, `.bazelversion`, `.bazelignore`,
  `MODULE.bazel`, `MODULE.bazel.lock`, `go.work`, `go.work.sum`, plus any
  CI-wide bazelrc and the workspace-status script. The same list for both
  trees.
- Never `--modified-filepaths`, never `--useCquery`: cquery changes build
  options and discards a warm analysis cache.
- The config fingerprint is the SHA-256 of the canonical JSON of the
  hash-affecting flags, the seed path list and the bazel-diff commit. It is the
  `config` query parameter on every snapshot call and the `config` field of
  the link; base and head must carry the same value.

**Impacted set**, with the live Bazel so a `MODULE.bazel` change resolves
through `rdeps`:

```text
bazel-diff get-impacted-targets -w <workspace> -b bazel \
  --startingHashes <base hashes.json> --finalHashes <head hashes.json> \
  -d <head dep-edges.json> --excludeExternalTargets -o <impacted.json>
bazel query --query_file=<file holding set("//pkg:a" "//pkg:b" ...)> --output=label_kind
```

The `label_kind` lines (`<kind> rule <label>`) become the `kinds` map the link
sends; without it `counts.tests` is 0 and coverage falls back to executed
targets or project history.

**Bazel flags** on the `bazel test` or `bazel build` command:

```text
--invocation_id=<uuid>
--build_metadata=TARGET_GRAPH_FROM_TREE=<base tree hash>
--build_metadata=TARGET_GRAPH_TO_TREE=<head tree hash>
--build_metadata=TARGET_GRAPH_CONFIG=<config fingerprint>
```

**Upload**, after the build, with the credential helper's token. Run
`tools/hermetiq-credential-helper get </dev/null` and send the one header its JSON returns
under `headers`, name and value: `x-hermetiq-m2m-access-token` for a client ID
and secret, or `x-hermetiq-api-key` for an API key. Pass it to the HTTP client
through stdin (`curl -H @-`), never argv. In CI the helper reads
`HERMETIQ_API_KEY`, or `HERMETIQ_M2M_CLIENT_ID` and
`HERMETIQ_M2M_CLIENT_SECRET`. The credential needs `write:bep`, which every
builder and admin credential carries. Paths are relative to the deployment's
Hermetiq REST API origin; 60-second timeout per request; best effort, never
failing the job.

| Method | Path | Result |
| --- | --- | --- |
| `HEAD` | `/api/v1/projects/<project>/target-graph/snapshots/<tree>?config=<fingerprint>` | 200 with `X-Hermetiq-Snapshot-Parts: hashes,dep-edges` (the parts held) when the tree is stored, 404 when not; PUT only the missing parts |
| `PUT` | `/api/v1/projects/<project>/target-graph/snapshots/<tree>/<part>?config=<fingerprint>` | `part` is `hashes` or `dep-edges`; gzip body with `Content-Type: application/gzip`; 201 created, 200 identical, 409 different content |
| `POST` | `/api/v1/projects/<project>/invocations/<invocation-id>/target-graph` | JSON `{fromTree, toTree, config, moduleGraphChanged, impactComputed, impacted, selection, kinds}`; set `impactComputed: true` after a successful comparison, including an empty impacted set; 202 queues the compute |
| `GET` | `/api/v1/projects/<project>/invocations/<invocation-id>/target-graph` | the computed summary: state, counters, provenance, coverage |

**Project setting.** "Change impact snapshots", in the dashboard's project
settings under artifact storage. It needs a valid artifact storage
configuration with a bucket. Apply an age-based lifecycle rule only to
`<prefix>/target-graph/v1/<project>/impacts/`, aligned with invocation retention.
Do not expire snapshots by object age: referencing a snapshot renews its database
retention without changing the object age. While the setting is off, every upload
route answers 503 and CI records the trees but uploads nothing.
