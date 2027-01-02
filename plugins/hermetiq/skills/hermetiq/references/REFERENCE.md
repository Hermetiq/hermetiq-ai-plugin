# Hermetiq Bazel Optimizer — Technical Reference

## Tool Call Constraints (Important)

- Prefer `list_builds` for user-facing build history because it groups multiple attempts by
  `buildId`. Use `list_invocations` when you specifically need individual attempts.
- Use `resolve_build_or_invocation` when the user provides an opaque ID from a URL, copied text,
  or older permalink. It tells you whether to call build-level or invocation-level tools.
- `list_invocations` does not return full command-line arguments. To audit flags, first select
  invocations with `list_invocations`, then call
  `get_invocation(invocationId=..., includeCommandLine=true)` or `compare_build_configurations`.
- Build history tools (`list_builds`, `summarize_build_history`, `get_build_timeseries`,
  `summarize_invocation_timeseries`, `get_invocation_timeseries`) accept bounded public filters:
  `lookback`, `repository`, `branch`, `command`, `status`, and CI metadata filters (`ciProvider`,
  `ciPipeline`, `ciWorkflow`, `ciJobName`, `ciStepKey`, `ciBuildNumber`, `ciPullRequestNumber`);
  `list_invocations` additionally accepts `commands`, `statuses`, `pattern`, `users`, `startTime`,
  and `endTime`. The `status` vocabulary is `success` (alias `ok`),
  `failed` (aliases `error`, `failure`), `remote_error`, `in_progress`, and `interrupted`.
  `remote_error` is a strict subset of `failed` — numeric Bazel exit code 34 — not an alias
  for it, and no value selects an `unknown` invocation. It denotes a general remote-system
  outcome, not specifically a missing compatible worker. That diagnosis also requires zero
  remote executions, matching failure-message evidence, and the requested platform.
  Aggregated trend tools take the same values in a `statuses` array, and
  `list_filter_values(field="status")` returns this static vocabulary. Aggregated trend
  tools also filter by `repository`, `branch`, `commands`, and the CI fields (`ciProvider`,
  `ciPipeline`, `ciWorkflow`, `ciJobName`, `ciStepKey`; a build without CI context never
  matches a CI filter). They accept no `pattern` or `users`: filter builds by those with
  `list_invocations`. Do not construct protobuf filter or aggregation objects.
- **Server Prompts Catalog:** The MCP server exposes 25 capability-gated workflow prompts
  (`prompts/get` renders instructions; it does not execute tool calls):
  - `invocation_id`: `analyze_invocation`, `debug_cache_misses`, `explain_change_impact`,
    `find_cache_key_changes`, `investigate_failure`, `test_failures`
  - Optional `invocation_id` + `lookback`: `diagnose_exec_environment`
  - Optional `invocation_id` + `time_range`: `infra_health`
  - `time_range`: `cost_analysis`
  - `lookback`, `repository`, `command`, `branch`: `cache_trends`,
    `compare_periods`, `find_slow_builds`, `project_health`, `rbe_optimization`, `rbe_trends`,
    `weekly_trends_report` (`profile_trends` also accepts `status`)
  - Required `target_label` plus `lookback`, `repository`, `command`, `branch`, and optional
    `target_kind`, `observed_metrics`, `bazel_tags_include`, `bazel_tags_exclude`:
    `investigate_test_duration_regression`, `investigate_test_performance`
  - `store` + `time_range`: `analyze_storage_config`
  - `store` + `lookback`: `storage_optimization`
  - Optional `pool`, `target_label`, `lookback`: `diagnose_worker_contention`
  - Required `pool` and `change_time` plus optional `lookback`, `window`:
    `review_capacity_change`
  - Required `change` plus optional `target_label`, `ci_step`, `metric`, `control`,
    `lookback`: `evaluate_change`
  - `directory`: `setup_hermetiq_bazel`
  Project-window prompts take `lookback` (not `time_range`), and no prompt accepts
  `project_id` or `platform_name`.
- `get_invocation_insights` is invocation-scoped. It exposes the current typed recommendation
  schema for the same profile-derived action-plan surface that `get_invocation` also surfaces
  under `data.profile.insights`, without loading the full invocation payload.
- `get_profile_trends` is project/time-window scoped. Use `lookback` (`"3d"`, `"7d"`, `"15d"`,
  or `"30d"`) and low-cardinality filters. Leave `forceRaw=false` for broad dashboards; use
  `forceRaw=true` only for narrow exact/debug reads. `forceRaw=true` requires a nonempty
  `repository` or `branch` filter.
- `list_filter_values` is the only public filter-discovery facade. It intentionally excludes
  high-cardinality pattern type-ahead; do not synthesize an internal lookup tool.
  `field="status"` returns lowercase `values[]`, `fieldName="status"`, and
  `scope="static_vocabulary"`. `field="tag"` preserves structured `tags[]` with
  key/values, `fieldName="tag"`, and `scope="project"`. These two branches have no
  counts or effectiveWindow, reject `includeCounts=true`, and must not be
  interpreted as facets of the requested time window.
- Prefer stable aggregation tools (`analyze_remote_execution`, `get_remote_action_trends`) for
  transfer and timing bottlenecks before drilling into individual `find_remote_actions` records.
  `group_remote_actions` groups one invocation's remote actions by target and mnemonic before
  individual rows are requested; its `distinctWorkers` counts worker nodes, not pods, so read
  `workerPod` from `find_remote_actions` to see which pods ran the actions.
- `find_actions` reads the Bazel-reported action stream. It records successful actions
  only when the project's Store Successful Actions setting is on and the build sets the
  Bazel flags it needs; otherwise it records failures, so `result="success"` legitimately
  returns 0 rows on a build that executed thousands of actions. Use `find_remote_actions`
  for successful remote executions. On a build without remote execution, with the setting
  off, neither tool returns its successful actions, but the trace profile and critical
  path can still hold their mnemonics, labels and timings. Check
  `get_invocation` (`data.profile`) and `get_critical_path_trends` for that evidence.
  In `find_actions` and `get_action_execution`, missing startTime/endTime means
  duration is omitted with `durationStatus="unavailable"`. A successful Buildbarn
  execution can precede a Bazel download failure; its time is not that failure
  event's measured duration. `label`
  is a case-insensitive substring match while `mnemonic` is exact and case-sensitive.
- `list_targets` describes the build phase only (Bazel's `TargetComplete` event): a target
  that built but whose test run failed is `success` with no `failureDetail` and is excluded
  by `result="failed"`. Use `find_actions` or `get_test_results` for test outcomes.
- When prompt orchestration is unavailable in a client, use direct tool-call equivalents from
  the skill playbooks.
- `MCP_EXPOSE_USER_IDENTITIES=false` defaults analytics identities to opaque IDs and
  omits ConfigSet history `authorId`, whose legacy values can be email addresses.
  This identity policy does not remove customer-authored `extVars` or label keys
  named `email` or `userDisplayName`; source and log text have separate redaction.

---

## Hermetiq Data Model

### Build
The logical build entity. One `buildId` can contain multiple invocations/attempts for retries,
reruns, or related upload flows. Build-level tools aggregate attempts by `buildId` and are the
right starting point for user-facing history, summaries, build detail pages, and trend cards.

Key build-level tools:
- `list_builds` — paginated logical build history grouped by `buildId`
- `get_build` / `get_build_details` — one logical build and its attempts
- `summarize_build_history` — summary counts over a build universe
- `get_build_timeseries` — build-level counts over time
- `get_build_target_summary` / `analyze_build_targets` — build-scoped target counts and
  measured test time (not target critical-path time or remote execution cost)

### Invocation (Attempt)
One per `bazel build|test|run|query` command execution. Use invocation-level tools when a
workflow needs a concrete attempt, per-action data, logs, command lines, tests, cache events,
remote execution analytics, or parallelism data.

Key fields for optimization analysis:
- `status` — always present: `success`, `failed`, `interrupted`, `in_progress`, or `unknown`
  (the invocation ended with no recorded exit code). This is the field to read for outcome.
- `exitCode` / `exitCodeName` — `exitCode` is **absent**, not 0, when the backend recorded
  none; `status: "unknown"` is exactly that case. No status filter can select `unknown`.
- `invocationId` — one attempt
- `buildId` — logical build ID shared by related attempts when present
- `remoteCacheEnabled` / `remoteExecutionEnabled` — Whether remote cache and remote execution were enabled
- `remoteCacheHits` / `totalExecutions` — Quick cache signal from the invocation summary
- `internalExecutions` / `localExecutions` / `remoteExecutions` — Execution strategy breakdown
  on invocation detail/richer trends; `list_invocations` omits internalExecutions,
  so its rows cannot reconstruct the non-internal overview denominator.
- `diskCacheHits` — Actions served from local disk cache without checking remote
- `criticalPathLog` / `processStatsLog` — Raw critical path (the longest chain of sequential dependencies) and basic process stats logs (semi-structured text)
- `profile` — Parsed Bazel JSON trace profile summary, including wall-time anatomy,
  remote phase totals, bottleneck classification, action parallelism, resource pressure, and
  profile-derived insights
- `command` — Which Bazel command (build, test, run, cquery, aquery)
- `platformName` / `cpu` — Target platform (affects cache partitioning)

Key invocation-level tools:
- `get_build_logs` — redacted stdout/stderr for one completed invocation. Each stream is
  capped at 4096 bytes with the head **and** the tail kept around a marked omission; read the
  tail, because Bazel reports the failure at the end of the stream.

### CacheEvent
A retained example or diagnostic record for an Action Cache lookup of a build
that has its lookups recorded, for example from its compact execution log
(`--execution_log_compact_file`, plus `--build_metadata=HERMETIQ_EXEC_LOG=analyze`
in a project set to opt-in per build).
Rollups count every observed lookup; event rows
are selective evidence, not a complete lookup log. Hits are normally counted
without retaining rows. They are retained for a full-capture build or a
project full-capture window and matching pattern. Expensive misses and included
targets retain diagnostic rows. A mnemonic is eligible for cheap-miss sampling
only with at least five timed remote executions over 24 hours and a p90 below
one second; unknown or insufficiently timed mnemonics count as expensive.
Include patterns keep every matching miss and override excludes. Without an
include match, excluded targets keep only examples, including for expensive
mnemonics. Local-only actions without remote timing keep every miss by default.
Include/exclude patterns match target labels, not mnemonics, and affect only
miss retention. They cannot explain retained hit rows.
Eligible cheap misses retain three examples per invocation and mnemonic, split internal/external,
with a separate excluded-target bucket. Do not infer eligibility from a local
action duration or mnemonic name.

Request full capture with `--build_metadata=HERMETIQ_CACHE_CAPTURE=full` on a
build whose execution log is analyzed; `--bes_header` does not enable cache
capture. This request is separate
from the project full-capture window and matching pattern. It
captures every lookup of that build across all targets; target-scoped full
capture is configured only through the project full-capture window and pattern.

Use `summarize_cache_events` for complete invocation counts. In
`find_cache_events`, `totalCount` counts retained rows, `hitsRecorded` means any
hits were kept rather than complete capture, and `captureNote` explains omitted
evidence. Mixed capture can retain only some hits. Unfiltered `group_cache_events`
uses rollups; per-event duration, reason, output or event-time filters restrict
it to retained rows, so its filtered population can have zero hits by design.
Partial hit rows do not identify whether a full-capture request, project window
or target pattern caused retention, or whether capture covered the whole
invocation. Inspect request/settings evidence before asserting any mechanism
was enabled or disabled.

Key fields:
- `hit` — Boolean; the most important field
- `actionMnemonic` — Action type (CppCompile, Javac, etc.)
- `digestHash` / `digestSize` — Content-addressed Action identifier and declared
  serialized Action size; summed lookup sizes are not transferred CAS bytes
- `durationMicros` — Cache lookup latency. A lookup read from an execution log
  has no `durationMicros`: its lookup time was not measured, not zero
- `CacheMissAnalysis.reason` — Why the lookup missed when `includeMissAnalysis=true`:
  - `NEVER_CACHED` — No prior tracked hit for this action in the action-fingerprint history; an
    expected cold start only when `summarize_cache_events` `data.workloadHistory.priorExposure`
    is `CACHE_PRIOR_EXPOSURE_COLD`, otherwise unexplained without a baseline
  - `INPUT_CHANGED` — The action's input tree changed (most common)
  - `COMMAND_CHANGED` — The command line or flags changed
  - `ENV_CHANGED` — Environment variables affecting the action changed
  - `PLATFORM_CHANGED` — Platform requirements changed
  - `CACHE_EVICTED` — A previously tracked entry was unavailable; storage size or short
    retention are hypotheses to corroborate, not established causes
  - `PLATFORM_SUFFIX_CHANGED` — Platform configuration drift
  - `INSTANCE_MISMATCH` — Different remote cache instance
  - `INSUFFICIENT_TRACKED_HISTORY` — The tracked lookback did not reach far enough back to
    see a prior entry for this action
- `inputRootDigest` / `commandDigest` / `environmentHash` / `platformHash` — Metadata
  used to determine miss reasons by comparing against previous hits

`summarize_cache_events.data.aggregations.byMissReason` can additionally report `UNKNOWN`
(enrichment ran and could not classify), `NOT_ENRICHED` (still queued for CAS enrichment),
and `ENRICHMENT_UNAVAILABLE` (enrichment gave up because the CAS metadata never arrived).
`NOT_RECORDED` counts misses held only in rollups, without an individual event
to classify. It differs from retained-but-unclassified `UNKNOWN`. These buckets
make the reason counts sum to all misses; they do not establish a miss cause.
Those are pipeline/capture states rather than classifications and are not accepted as a `reason`
filter; `reason: "unknown"` is rejected outright because the backend reads it as "no filter".
A cache HIT row carries no `missReason` at all.

Miss reason guidance:

| Reason | Likely cause | First fix |
|--------|--------------|-----------|
| `INPUT_CHANGED` | Volatile generated files, timestamps, source/dependency churn | Inspect `find_cache_events(includeMissAnalysis=true)` input/command/env/platform/output-path diffs; match the miss digest and output role (e.g., test execution vs. XML generation) before attributing a costly rerun |
| `COMMAND_CHANGED` | Flag drift, toolchain changes, stamping | Standardize `.bazelrc`, pin toolchains, avoid stamping non-release builds |
| `ENV_CHANGED` | Environment variables affect actions | Use strict action environments and explicit `--action_env` |
| `PLATFORM_CHANGED` | Execution platform properties changed | Standardize platforms and remote execution properties |
| `PLATFORM_SUFFIX_CHANGED` | `--platform_suffix` drift | Standardize platform suffix usage |
| `INSTANCE_MISMATCH` | Different remote cache instance | Align instance names and cache endpoints |
| `CACHE_EVICTED` | Tracked entry was unavailable; storage size or retention are hypotheses | Corroborate missing blobs and cache reuse intervals; check `get_storage_health` `eviction_age_min_shard` as insertion-age context only, and assess disk capacity and key-location-map pressure separately |
| `NEVER_CACHED` | No prior tracked hit in the action-fingerprint history | Read `summarize_cache_events` `data.workloadHistory.priorExposure`: `CACHE_PRIOR_EXPOSURE_COLD` means an expected cold start; otherwise compare against a matched baseline |
| `INSUFFICIENT_TRACKED_HISTORY` | Tracked lookback did not reach far enough back | Widen the comparison window before treating the miss as new work |
| `UNKNOWN` / `NOT_ENRICHED` / `ENRICHMENT_UNAVAILABLE` | Unclassified pipeline states | Report the window as unclassified and assign no cause |
| `NOT_RECORDED` | Counted miss without a retained event | Report the count; do not extrapolate a retained example's cause to it |

Capture examples: 100 rollup hits and zero hit rows still means 100 observed
hits. Ten misses with three rows and seven `NOT_RECORDED` misses supports causes
only for the inspected rows. `hitsRecorded=true` with 20 of 100 hits retained
does not make the other 80 hit identities or producer provenance available.
Fingerprints retain classification history for a configured period after the
last hit (30 days by default);
the absence of an event row does not erase the counted lookup.
The separate `workloadHistory.windowStart` / `windowEnd` bounds describe the
invocation-history comparison and can be shorter than fingerprint history.

Keep AC lookup rate, overall cache health and execution cost separate. An
INPUT_CHANGED label establishes an input-root difference, not why it changed,
whether a rerun was legitimate or whether uninspected misses share that cause.
An unchanged serialized Command digest establishes only the same serialized
Command; toolchain binaries and other input files can change in the input-root
tree. Require matching input/file evidence before ruling out toolchain changes.
Residual CACHE_EVICTED-labelled misses mean they have not stopped; capacity,
retention or purge attribution requires storage evidence. A few costly misses
can matter despite a high hit rate. Use completed candidate-tool evidence in
the answer, preserve scope/freshness limits, and replace contradicted comparison
findings instead of appending a correction below an unchanged verdict.

Cache hit rate improvement workflow:
1. Baseline with `get_cache_trends(lookback="7d")` (or `"30d"` for a monthly view).
2. For one invocation, call `group_cache_events(hit="miss")` and `summarize_cache_events` (for overall lookup counts and hit rate even when 0 miss groups exist). If no miss groups exist, stop the per-miss detail flow and report zero recorded miss groups alongside the summary counts.
3. When miss groups exist, call `summarize_cache_events`, `get_invocation(includeCommandLine=true)`, and `find_cache_events(includeMissAnalysis=true)`.
4. Group misses by reason, map to concrete configuration or rule fixes, and rank by observed missed-action count, repeated-action execution duration (`cacheSummary` in `analyze_remote_execution`), or affected target scope divided by effort.

### RemoteAction
One record per action executed on a Buildbarn worker. Provides granular phase timing.

Key fields:
- **Phase timestamps** (all optional, presence depends on execution path):
  - `queuedAt` to `workerStartedAt` = queue wait
  - `inputFetchStartedAt` to `inputFetchCompletedAt` = input staging
  - `executionStartedAt` to `executionCompletedAt` = actual work
  - `outputUploadStartedAt` to `outputUploadCompletedAt` = result staging
- **Resource usage** (POSIX):
  - `resourceUsage.userTimeNanos` / `resourceUsage.systemTimeNanos` — CPU time consumed
  - `resourceUsage.blockInputOperations` / `resourceUsage.blockOutputOperations` — I/O operations
  - `resourceUsage` covers the action's own processes, not containers or services it starts
    through a daemon
- `cost` — Normalized execution cost for this action
- `workerNode` / `workerPod` — Which worker handled this action
- `cachedResult` — Whether the result came from the remote Action Cache
- `mnemonic` / `targetId` — Action type and build target
- `outputFile` — Output paths and digests

### BuildMetrics
Aggregate build-level metrics reported by Bazel itself (one per invocation).

Key fields:
- `actionsCreated` / `actionsExecuted` — Total action graph size versus what ran
- `actionCacheHits` / `actionCacheMisses` — Bazel's own local Action Cache stats
- `analysisDuration` / `executionDuration` / `totalDuration` — Build phase timing
- `cpuDuration` — CPU time
- `bytesSent` / `bytesReceived` — whole-host network counters for the machine that ran the
  build, **not** Bazel remote-cache traffic. Never quote them as Content Addressable Storage
  or Action Cache transfer volume, and never size a transfer optimization from them.
- Content Addressable Storage operation metrics: `casOperations`, `casOperationsAvgMs`,
  `casRemoteDownload*`, `casRemoteUpload*`

### ActionData
Per-mnemonic aggregated action statistics (one row per mnemonic per invocation).

Key fields:
- `mnemonic` — Action type
- `executed` / `created` — How many ran versus were in the graph
- `firstStartedMs` / `lastEndedMs` — Temporal span of this mnemonic's executions

`get_invocation`'s `actions.byMnemonic` is Bazel's own `action_data` for its heaviest
mnemonics only: it does **not** sum to `actions.total`, its `created` counter is **not**
comparable with `metrics.actionsCreated`, and `actionsTruncated` is set whenever those rows
account for fewer actions than `actions.total`. Never present a byMnemonic total as the
invocation's action count.

### Invocation profile and profile insights
`get_invocation` exposes a compact, model-facing Bazel JSON trace profile under
`data.profile`. It lets agents explain the broad time split without reconstructing raw trace
events.

Exact fields:
- `bazelVersion`
- Wall-clock measurements: `wallTimeSeconds`, `analysisSeconds`, and `executionSeconds`.
  `analysisSeconds` comes from Bazel's own timing metrics where reported. Analysis can overlap
  execution under Skymeld, so the two phase spans are not necessarily additive.
- `criticalPathSeconds` is the observed action-duration critical-path span, including waiting
  and retries, not an irreducible execution floor. `criticalPathQueueSeconds` sums reported
  pre-success queue spans on that path. Those intervals can include earlier attempts'
  execution and are not guaranteed idle waiting or recoverable build time.
- Sums over concurrent action spans: `actionTimeSeconds`, `remoteExecutionSeconds`, and
  `remoteQueueSeconds`. These routinely exceed wall time. Compare their cumulative work with
  `actionTimeSeconds`, not with `wallTimeSeconds`, and do not turn a ratio into a savings claim.
- `gcSeconds` is summed JVM garbage-collection pause time, separate from action-span totals.
- `bottleneckKind`, `bottleneckRatio`, and `effectiveParallelism`
- `phases` (`phase`, `totalSeconds`), cumulative across threads; `hotspots` (`kind`, `name`,
  `totalSeconds`, `maxSeconds`, `count`); and `mnemonics` (`mnemonic`, `count`, `totalSeconds`,
  `maxSeconds`, `shareOfActionTime`) when present, bounded to the top entries.
  `shareOfActionTime` is a fraction of `actionTimeSeconds`, not a percentage of wall time.
  Hotspot `maxSeconds` is the longest single occurrence; `totalSeconds` sums all occurrences,
  which may overlap. Nested repository and Starlark hotspots can describe the same work;
  do not add them together.
- `insights`, whose records expose `id`, `category`, `severity`, `title`, `rationale`,
  `recommendation`, `potentialSavingsSeconds`, `potentialSavingsPercent`, `confidence`, and
  `caveats`

Raw microsecond phase fields, fetch/upload/output-download subphases, GC counts, and timeline
segments are not exposed in this payload. Use the trend or dedicated drill-down tools when
those surfaces are needed. Prefer `get_invocation_insights` for the current typed insight
schema when only the action plan is needed.

`get_invocation_insights` returns typed records under `data.insights`:
- `insightId` — stable key for dedupe and per-rule links.
- `pillar` — `bazel_flags`, `build_graph`, `rules`, `infrastructure`, or `profile_quality`.
- `title`, `summary`, `recommendation` — user-facing copy.
- `estimatedSavings.percentOfWallTime`, `estimatedSavings.seconds`,
  `estimatedSavings.humanReadable` — omitted on most insights; treat a missing estimate as
  normal and never supply a number the tool did not return.
- `data.noInsightsReason` — set when `insights` is empty and the emptiness is not a verdict, for
  example a build that has not finished or never captured a profile. An empty list with no
  reason means the profile was analyzed and nothing was flagged; an empty list *with* one is not
  a clean bill of health.
- `caveats` — uncertainty notes that must be surfaced with the recommendation.
- `affectedItems` — typed pointers (`action`, `target`, `mnemonic`, `phase`, `flag`) with an
  optional metric label and duration. Use these to choose drill-down calls.

Insight workflow:
1. Resolve the user's ID; if it is a build ID, choose the primary/latest invocation attempt from
   `get_build_details`.
2. Call `get_invocation_insights(invocationId=...)`.
3. Rank by kind before magnitude. A correctness insight such as `disk_cache_with_remote_execution`
   describes a build that can fail later and leads regardless of duration; performance insights
   follow. Use `estimatedSavings.percentOfWallTime` only on the rare insight that carries it, and
   never add two together — concurrent insights can each claim a share of the same wall time.
4. Validate the top insights with the smallest underlying tool call: `find_actions`,
   `find_cache_events(includeMissAnalysis=true)`, `analyze_remote_execution`, or
   `get_build_parallelism`.
5. For remote-capacity claims, follow the canonical **Slow Build or Known Invocation Flow** in
   `SKILL.md`.
6. Present finding, impact, recommendation, caveats, effort, priority, and the validating metric.

Profile bottleneck glossary:

| `bottleneckKind` | Definition | Actionable follow-up |
|-------------------|------------|----------------------|
| `process_bound` | Remote worker time is mostly spent running the action process itself. In Bazel terms, the command inside the sandbox, such as compiler, linker, test runner, or codegen tool, is the long pole rather than queueing, input fetch, cache checks, uploads, or output download. | Inspect related actions and mnemonics; split large targets, shard long tests, improve persistent workers, tune compiler/linker/test flags, or use larger workers only when resource signals show CPU or memory saturation. More workers usually will not shorten one serial action. |
| `analysis_bound` | Client analysis work is prominent in accumulated phase totals; it may overlap execution and does not establish wall-time dominance. | Trim broad target patterns, reduce macro/rule analysis work, simplify dependency fanout, and investigate expensive repository or rule setup. |
| `queue_bound` | Remote actions wait for scheduler/worker capacity. | Validate with `analyze_remote_execution.data.queueWaitStats` and `get_scheduler_health`; namespace metrics include all clients. Propose scaling or rebalancing to the authorized operator only when aligned platform, capacity and replica evidence supports a capacity constraint. |
| `fetch_bound` | Workers spend a large share fetching inputs from Content Addressable Storage. | Reduce declared inputs, improve worker cache locality or virtual filesystem/prefetching, and check storage latency. |
| `upload_bound` | Workers spend a large share uploading outputs. | Shrink outputs, avoid unnecessary declared outputs, and check storage upload health. |
| `output_download_bound` | The Bazel client spends too much wall time downloading remote outputs. | Prefer `--remote_download_outputs=toplevel` or `minimal` where compatible and reduce top-level output volume. |
| `cache_check_bound` | Action Cache checks, Merkle tree construction, or missing-digest lookups consume a large share. | Check cache hit/miss data and storage latency with `summarize_cache_events`, `find_cache_events`, and `get_storage_health`. |
| `client_resource_bound` | Bazel client host load, memory, or JVM garbage collection pressure limits progress. | Use profile resource and GC metrics; increase client resources, tune Bazel JVM settings, or reduce analysis breadth. |
| `unknown` or empty | Profile data is missing, incomplete, or does not have a clear dominant signal. | Treat profile-derived conclusions as low confidence and fall back to cache, remote execution, critical path, and infrastructure tools. |

---

## Hermetiq Aggregated Analytics

### Build History (logical build grouping)
- `list_builds` — grouped build rows with latestInvocation, attempt counts, status
  rollups, and pagination. latestInvocation is the attempt that sets the build's
  status: the newest one of a passing build, but the failed one when a parallel CI
  step failed, even if another step started later. Strategy counts inside
  latestInvocation describe that attempt, not sums across the logical build. Each `BuildSummary` row (also used by build-detail
  surfaces) exposes `invocationCount`, `successCount`, `failureCount`, `interruptedCount`,
  `inProgressCount`, and `unknownCount`; those five outcome counters account for every attempt.
- `summarize_build_history` — an aggregate response with `totalBuildCount`, `successCount`,
  `failureCount`, `interruptedCount`, `inProgressCount`, and `unknownCount`. It counts each
  logical build once and the five outcome counters sum to `totalBuildCount`. It has no
  `invocationCount`.
- A build's status comes from the latest attempt of each CI step, Bazel command and target
  patterns in the window. The build failed if any of those attempts failed; otherwise it is in
  progress, interrupted or unknown (finished without an exit code), in that order, if any of
  them is; otherwise it succeeded. A passing rerun of the same step replaces its failure. The
  `status` filter on build tools selects builds by this status.
- `list_builds` and `summarize_build_history` read live invocation rows by invocation start
  time and return `data.effectiveWindow`: `dataFreshThrough` equals `effectiveEndTime` and
  `complete` is true. `list_builds` freezes its window on the first page, so every later page
  reports that same window. It returns no window total; take the window's build count from
  `summarize_build_history`'s `totalBuildCount` after checking that the two windows align.
- `get_build_timeseries` — build counts bucketed by time with build-level status rollups.
  `comparisonPeriods` supplies server-computed earlier and later halves of the window, with
  inclusive `startTime` and exclusive `endTime` to copy into `list_invocations`. Its
  `available` flag describes valid boundaries only, not data coverage, and outcome buckets
  can straddle the split, so do not sum them into period counts.
- These tools expose bounded filters directly and keep aggregation semantics server-owned.

### CacheEventAgg (per-invocation)
- `data.aggregations.totalActions`, `data.aggregations.hitCount`,
  `data.aggregations.missCount`, `data.aggregations.hitRate`
- `data.aggregations.byMnemonic` — Per-action-type breakdown
- `data.aggregations.byInstance` — Per-cache-instance breakdown
- `data.aggregations.topMissTargets` — Targets with most misses
- `data.aggregations.slowestActions` — Highest cache lookup latency. This list, the
  duration totals and `durationPercentiles` are absent or empty when lookup times were
  not measured
- `data.aggregations.totalActions` 0 means no lookups were recorded for the build, so its
  hit rate is not measured
- `data.aggregations.byMissReason` — Count per reason category

### CacheTrends (cross-build, time-windowed)
Every `hitRate` and `byteHitRate` in this payload — `summary`, `buckets`, `byMnemonic`,
`topMissTargets`, and the heatmap — is a fraction from 0 to 1, matching
`summarize_cache_events` and `group_cache_events`. `data.digestReuse.reuseRatePct`
remains a percentage from 0 to 100 because the unit is explicit in its field name.
- `data.summary` — Total lookups, hit rate, average latency over the period, and
  `totalInvocations`, the number of builds with recorded lookups that the figures cover.
  Average latency and daily percentiles listed in `unavailableFields` were not measured
- `data.summary.hitRateChange` — change in the hit-rate fraction against the immediately
  preceding window of the same length (`0.05` means +5 percentage points); absent when either
  window recorded no lookups
- `data.buckets` — Per-day hit rates and lookup volumes
- `data.buckets[].missReasons` — How miss reasons distribute over time
- `data.mnemonicDayHeatmap` — Mnemonic × day hit rate grid. **Omitted unless
  `includeMnemonicDayHeatmap=true`**: it is the largest part of this payload and is capped at
  200 cells. When omitted the response says so in `data.note` and names it in
  `truncatedFields` — its absence is not "no per-mnemonic data".
- `data.topMissTargets` — Targets with most misses over the period. It has its own time
  budget on very busy projects: when `unavailableFields` includes `$.topMissTargets` it was
  not measured, which is not the same as no missed targets

### RemoteExecutionAnalytics (per-invocation)
Fields below are under `data` and use proto-JSON camelCase:
- `totalCost`, `totalActions`, `totalExecutionSeconds`
- `uniqueWorkers`, `uniqueMnemonics`, `avgParallelism`
- `stats` — Per-mnemonic phase breakdown (queue/fetch/execute/upload)
- `slowestActions` — Top N by execution time
- `expensiveTargets` — Top N by total cost
- `queueWaitStats` — Per-mnemonic 50th/95th/99th percentile and max queue wait
- `ioHotspots` — Actions with highest block I/O
- `workers` — Per-worker action count and cost
- `cpuEfficiencyStats` — Per-mnemonic CPU utilization percentage
- `cacheMissCandidates` — Actions executed multiple times (same digest)
- `cacheSummary` — Unique digests, repeated actions, potential savings

### RemoteActionTrends (cross-build, time-windowed)
- `data.summary` — Totals and period-over-period percentage changes for wall time,
  action count, cost, CPU time, and build count
- `data.buckets` — Action counts, costs, timing per day
- `data.mnemonics` — Distribution of action types
- `data.phaseBreakdown` — Per-mnemonic average timing per phase
- `data.slowestActions` — Top 50 across all builds
- `data.expensiveTargets` — Top 50 across all builds
- `data.ioHotspots` — Top 50 by block I/O
- `data.cpuEfficiency` — Utilization percentage, user/system ratio, I/O-bound count
- `data.fleetUtilization` — Daily unique workers, churn (new versus returning), average actions/worker

### TargetTrends (cross-build, time-windowed)
`get_target_trends` ranks target labels by `totalTestTime`. It measures test time, not target
build duration: `TestSummary` time counts only when a test executed and its timing is positive.
- `summary` — `totalTargetRuns`, `distinctTargets`, success/failure counts, `executedRuns`,
  `cachedRuns`, `timedRuns`, `totalTestTime`, and `avgTestTime`.
- `targets` — paginated per-target rows with kind, run and invocation counts, success/failure
  counts, `executedRuns`, `cachedRuns`, `timedRuns`, `totalTestTime`, and
  `minTestTime`/`avgTestTime`/`maxTestTime`.
- `timedRuns` is the denominator for `avgTestTime`. Fully cached tests contribute counts, not
  time; non-test targets and absent or zero timing are not measured, never zero time. A partly
  cached sharded test counts as executed and its time includes cached shards' recorded time.
- Test cache hit rate is `cachedRuns / (executedRuns + cachedRuns)`; an empty denominator is
  not measured.
- `testsOnly=true` keeps only targets with recorded test results. `bazelTags` (`include`,
  `exclude`) filters exact Bazel test tags: included tags are OR, exclusions win, and
  unavailable tags match no active filter.
- Success and failure counts describe the target build phase, not test verdicts. Read
  `unavailableFields` before interpreting an empty result or an absent summary field.
- `get_target_trend_detail` — daily test-time buckets and recent invocations for one target
  row, each with the build's `branch`, `commitSha`, and `pullRequestNumber` when recorded.
- `analyze_build_targets` (one build) returns `testTimeStats`, `testSizeDistribution`,
  `topTestsByTestTime`, and `recoveredTargets` with the same test-time rules.
- `list_targets` and `get_invocation` target rows carry test time with `testExecuted` and
  `testCached`; both false means not measured. No tool reports target configuration-to-completion
  duration.
- Use this when test time or failures appear concentrated in a few targets, or when users
  ask which tests are getting slower over time.

### ProfileTrends (cross-build, time-windowed)
Use `get_profile_trends` for Bazel JSON trace profile questions across a project or filtered build
set. The public request supports `lookback`, `repository`, `branch`, `commands`,
`statuses`, the CI filters, and `forceRaw` (which requires a nonempty `repository` or
`branch` filter).

Response fields are under `data` and use proto-JSON camelCase:
- `summary.buildsWithProfile` / `summary.totalBuilds` — profile coverage using the
  same query's finished-invocation denominator. Low coverage means
  profile conclusions are conditional.
- `summary.avgBuildWallTimeMicros`, `avgExecutionWallMicros`, and `avgActionTotalMicros` —
  build time anatomy and effective action parallelism.
- The `analysis_unavailable` entry in `diagnostics[]` explains that
  `summary.avgAnalysisWallMicros`, `summary.analysisMicrosSum`, and the bucket
  equivalents contain numeric zero placeholders, not measured zero durations;
  `analysis` is absent from `phaseTrends`. Retained profiles mix marker spans,
  time-to-first-action, and concurrent analysis work, so these trends are suppressed. For per-invocation analysis time use `data.profile.analysisSeconds` from
  `get_invocation`, which comes from Bazel's own timing metrics.
- `summary.remoteQueueMicrosSum`, `remoteFetchMicrosSum`,
  `remoteProcessMicrosSum`, `remoteUploadMicrosSum`,
  `remoteOutputDownloadMicrosSum`, and `remoteCacheCheckMicrosSum` — remote phase mix.
- `summary.topBottleneckKind` / `summary.topBottleneckShare` — dominant profile bottleneck
  classification over the selected window.
- `summary.avgPeakMemoryMb`, `avgPeakLoad`, `avgGcTotalMicros`, and
  `majorGcBuildCount` — client resource and Bazel JVM health.
- `summary.skymeldBuildCount`, `summary.skymeldShare`, and
  `bazelVersionDistribution` — build configuration drift and Skymeld adoption signals.
- `buckets` — daily time series for charting build anatomy, remote phase mix, bottleneck movement,
  memory, GC, and Skymeld adoption.
- `phaseTrends`, `bottleneckTrends`, `resourceTrends`, and `mnemonicTrends` — bounded
  low-cardinality profile rollups. Use mnemonic trends to identify action classes, not individual
  targets. Each `phaseTrends` row's `meanSummedSeconds`, `p95SummedSeconds`, `maxSummedSeconds`
  and `totalSummedSeconds` sum that phase's profile events across all of a build's concurrent
  threads and actions, so a per-build figure can far exceed the build's wall time: report it as
  accumulated work, never as a duration, latency, wait, or share of wall time. The remote
  `*MicrosSum` summary fields are summed the same way.
- `diagnostics` — precomputed MCP-friendly findings. Cite the diagnostic, then verify the
  recommendation against summary/trend metrics or a focused drill-down tool.
- `usedRollups` — whether the server used scalable hourly rollups. Prefer rollups for broad
  dashboards; use `forceRaw=true` only for narrow exact/debug reads.

Profile trend workflow:
1. Call `get_profile_trends(lookback="7d")` unless the user chooses another window.
2. Report profile coverage and whether rollups were used.
3. Explain the dominant bottleneck using `summary.topBottleneckKind`, phase sums, and resource trends.
4. Drill down only where the profile points: queue -> infrastructure/remote execution, process ->
   actions and critical path, analysis -> Bazel/rule graph, cache-check -> cache/storage.
5. Pair with `get_critical_path_trends`, `get_remote_action_trends`, `get_cache_trends`, or
   infrastructure tools only when those tools test a specific profile-derived hypothesis.

### Rate and timing conventions

- `summarize_project_trends.coreMetrics.cacheHitRate`, `successRate`, and
  `remoteEnabledRate` use percentages (0–100). `buildCountChange` and
  `durationChange` are relative percentage changes, omitted without a valid baseline.
  `cacheHitRate` is `100 * totalCacheHits / (totalExecutions - totalInternal)`,
  rounded to one decimal place. It uses BEP execution counters excluding internal
  work, not all executions and not Action Cache lookup attempts. When that
  denominator is nonpositive, the returned zero is an unavailable-rate sentinel,
  not a measured 0% hit rate. Keep it separate from `get_cache_trends` and
  `summarize_cache_events`, whose hit rate uses remote Action Cache lookup hits divided
  by hits plus misses.
  `coreMetrics.failed` counts finished invocations with a recorded nonzero exit code
  (including `interrupted`), excluding `unknown` and `in_progress`, so for scopes without
  unfinished rows `passed + failed + unknown = totalInvocations` (`totalBuilds` is a
  compatibility alias).
- **Weekly or window regression workflow:**
  1. Quantify period-over-period changes with `summarize_project_trends(lookback="7d")` and
     `find_slow_invocations(lookback="7d")` (for workload- and action-band-matched median shifts).
  2. Locate the inflection point with `get_build_timeseries` or `summarize_invocation_timeseries`.
  3. Check whether cache hit rate (`get_cache_trends`), remote phase/queue time
     (`get_remote_action_trends`), profile phases (`get_profile_trends`), or test time
     (`get_target_trends`) moved.
  4. Compare a fast baseline invocation before the regression with a slow candidate invocation
     after it using `compare_build_configurations` and the Slow Invocation Flow.
- `get_test_trends.cacheHitRate` and `failureRate` use percentages (0–100).
  `failureRateChange` is a percentage-point difference. Use `cacheableRunCount`
  as the cache-hit denominator; absent comparisons are unavailable, not zero.
  `durationRegressions` compares the mean duration of fresh runs before and after the
  window's midpoint, needs at least 5 runs on each side, and leaves cached results out.
  A run's duration adds up its shards, so a test is listed only when its time per shard
  also rose; a test that was only split into more shards is not listed.
  `bazelTags` filters exact target tags and `includeTagGroups=true` returns up to 20
  overlapping tag groups that must not be summed. Without build filters, tag filters or tag
  groups the answer comes from hourly totals of finished builds: counts and sums are exact,
  p50 and p95 are estimates within about 5%, and `effectiveWindow.complete=false` marks a
  shortened window.
- `get_test_timing` takes `includeCacheComparison=true` only with phase `total`.
  `cacheComparison.cachedBucket` holds durations recorded in reused test results, not cache
  retrieval latency or time saved.
- `get_remote_action_timing` requires an exact case-sensitive mnemonic and
  supported phase. Discover mnemonic spellings with `get_remote_action_trends`;
  no matching timing rows is not evidence of zero queue or execution time.

### Project-Level Action and Activity Tools

These tools are scoped to the authenticated project by the server. Their public inputs use a
bounded `lookback` plus the exact optional filters listed in `tools/list`; they do not accept a
project override or protobuf request object.

- `get_project_activity` — high-level project activity counts and trends. Use for "how active is
  this project?" overview cards and for sanity-checking whether a project is still in use before
  recommending optimizations. `publishCountBuckets` is project-only telemetry and
  cannot honor invocation filters; other breakdowns apply the requested filters.
- `get_failed_action_trends` — top failed actions, daily failure counts, failure-detail breakdown,
  failure novelty, and aborted reasons. Use for project-wide failure pattern analysis when a
  single-build view (`find_actions(result="failed")`) is insufficient.
- `get_flaky_action_trends` — actions with mixed execution outcomes. This is not
  test flakiness; use `get_test_trends` and `get_test_results(status="flaky")` for tests.

---

## Buildbarn Infrastructure Metrics (VictoriaMetrics)

These metrics come from VictoriaMetrics recording rules for Buildbarn components.
Queried via the infrastructure tools, scoped to a build's time window (±2 minute padding).

### Scheduler Metrics
- Queue depth over time (per platform)
- Task arrival and departure rates
- Queue wait time percentiles (50th, 90th, 99th)
- Retry distribution
- Per-platform breakdown

### Worker Fleet Metrics
- Operation rates (executions per second)
- Execution stage timing: queued, input-fetch, execution, output-upload
- CPU user/system p90 rows are action CPU seconds, not utilization percentages.
  Follow the returned unit; CPU efficiency percentages require measured CPU/wall
  duration and a clearly defined action population.
- Memory utilization and pressure
- I/O throughput (block operations)
- File pool statistics

### Storage Metrics
- Operation rates by type: Get, Put, FindMissing
- Latency percentiles per operation type (50th, 90th, 99th)
- Error rates by operation
- Blob size distribution
- Disk eviction insertion age (historical block data; current discard activity
  and retention remain unknown without an independent counter/timestamp)
- Hash-table pressure signals, when the rows carry the documented unit and aggregation;
  a sampled peak does not establish occupancy or sustained pressure
- Eviction-set operation rates, which do not establish block discard activity

### Service Mesh Metrics
- Per-service request rates
- Error rates by gRPC status code
- Latency percentiles (50th, 90th, 99th)
- In-flight request counts
- Top error breakdown

### Cost Metrics (OpenCost)
- `node_total_hourly_cost` per worker node
- CPU, memory, GPU, persistent volume, and network cost breakdown
- Namespace-level cost aggregation
- Cost by controller (deployment or statefulset)

---

## Bazel Action Cache Mechanics

### How an Action Cache key is computed
An action's cache key is the hash of:
1. **Command line** — The exact command to execute (compiler path, flags, etc.)
2. **Input files** — Merkle tree hash of all declared input files
3. **Environment variables** — Only those explicitly declared by the rule
4. **Platform properties** — Execution platform constraints
5. **Output paths** — Declared output file names

If any of these change, the cache key changes and the lookup is a miss.

### Why hermeticity matters
A hermetic action depends only on its declared inputs. Non-hermetic actions read undeclared
state (environment variables, system files, timestamps) which changes the effective inputs
without changing the declared input hash. This causes:
- Cache misses when the same code runs on different machines
- Cache misses when the same code runs at different times
- Non-reproducible builds

### Common hermeticity violations
- `genrule()` that reads from `$HOME` or `/usr/local`
- Actions that embed `__DATE__`, `__TIME__`, or `__TIMESTAMP__`
- Toolchains that are not pinned (using system-installed compilers)
- `workspace_status_command` with volatile keys propagating to stamped actions
- Python rules with `import os; os.environ` in build-time scripts
- Actions that read the `.git` directory for version information

---

## Remote Execution Architecture

### Action lifecycle on Buildbarn
1. **Client submits** — Bazel sends Execute request to the scheduler
2. **Queued** — Scheduler places action in a platform-specific queue
3. **Dispatched** — Scheduler assigns action to an available worker
4. **Input fetch** — Worker downloads the input tree from Content Addressable Storage
5. **Execution** — Worker runs the command in a sandbox
6. **Output upload** — Worker uploads outputs to Content Addressable Storage
7. **Result cached** — Action Cache entry created for future lookups
8. **Client notified** — Bazel receives the result

### Where time is spent
- Steps 2-3 (queue): Depends on worker availability. Shows as queue_ms.
- Step 4 (fetch): Depends on input tree size and storage latency. Shows as input_fetch_ms.
- Step 5 (execute): Depends on action complexity. Shows as execution_ms.
- Step 6 (upload): Depends on output size and storage latency. Shows as output_upload_ms.

### Buildbarn concepts
- **Instance name**: A routing and cache key scope configured by the deployment. It does not
  by itself provide authorization or physical storage isolation; verify the deployment's
  access controls. `hierarchicalInstanceNames: true` permits parent-instance traversal
  where configured.
- **Platform properties**: Key-value pairs that match actions to compatible workers
  (operating system family, container image, instruction set architecture, etc.)
- **Content Addressable Storage**: Stores all blobs (inputs, outputs) by content hash. With
  content-defined chunking (CDC), it is two stores: chunks, plus a chunk mapping store
  (`cms`) that lists each large blob's chunks
- **Action Cache**: Maps action keys to result metadata (output digests)
- **Completeness checking**: Validates Action Cache entries reference blobs that still exist
  in Content Addressable Storage before returning them
- **Shared namespace**: Cloud and on-prem infrastructure reads resolve the project's saved
  Managed Namespace. Its name is arbitrary. Pools and namespace telemetry cover all clients
  of those resources, even when only one project is registered; project analytics remain
  separately scoped. A worker's instance-name prefix narrows which instances it serves,
  without proving project exclusivity; an empty prefix serves all matching instances.
  Use server-provided deployment and caller authority when proposing operator changes.

---

## Buildbarn Architecture Deep Dive

### Component Architecture

**Request flow**: Bazel client → bb-storage frontend → two paths diverge:

1. **Storage path**: The frontend serves blob RPCs and routes storage objects by digest hash.
   Under CDC, a large blob has multiple chunk objects and a mapping object that can reside
   on different shards. Reading or uploading one blob can depend on several shards.
   Inspect the frontend's rendered cache configuration before describing it as stateless.

2. **Execution path**: Frontend forwards Execute requests to bb-scheduler (single instance),
   which maintains per-platform queues and dispatches to bb-worker instances. Each bb-worker
   downloads inputs from Content Addressable Storage, delegates sandboxed execution to an
   isolated bb-runner process, then uploads outputs back to Content Addressable Storage.

### bb-storage: The Storage Layer

#### Local Storage Backend
The primary on-disk backend (`LocalBlobAccess`) concatenates blobs into a large file or raw
block device, indexed by a fixed-size open-addressed **key-location map** that preferentially
displaces older entries, making it self-cleaning with no garbage collection — and meaning it
**never grows**: sizing it is an explicit operator decision.

**Block rotation model**: The storage is divided into fixed-size blocks that serve four
roles. **The block is the unit of eviction** — when the oldest *new* block fills, the ranges
rotate forward and the oldest *old* block is discarded whole; there is no per-blob garbage
collection:

1. **Old blocks** (typical: 8): When a blob in an old block is read, it is copied forward
   to a new block ("refresh"). This implements pseudo least-recently-used eviction —
   frequently accessed blobs survive longer. Fewer old blocks makes eviction more
   first-in-first-out. More old blocks improves retention of hot data but stores duplicates.
2. **Current blocks** (typical: 24-30): Stable storage. Should be the majority of the device.
   No copy-forward overhead for reads.
3. **New blocks**: Where new writes and copy-forward data land. Content Addressable Storage
   should use 3 (2-4 acceptable) to spread write load and stagger expiration. The Action
   Cache, Chunk Mapping Storage (CMS), Initial Size Class Cache, and File System Access Cache are mutable stores and
   **must use 1** — bb-storage refuses to start them otherwise.
4. **Spare blocks** (typical: 3): Buffer so ongoing reads can complete before a rotated-out
   block is recycled. Applies to `blocksOnBlockDevice` with file-backed *and* raw-device
   sources. Too few risks `No unused blocks available` write failures.

**Key sizing formula**: `block size = floor(sector count / total_blocks) * sector size`,
and one block is the **largest object** that store holds. The sector size is the host's
`max(st_blksize, page size)` (4096 bytes in practice), and a file is rounded up to whole sectors.
For a file, `sector count = ceil(sizeBytes / sector size)`; for a raw device, use its
reported sector count. Sector-aligned file sizes reduce to the familiar byte formula.
More than 100 total blocks is a startup failure. `analyze_buildbarn_storage` returns these values
per store under `data.geometry.stores[]` (`blockSizeBytes`, `usableCapacityBytes`,
`maximumObjectSizeBytes`, `objectKind`, with `data.geometry.sectorSizeAssumption`). Quote
`maximumObjectSizeBytes` together with `objectKind`:
- `blob` (an unchunked store): one block is the largest blob, and `maximumBlobSizeBytes` is
  reported only here.
- `chunk` (a CDC CAS's chunk store): one encoded chunk record must fit in a block. The
  record is ZSTD encoded; neither the decoded chunk's digest size nor a whole blob's size
  is the physical record size. A blob spans many chunks, so the block size is **not** a
  blob-size limit.
- `chunk_mapping` (the `cms` store): one blob's chunk list (36 bytes per SHA-256 chunk digest plus a
  32-byte checksum) must fit in one block.

Under CDC a CMS block bounds the number of entries in one stored chunk mapping.
`contentAddressableStorageServer.maximumChunkCount` separately limits the chunk lists
accepted by RegisterChunkMapping and SpliceBlob; it is not a universal ByteStream upload limit.
In the upgraded implementation, an omitted or zero value is a zero RPC chunk-count limit,
not unlimited. Do not turn a typical chunk size or the approximate `count * min * 1.338`
planning estimate into a hard blob-size ceiling. Never present a `chunk` or `chunk_mapping`
block size as a blob limit. Check `data.geometry.status` and `reason` first: `unavailable` (on
on-prem installs, `reasonCode` `jsonnet_not_configured`) and `not_permitted` do not supply
geometry. Even when it is `computed`, inspect each store's status and quote only computed entries
rather than recomputing them. A `device_size_unknown` entry needs the actual raw device size
before calculation; an `invalid` entry identifies a layout bb-storage rejects. Missing geometry is
not zero capacity.

**Configuration schemas**: Buildbarn configurations use the `cdc` schema. bb-browser has no
CDC release, so its configuration uses `pre_cdc`; a field only `pre_cdc` defines is valid in
bb-browser's configuration alone. With `schema` omitted, the schema tools try `cdc` first and
then `pre_cdc`. The CDC schema nests the key-location map
(`keyLocationMap { inMemory | onBlockDevice, maximumGetAttempts, maximumPutAttempts }`), renames
`browserUrl` to `portalUrl` (scheduler: `deprecatedPortalUrl`) and `adminHttpServers` /
`adminRoutePrefix` to `deprecated*`, and removes the old `dataIntegrityValidationCache`.
Compression-pool support depends on the service and binary revision: the upgraded Hermetiq
bb-storage fork supports top-level `zstdPool` and `supportedCompressors`. Resolve the exact
service path against its schema before recommending it or claiming it was removed;
bb-browser and bb-replicator exist only pre-CDC. Name fields in the shape the deployed config
uses. Raw configs are migrated at a namespace's cutover with
`bep-nats buildbarn-config migrate [--check] [--chart-dir DIR] PATH...`; chart-values-only
installs need no migration.

**Key-location map configuration** (pre-CDC flat names; CDC uses
`keyLocationMap.maximumGetAttempts` / `maximumPutAttempts`):
- `keyLocationMapMaximumGetAttempts`: 16 (recommended). Controls hash slot probes before
  declaring a miss. Unset or zero makes every lookup probe one slot.
- `keyLocationMapMaximumPutAttempts`: 64 (recommended). Unset or zero silently drops every insert.
- The 2-10x expected live object count rule is a planning heuristic, not a verdict
  on the configured map. Apply it only with a representative measured mean object size
  and established object population or capacity, and state the uncertainty.
  In-memory maps cost ~64 bytes per entry of eagerly allocated heap; on-disk maps ~66 bytes
  per record, with the record count automatically rounded down to a prime (no need to
  pre-compute primes).
- On CDC releases, `cas_blob_size_*` measures **uncompressed chunk digest sizes**, not
  physical compressed records or whole blob sizes. Its bucket bounds cannot supply the
  representative stored-record mean needed for disk-to-key-location-map sizing.
- An undersized map fails **silently**: inserts displace older entries and eventually drop,
  so blob bytes stay on disk but become unreachable. Watch the `hash_get_too_many_attempts`
  and `hash_put_too_many_iterations` rows in `get_storage_health`; a positive peak with
  the documented ops-per-second unit and peak aggregation shows pressure at some point,
  not sustained pressure, resident count or a new map size. Assess map headroom when
  considering additional block capacity, without assuming expansion will worsen eviction.
- Can be stored in-memory (process-local) or on a block device; verify backing storage
  and lifecycle before claiming persistence.

**Persistence**: a store survives restarts only when three pieces survive together — the
blocks, the key-location map, and the `persistent` state directory. Verify the mounted
configuration and backing storage and lifecycle of each before claiming that a store
survives a restart or reschedule. An in-memory map is process-local; it does not establish
what happened on a particular historical restart or that the operator intended or accepted
a cache-only design. `minimumEpochInterval` controls state sync frequency (default 300
seconds), which also bounds crash loss to roughly that window. On SIGTERM, data is synced
before shutdown (two full device syncs — give the pod enough termination grace).
**Changing the block layout can make a persistent store discard ALL of its data on the
next start** — treat geometry changes as planned cache flushes. Redistributing old, current
and new counts while preserving their total leaves the derived block size unchanged, but
does not establish persistence compatibility. Compare the complete layout, not only block size.

#### Sharding
Distributes storage objects across backends by digest hash, with a `weight` for proportional
allocation. Under CDC, chunks and mappings are distinct objects, so unavailable content
is not proportional to a shard's weight: many blobs can depend on chunks on the same shard.

**Topology options**:
- **Sharded only**: Objects are assigned to shards; no redundancy follows from sharding.
  A temporary outage makes assigned objects unavailable, not necessarily physically lost.
- **Mirrored only**: Redundant backends can repair missing objects under the configured
  replication rules. Verify Get, Put and FindMissing behavior independently.
- **Sharded + mirrored**: Combines distribution and redundant copies. This alone does not
  prove rolling-upgrade or node-outage tolerance: the configured mirrored/readFallback
  paths may fall back only on NotFound and propagate Unavailable. Trace each wrapper's
  error behavior before claiming failover.

**Replicator types** (for mirrored setups):
- `local`: Immediate client-side copy. Simple but can be slow under high concurrency.
- `queued`: Deduplicated queue with sequential execution. Better for high-write workloads.
- `concurrency_limiting`: Bounded concurrent requests. Prevents network saturation.

Repair traffic can amplify load when copies are missing. Establish discard activity,
request traffic and backend capacity before recommending more storage or replication.

#### Completeness Checking
Wraps the Action Cache. Before returning an action result, validates all referenced output
blobs exist in Content Addressable Storage. Critical for builds without the bytes.

Configuration: `maximumTotalTreeSizeBytes` limits directory tree validation size.
Hermetiq uses 64 MB (development) / 256 MB (production).

#### Existence Caching
Caches blob existence checks to reduce round-trips. Useful when frontends handle high
FindMissingBlobs request rates from many concurrent Bazel clients.

#### Action Result Expiring
Forces periodic rebuilds by expiring Action Cache entries after a configurable duration.
Computed from `worker_completed_timestamp` with deterministic jitter to prevent rebuild
storms. `maximumValidityJitter` must be **nonzero**: an explicit `'0s'` panics on the first
Action Cache hit, and leaving it unset fails startup. `minimumTimestamp` is a manual flush
knob — setting it to "now" hides every previously cached result without touching the
Content Addressable Storage.

### bb-scheduler: The Dispatcher

#### Queue Architecture
Maintains **platform queues** — separate queues for each unique combination of instance name
prefix and platform properties. Actions match to queues by their requested platform.

**Key parameters**:
- `platformQueueWithNoWorkersTimeout`: 900 seconds (15 minutes). Queues with no registered
  workers are garbage-collected after this duration.
- `defaultExecutionTimeout`: 1800 seconds (30 minutes). Maximum action execution time.
- `maximumExecutionTimeout`: 7200 seconds (2 hours). Hard ceiling.

#### Invocation Stickiness
Keeps workers assigned to the same Bazel invocation for a configured duration. Benefits:
file cache locality and reduced storage reads. Tradeoff: can cause load imbalance.

#### Size Class Routing
The **Initial Size Class Cache** (ISCC) records execution times and outcomes by
command digest and platform within an instance. The feedback-driven analyzer
uses that history to choose a starting class. A failure on a smaller class
retries on the largest. Each class has its own queue. The analyzer cannot
redirect queued work just because another class has idle slots. Check the
effective router and analyzer before attributing placement to ISCC. Enabling
the store alone does not establish that a platform uses multiple classes.

#### Task Deduplication
Separates **operations** (client-visible, tied to invocations) from **tasks** (actual work).
If two concurrent builds request the same action, it executes only once.

#### Demultiplexing
Routes actions to different scheduling backends based on platform properties (for example,
container image). Hermetiq production uses this for multiple container environments.

### bb-worker: The Executor

#### Input Population Strategies

**Native (hardlinking)**:
Downloads all input files from Content Addressable Storage into a file cache, then hardlinks
into the build directory. Population time proportional to file count. Good when actions read
most of their inputs.

File cache parameters:
- `maximumCacheFileCount`: Hermetiq uses 10,000 (development) / 100,000 (production)
- `maximumCacheSizeBytes`: Hermetiq uses 1 GB (development) / 5 GB (production)
- `cacheReplacementPolicy`: Least recently used

**Virtual filesystem (FUSE or NFSv4)**:
Mounts virtual filesystem exposing input tree. Files fetched lazily on first read. Massively
reduces storage reads for over-specified actions. Requires privileged container mode.

**Prefetching** (companion to virtual filesystem):
Profiles which files actions actually access. Stores access patterns as Bloom filters. On
subsequent executions, pre-downloads predicted files in parallel. Workers spend <1% of time
fetching inputs with prefetching enabled.

#### Concurrency and Resource Management
- `concurrency`: Parallel actions per runner. Hermetiq uses 8 (development) / 11 (production).
- `inputDownloadConcurrency`: Parallel storage reads for input staging. Hermetiq uses 9-10.
- `outputUploadConcurrency`: Parallel storage writes for output staging. Hermetiq uses 11.
- `maximumFilePoolFileCount` / `maximumFilePoolSizeBytes`: Per-action temp file limits.

#### Directory Cache
In-memory cache for directory metadata objects. Reduces storage round-trips.
Hermetiq: 1,000 entries / 1 MB (development), 5,000 entries / 10 MB (production).

#### Completed Action Logging
Workers forward execution metadata to Hermetiq's analytics service via gRPC.
`maximumSendQueueSize`: 1,000 (buffers if the logger is temporarily unavailable).

### bb-runner: Execution Isolation
Two variants:
- **bb_runner_bare**: Expects tools pre-installed on the host.
- **bb_runner_installer**: Provides its own execution environment.

Worker ↔ runner communication uses gRPC over a Unix socket for security isolation.

#### The `container-image` property is a matching key, not an image to pull

Buildbarn **does not pull the `container-image` platform property**. Unlike some remote execution
services, there is no per-action container launch. The property is only an opaque string the
scheduler uses to route an action to a platform queue. The userspace an action actually executes in
comes from the **runner container image** in the worker pool's Deployment pod spec.

Consequences:
- A pool can advertise `container-image: docker://example/build@sha256:abc…` while its runner image
  is something entirely different. Deployments do this deliberately so clients that hardcode an
  image digest can match a pool that provides an equivalent toolchain. It is a promise the operator
  keeps manually — nothing validates it.
- When the two drift, actions schedule and execute normally, then fail inside the wrong userspace.
  The Bazel-visible error is a dynamic loader failure, not a build error: `version 'GLIBC_x.y' not
  found`, `cannot open shared object file`, `cannot execute binary file`, a missing ELF interpreter,
  or a missing interpreter such as `/usr/bin/env python3`.
- Hermetic toolchains sharpen this. When Bazel stages a toolchain into the action input tree (the
  failing executable path is under `external/`, e.g. `external/llvm_toolchain_llvm/bin/clang`), that
  binary comes from the repository's toolchain pin, not the image. Bumping such a pin can raise the
  binary's libc floor above what the worker image provides. The toolchain is then *newer* than the
  execution environment, and the image is the stale side.
- `dockerPrivileged`, `dockerNetwork`, and `dockerAddCapabilities` are likewise inert matching keys.
  Real pod privileges come from the worker Deployment's `securityContext`.

Base image to glibc, for judging whether a required symbol version can possibly resolve:

| Base image | glibc |
|------------|-------|
| Ubuntu 20.04 | 2.31 |
| Ubuntu 22.04 | 2.35 |
| Ubuntu 24.04 | 2.39 |
| Debian 11 bullseye | 2.31 |
| Debian 12 bookworm | 2.36 |
| Debian 13 trixie | 2.41 |

Use `list_rbe_workers` or `get_rbe_worker` to inspect each pool's `runnerImage` and
`imagePlatformPinning` (avoid guessing the runner image from the mixed
`list_worker_pools.images` array, which can include Docker sidecars). Because worker
tools return current snapshots, confirm whether the image changed when investigating
an older invocation.

### Deployment Configuration Values

Concrete sizing values (disk sizes, key-location-map entries, block counts, shard counts,
message limits, worker concurrency) drift per deployment and per release — do not quote
remembered numbers. Fetch the live values with `analyze_buildbarn_storage` (configuration discovery,
secret scanning, and computed block geometry where available) without a store filter, followed
by `get_buildbarn_config` (raw jsonnet). Both return only
ConfigMaps an installed Buildbarn workload mounts or reads unless you pass `includeUnmounted=true`;
check `data.scope`, `data.scopeReason`, and each entry's `mounted` field. Take the CAS/CMS/AC/ISCC/FSAC
mapping from `data.configurations[].stores` and the `data.configurations[].fields` behind it rather
than from filenames, then correlate with
`get_storage_health` / `get_worker_fleet_health` / `get_scheduler_health` before recommending
changes.

### VictoriaMetrics Recording Rules

Hermetiq ships 50+ recording rules for Buildbarn metrics, named
`<label_list>:<metric>:<aggregation>` — e.g.
`outcome_storage_type:buildbarn_blobstore_hashing_key_location_map_put_iterations_count:irate1m`.

**Storage rules**:
- `backend_type_kubernetes_service_operation_storage_type:buildbarn_blobstore_blob_access_operations_started:irate1m` — operation rates by type and backend
- `backend_type_kubernetes_service_le_operation_storage_type:buildbarn_blobstore_blob_access_operations_duration_seconds_bucket:irate1m` — latency distribution
- `storage_type:buildbarn_blobstore_hashing_key_location_map_put_too_many_iterations:irate1m` and `...get_too_many_attempts:irate1m` — key-location-map probe exhaustion (a positive sampled peak indicates pressure occurred in the window; corroborate with mounted map configuration and time-resolved evidence before resizing)
- `kubernetes_shard_storage_type:buildbarn_blobstore_old_current_new_location_blob_map_last_removed_old_block_insertion_time_seconds:min` — insertion age of the last discarded block per shard (not its discard timestamp)

**Scheduler rules**:
- `instance_name_prefix_platform_size_class:buildbarn_builder_in_memory_build_queue_tasks_queued:sum` / `:executing:sum` / `:completed:sum` — queue depth by platform and size class
- `instance_name_prefix_le_platform_size_class:buildbarn_builder_in_memory_build_queue_tasks_queued_duration_seconds_bucket:irate1m` — queue wait distribution

**Worker rules**:
- `kubernetes_service_le_stage:buildbarn_builder_build_executor_duration_seconds_bucket:irate1m` — execution stage timing
- `kubernetes_service_le:buildbarn_builder_build_executor_posix_*` — CPU, memory, I/O resource distributions
- `kubernetes_service_le_operation:buildbarn_builder_build_executor_file_pool_operations_*` — temp file pool statistics

**Service mesh rules**:
- `grpc_code_grpc_method_grpc_service_kubernetes_service:grpc_server_handled:irate1m` / `...:grpc_client_handled:irate1m` — request and error rates
- `grpc_method_grpc_service_kubernetes_service_le:grpc_server_handling_seconds_bucket:irate1m` — latency distribution

---
