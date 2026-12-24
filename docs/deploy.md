# Deploying the Function App

## Personal task web and Telegram pilot

The implementation and exact setting inventory are in
[task-workspace.md](task-workspace.md). Both new flags default off. No new
infrastructure, identity registration, secrets, host settings or live auth
configuration were created by the local implementation. An unanswered approval
gate is not approval.

The release coordinator owns these ordered gates:

1. Independently review mindMe and memex together, run full synthetic suites,
   feed the real gateway's exported request fixtures through memex's validator,
   run leak audits, and preserve/publish the reviewed code through checked PRs.
2. Obtain explicit approval for the personal-directory confidential registration,
   its exact existing-host callback, the two Key Vault secrets, HTTPS-only host
   setting and runtime settings. Confirm exact signed owner `tid`/`oid` and
   `idp: live.com`; do not infer a consumer subject from a CLI object ID.
   No Graph permissions or `offline_access` are required.
3. Deploy the compatible memex task-context, refinement, completion and
   receipt-bound publication contract first. Keep its native checks and exact
   manifest gate intact. Generic task writes must not silently gain merge authority.
4. Explicitly publish the intended mindMe package to the existing host, initially
   leaving `MINDME_TASKS_ENABLED=false` and `MINDME_WEB_ENABLED=false`. The current
   `tests.yml` does not deploy. Include the checked-in `harness/web` static assets.
5. At the approved configuration gate, set the documented runtime placeholders
   securely, confirm resolved Key Vault references and HTTPS-only, then enable
   only the authorized owner surface. The owner performs Microsoft sign-in and
   consent; never fabricate a local auth success. Do not turn on global EasyAuth,
   which would interfere with Telegram and Function-key tools.
   Set the explicitly agreed IANA `MINDME_TASKS_TIMEZONE` before enabling Tasks.
   Do not copy a personal device zone into source or silently default the owner
   calendar to UTC. This setting does not change UTC auth, budget or expiry clocks.
6. Only with explicit live-test authorization, verify a synthetic capture ->
   exact proposal -> approval -> native-checked canonical publication ->
   bounded preparation -> owner-verified closure cycle. Observe actual replay,
   fresh-source and wrong-owner behavior without real personal tasks/messages.
   Record deployed commits and the live result, not just a green test run.

The incremental target remains EUR 10/month across the existing resources.
Application counters and review-capacity limits bound new optional work, but do
not replace checking combined Azure/GitHub usage. No new model or paid web host is
required. A larger spend needs its separate justification/approval.

Rollback disables the two new flags. Preserve the existing private ledger and
writer receipts so uncertain operations cannot be replayed as new tasks.

## Canonical portal domain cutover

The optional legacy navigation redirect does not provision DNS, TLS or an
identity registration. The release coordinator owns those live changes and the
code deployment. Keep one auth/data/action origin, not a multi-origin cookie or
proxy arrangement. Use this ordering for the approved move from
`https://vault.naurolabs.com` to `https://mindme.naurolabs.com`:

1. Independently review the narrow routing change, run the focused auth/web/HTTP
   regressions and privacy audit, and publish through the checked PR process.
   A merge or passing workflow is not a deployment.
2. Verify the personal Azure identity and existing budget before any live
   deployment. Stage the new DNS ownership records, hostname binding and valid
   HTTPS certificate on the existing Function App. Retain the legacy hostname
   and certificate; no new hosting plan, model or public storage is needed.
3. Add the exact Web callback
   `https://mindme.naurolabs.com/api/tasks/auth/callback` to the existing personal
   confidential registration before switching origins. Preserve prior callbacks
   during the transition; do not change owner, audience, permissions, secrets,
   cookie key, or global EasyAuth.
4. Deploy the reviewed code while `MINDME_WEB_ORIGIN=https://vault.naurolabs.com`
   and `MINDME_WEB_REDIRECT_ORIGINS` is unset/empty. Verify existing navigation.
   Do not list the current canonical origin as its own redirect alias.
5. Switch these two runtime settings together, only after the new host's HTTPS
   and callback are ready:
   `MINDME_WEB_ORIGIN=https://mindme.naurolabs.com` and
   `MINDME_WEB_REDIRECT_ORIGINS=https://vault.naurolabs.com`.
   Leave all other approved flags, identity settings, budgets, models, Telegram
   and tool URLs unchanged. Old host-only cookies are not copied; the owner must
   start a new sign-in on the canonical host. In-flight old-origin callbacks
   are rejected and require a fresh sign-in, never code forwarding.
6. Verify legacy root, bookmarked shell/fragments and sign-in GETs reach their
   fixed canonical destinations without query data or cookies. Verify canonical
   owner sign-in and CSRF, and that legacy POSTs/callbacks/data APIs are rejected
   rather than replayed. Confirm existing Telegram/tool route contracts remain
   unchanged without executing real work. Record the deployed commit and actual
   live results separately from offline test evidence.

To roll back the cutover, restore `MINDME_WEB_ORIGIN=https://vault.naurolabs.com`
and clear `MINDME_WEB_REDIRECT_ORIGINS` together, keeping the old HTTPS binding
and callback available. Do not delete auth/action receipts or share cookies to
recover access. Remove obsolete identity callbacks or hostname bindings only
in a separately approved cleanup, after the rollback window.

## AI task assistance rollout

This release adds no resource, public storage, OAuth permission, identity role,
model deployment or timer. Read-only checks on 2026-10-13 confirmed that the
existing mindMe Foundry account has `gpt-6-luna`, `gpt-6-sol` and
`gpt-4o-mini-transcribe`. The Function's existing user-assigned identity has
`Cognitive Services User` at that account scope. `gpt-6-astra` was not deployed;
complex chat uses Sol, without creating another deployment. These are
configuration checks, not a live inference or deployment success claim.

| Setting | Default / constraint |
|---|---|
| `MINDME_ASSIST_ENABLED` | `false`; enable only after backend/frontend integration and checked deployment |
| `MINDME_ASSIST_AUTO_APPLY` | `true`; owner's standing authority for permitted ordinary task edits; false restores proposals |
| `MINDME_ASSIST_MONTHLY_EUR` | `12`; positive EUR value at most `20`; daily allocation is monthly/20 |
| `MINDME_ASSIST_MODEL` | `gpt-6-luna`, routine capture/detail/estimate/next/quick assistance |
| `MINDME_ASSIST_PLANNER_MODEL` | `gpt-6-sol`, planning/resolution/learning |
| `MINDME_ASSIST_ORCHESTRATOR_MODEL` | `gpt-6-sol`, complex chat fallback when Astra is unavailable |
| `MINDME_ASSIST_TRANSCRIPTION_MODEL` | `gpt-transcribe` (`2026-07-28`), English/Russian and mixed speech; usage is reported as audio seconds |
| `MINDME_ASSIST_MODEL_PRICES_JSON` | `{}`; per-deployment positive `input_eur_per_1m` / `output_eur_per_1m`; conservative fallback EUR 10 / 50 per million tokens, not an advertised model tariff |
| `MINDME_ASSIST_TRANSCRIPTION_EUR_PER_MINUTE` | `0.006`; positive estimated EUR/minute, measured validated audio duration |
| `MINDME_ASSIST_MAX_OUTPUT_TOKENS` | `2400`; bounded `128`-`4000`, shared by reservation and the SDK request |

Existing preparation/research count and review-capacity limits remain unchanged.
The owner approved a combined EUR 20/month ceiling, not EUR 20 for every
component. Assist estimates and reservations do not replace monitoring combined
Azure/GitHub spend. Configure conservative model prices before enabling it.
The price JSON keys must match configured deployment names, for example
`{"gpt-6-luna":{"input_eur_per_1m":10,"output_eur_per_1m":50},"gpt-6-sol":{"input_eur_per_1m":10,"output_eur_per_1m":50}}`.
Those example rates are conservative application estimates, not verified Azure
prices. Replace them only with reviewed deployment-specific EUR estimates;
zero/negative or unconfigured-model overrides are rejected.
Existing transcription settings retain their legacy optional behavior; the
new assist transcription deployment applies only behind the assist flag.

After the coordinator approves merging both checked PRs, deploy from a clean
checkout of their exact reviewed revision. Do not publish a dirty worktree or
mistake a green unit-test workflow for deployment:

```powershell
git fetch origin --quiet
$release = "<reviewed-merged-commit>"
git rev-parse HEAD
git status --porcelain
# Both outputs must establish the exact intended revision and a clean tree.
gh run list --repo samoletovs/mindMe --commit $release --workflow tests.yml
# Require the native test run for this exact revision to pass.
az account show
# Verify the personal identity/subscription privately; never paste identifiers.
az functionapp config appsettings set -g foundrylab-rg -n func-mindme-ymcptc `
  --settings MINDME_ASSIST_ENABLED=false --output none
Set-Location harness
func azure functionapp publish func-mindme-ymcptc --python
Set-Location ..
az functionapp config appsettings set -g foundrylab-rg -n func-mindme-ymcptc `
  --settings MINDME_ASSIST_AUTO_APPLY=true MINDME_ASSIST_MONTHLY_EUR=12 `
  MINDME_ASSIST_MODEL=gpt-6-luna MINDME_ASSIST_PLANNER_MODEL=gpt-6-sol `
  MINDME_ASSIST_ORCHESTRATOR_MODEL=gpt-6-sol `
  MINDME_ASSIST_TRANSCRIPTION_MODEL=gpt-transcribe `
  MINDME_ASSIST_TRANSCRIPTION_EUR_PER_MINUTE=0.006 `
  "MINDME_ASSIST_MODEL_PRICES_JSON={}" `
  MINDME_ASSIST_MAX_OUTPUT_TOKENS=2400 --output none
# Configure the audited model prices, verify remaining combined budget,
# resolved existing secrets, owner sign-in, and native writer readiness first.
# Only then, with the coordinator's deployment instruction:
az functionapp config appsettings set -g foundrylab-rg -n func-mindme-ymcptc `
  --settings MINDME_ASSIST_ENABLED=true --output none
```

Synthetic live acceptance must check both English and Russian task voice,
typed chat, deterministic board moves, fresh-source validation, actual
publication receipts, Undo and unconfirmed-delivery replay. No real task should
be closed for a smoke test. Register `/tasks`, `/next` and `/plan` using the
existing `scripts/dev/set_bot_commands.py` after publishing. Record the deployed
revision and actual results. Roll back with `MINDME_ASSIST_ENABLED=false`;
do not erase private assist/writer receipts to clear an uncertain request.

## Telegram copy rollout

Plain-English copy has three delivery surfaces; updating one does not update all:

1. Deploy `harness/` including `telegram_voice.py`. It supplies live daily/weekly,
   knowledge and vault-evolve prompts plus fixed Telegram messages.
2. Register a new companion version with `scripts/dev/create_agent.py` using the
   existing configured project, model and authenticated tools connection. Both
   phase prompts import the same voice guidance. The registration workflow needs
   the full checkout, including `harness/telegram_voice.py`.
3. Refresh Telegram command descriptions with `scripts/dev/set_bot_commands.py`.
   No new flag, model, callback format, state migration or timer is needed.

The checked-in `tests.yml` workflow runs tests only; it does not publish Functions
or register the companion. Publish `harness/` from the intended clean checkout,
not from another worktree. A green test workflow is not proof that this commit is
running in Azure. Record the published package/commit and registered agent version.

After approved deployment, check an ordinary question and **More details** on a
saved recap. The latter must add useful explanation rather than repeat the recap.
Confirm source claims remain qualified and links still point to their evidence.
Inspect `/help`, `/briefing details`, `/review sources` and a proposal explanation.
Do not approve real work just to test copy. Existing saved delivery text is not
rewritten or resent: new prompts apply to newly generated messages.

The default recap is rendered by memex. mindMe keeps `cap1|explain|<key>`,
Dig/Apply preparation, feedback and topic commands compatible with it. A local
mocked test proves routing and prompt construction, not live model wording;
record the live sample and deployed/registered versions after rollout.

## Markets rollout

The markets brief and price alerts are implemented behind `MINDME_MARKETS_ENABLED`
(default off). Merging the code enables nothing. The exact steps are in
[markets.md](markets.md#enable):

1. Run this file's [pre-deploy checklist](#pre-deploy-checklist): the personal
   subscription and the remaining budget come first.
2. Store a free EODHD token as the `markets-eod-api-key` Key Vault secret and set
   `MINDME_MARKETS_EOD_API_KEY` to its Key Vault reference. Never put the token in a file.
3. Publish `harness/`, set `MINDME_MARKETS_ENABLED=true`, then refresh the command menu
   with `scripts/dev/set_bot_commands.py`.
4. In Telegram: `/briefing +markets`, `/markets`, then `/watch` and `/alert`.
5. Record the deployed revision and the first `markets check done` and
   `weekly markets brief sent` traces.

It adds no timer, model call, Azure resource or paid plan. Roll back with
`MINDME_MARKETS_ENABLED=false`; the private `markets-*.json` blobs remain until deleted.

## Daily idea rollout

The 2026-12-13 redesign of the daily review and the morning overview adds no timer,
model deployment or Azure resource. It needs one new setting and one label:

1. Run this file's [pre-deploy checklist](#pre-deploy-checklist).
2. Create the label once: `gh label create idea --repo samoletovs/mindVault --description "Daily idea to investigate on a laptop"`.
   No mindVault workflow acts on it; memex watches only pull requests.
3. Publish `harness/` from the merged, clean checkout.
4. Set `MINDME_IDEA_WEB_SEARCH=true` (Tell me more may search the web for the idea's
   one public question) with `az functionapp config appsettings set`. Leave
   `MINDME_IDEA_ISSUE_REPO` unset to use `DIG_REPO`. Only cards made after this step
   show a web question, and only a shown question is ever searched.
5. Check `/api/health`, then `/help` and `/evolve` in Telegram. The next morning,
   check the overview and, if an idea is sent, Tell me more and Create GitHub issue.

Roll back the web step with `MINDME_IDEA_WEB_SEARCH=false`. The rest rolls back by
publishing the previous revision; it ignores the new saved idea fields, which expire
with their 14-day records.

**Deployed** 2026-12-13 14:36 UTC from `0b560b5` (#61) with
`func azure functionapp publish func-mindme-ymcptc --python` (12 functions). Before the
publish, `check-deploy-readiness.ps1` returned READY, the Key Vault checks passed, and
the `Tests` run for that commit passed. `MINDME_IDEA_WEB_SEARCH=true` was set right after
the publish. The `idea` label was created in mindVault before the publish. Afterwards `/api/health` returned 200,
Telegram `getWebhookInfo` showed no pending updates and no error, and App Insights showed
0 errors and 0 exceptions since 14:30 UTC. The `companion` agent (version 8) already had
the ASD-STE100 instructions, identical to `create_agent.py`, so it was not registered
again. Today's idea had already been sent in the old format. The first new card and
morning overview are due on 2026-12-14 at 07:30 UTC.

## Verified action-briefing release: 2026-09-13

- memex [PR #3](https://github.com/samoletovs/memex/pull/3) merged as `0c9730f`;
  [CI/CD run 34757684429](https://github.com/samoletovs/memex/actions/runs/34757684429)
  passed its quality and deployment jobs.
- mindMe [PR #3](https://github.com/samoletovs/mindMe/pull/3) introduced the feature.
  Live acceptance found an initial-baseline grounding failure; [PR #4](https://github.com/samoletovs/mindMe/pull/4)
  constrained schema paths/kinds to actual inputs and made repeated declines
  idempotent. Final deployed runtime: `c0c7a719`, remote-built for Python 3.11.
- Full local suites: **558 mindMe tests and 316 memex tests passed**. GitHub checks
  passed before each merge. Bicep and scoped central privacy checks passed.
- `MINDME_ACTION_BRIEFING_ENABLED=true`, using the existing `gpt-6-luna`
  deployment. `MEMEX_ACTION_URL` resolves the existing vault's `memex-action-url`
  secret with a dedicated function-scoped key, not a reused state-function key.
- Health/auth checks passed: anonymous tools/action requests rejected, incorrect
  webhook secret rejected, authenticated legacy `/ping` delivered.
- The real `/briefing now` returned HTTP 200 and persisted a `sent` receipt for
  both its summary and proposal messages. No failed output advanced delivery state.
- A clearly labelled synthetic feedback record exercised actual Telegram reply
  routing, duplicate decline, correction persistence, recall in a subsequent live
  briefing, and `/memory forget`. Its memory/proposal/message binding were removed.
  No real task or user decision was changed.
- A real synthetic `ActionGateway` submission returned the same durable receipt on
  replay. Test [PR #263](https://github.com/samoletovs/mindVault/pull/263) was closed
  without merging and its temporary branch removed; canonical tasks were unchanged.
- The non-sensitive goals/tasks were published in [mindVault PR #260](https://github.com/samoletovs/mindVault/pull/260).
  The sensitive mirror was not uploaded or refreshed; its freshness warnings remain
  meaningful and independent of canonical GitHub context.

The personalized next scheduled morning run and usefulness over subsequent weeks
are ongoing observation, not established by this release trial.

## Action briefing rollout

The action-oriented briefing is implemented behind a default-off flag. This section
is the repeatable rollout procedure; the verified release above records actual state.

1. Run the affected mindMe and memex tests and central-pattern leak audits. Preserve
   unrelated local edits. Verify the signed-in personal Azure identity and remaining
   project budget; deployment requires explicit approval.
2. Deploy memex's versioned task-state/action handlers first. Verify that unauthenticated
   `/personal_action` requests are rejected. Use synthetic inputs for any write trial,
   and remove only specifically identified test artifacts afterward.
3. Configure mindMe's `MEMEX_ACTION_URL` through the existing secret-setting pattern,
   with the new endpoint's appropriate Function key. Do not log it or copy it to git.
   Existing `MEMEX_STATE_URL` must reach the richer task-state version.
4. Set `MINDME_BRIEFING_MODEL` to the **existing** model deployment that supports
   structured Responses output. `AZURE_AI_MODEL_DEPLOYMENT` is an alternate existing
   setting. No new model is provisioned; a missing deployment fails explicitly.
   The Bicep `actionBriefing` parameter retains these settings across infrastructure
   deployments: set `enabled` and `modelDeployment` there. Its defaults are disabled
   and blank. The enabled action endpoint resolves the `memex-action-url` Key Vault
   secret; no endpoint key belongs in the parameter file.
5. Deploy mindMe with `MINDME_ACTION_BRIEFING_ENABLED=false` first. Check old commands,
   note-review callbacks, and tool authentication. Then enable the flag only for the
   existing owner chat. Keep the current morning/weekly schedule.
6. Use `/briefing` to inspect section controls. `knowledge` covers new notes/research;
   existing saved section selections are not expanded automatically. Run
   `/briefing now`, inspect its source revisions, and confirm pending local goals
   are not falsely described as already in the canonical GitHub source.
7. In the owner channel, run one consented full cycle: synthetic source -> proposal ->
   text or voice decision -> persisted receipt -> approved result -> subsequent briefing.
   Test one decline and one dated snooze too. Verify `/memory` inspection/deletion.
   Repeated approvals must not start repeated work.
8. Verify source-change invalidation, a failed send/persistence outcome, and result
   reconciliation. A queued job or opened PR is not a completed outcome. Record
   actual deployment SHA, configuration and test evidence below only after success.

Rollback: set `MINDME_ACTION_BRIEFING_ENABLED=false`. Ordinary briefing/capture remain
on their original paths. Do not delete decision receipts during rollback: they guard
against duplicate execution if the feature is enabled again.

## Verified release: 2026-09-06

- Runtime: `f1cf61b` (`4cbdf14` plus the concurrent-sync freshness regression fix).
- Foundry companion: `companion:5`, using the `mindme-tools` project connection.
- Receiver dependency: memex `b63f68e`, deployed first through
  [CI/CD run 34021238753](https://github.com/samoletovs/memex/actions/runs/34021238753).
- mindMe [Tests run 34021243722](https://github.com/samoletovs/mindMe/actions/runs/34021243722)
  passed. Local Python 3.11 validation: **217 mindMe tests, 229 memex tests**.
- All four tools rejected missing and incorrect keys with HTTP 401. A valid key
  reached invalid-path validation (HTTP 400), without reading a file.
- A temporary weather-only agent used the real project connection and returned
  actual weather fields through the secured tool. The temporary agent was deleted.
- The deployed companion returned `pong` with tools disabled. An authenticated
  synthetic `/ping` also exercised the real Telegram delivery path successfully.
- A synthetic no-op update at memex returned `200 ok`, then `200 duplicate` on
  replay. It invoked no capture, LLM, queue, GitHub write, or Telegram send.
- Bicep compiled and both leak audits passed. The existing infrastructure was
  reused, not redeployed; telemetry safety settings and the tool connection were
  configured separately. No new paid service or model deployment was introduced.

No personal content was inspected or refreshed. The sync manifest's blob
metadata was last modified on 2026-07-30; personal capture, a real briefing,
vault retrieval, and a research job were deliberately not used as smoke tests.
Those user workflows still need a consented acceptance trial with fresh inputs.
Freshly created temporary Foundry agents briefly returned 404 during propagation;
the verification retried that specific condition with a bounded delay.

## Production confirmation: 2026-09-07

The first scheduled run after the release executed end to end, which is the
evidence the 2026-09-06 entry above could not yet provide:

- `morning_briefing_timer` fired at 07:30:00 UTC with no failures.
- The agent called `tool_briefing_context` (07:30:07) and `tool_weather`
  (07:30:18) — the authenticated tools working through the real project
  connection in production, not only in the synthetic smoke test.
- `briefing sent ... out_len=735 duration=23.58s` at 07:30:23 UTC.

Two defects surfaced in that run:

1. **`fetch_open_loops failed error=HTTPStatusError`.** `memex-state-url` had no
   `code=` parameter, so `/state` returned 401 and open ideas/tasks had never
   reached a briefing. Fixed by seeding the key and pointing the app setting at
   the Key Vault reference the Bicep already declares; the reference reports
   `Resolved`. A `/status` afterwards logged a clean `round-trip ... out_len=218`
   with no `fetch_open_loops` error, and `/state` returns 13 open tasks.
   The old code reported this as *zero* open loops; only the "unavailable is not
   zero" change made it visible.
2. **`capture_drain` fails to register its `queueTrigger` binding.** Pre-existing
   and not on the active capture path (captures go to memex over HTTP), but the
   host logs it as an error on every start. Left alone at the time; removed in the
   2026-11-15 reliability pass below, because it kept raising scale-controller errors
   all day against a queue that does not exist on the host storage.

**Querying telemetry.** Telemetry is present and complete; the CLI hid it. Unless
`--offset` is given, `az monitor app-insights query` searches only the last **hour**,
and `-o table` renders these results as blank — always pass `--offset 30d -o json`.
On Windows, `az.cmd` re-parses its arguments (the same problem as the `&` note above) and
breaks KQL, so call the CLI's Python directly. Keep the KQL on one line, and avoid `first`,
`last` and `kind` as column aliases (they fail to parse; `latest` works). Log lines appear
twice in `traces`, so count distinct `timestamp` values rather than rows.

```powershell
$q = "traces | where timestamp > ago(2d) | where message has 'daily review model call' or message has 'daily knowledge review' | project timestamp, message | order by timestamp asc"
& "C:\Program Files\Microsoft SDKs\Azure\CLI2\python.exe" -IBm azure.cli monitor app-insights query `
  --app appi-mindme -g foundrylab-rg --analytics-query $q --offset 30d -o json --query "tables[0].rows"
```

Model calls are not recorded as dependencies; only the custom `fetch_open_loops` and
`telegram.send` spans are. The log lines are therefore the only record of a model call.

## Reliability pass: 2026-11-15

A 30-day review of `appi-mindme` found four defects in how failures are handled and
reported. They are fixed together:

1. **The morning knowledge review failed without saying why.** After the briefing
   moved to `gpt-6-luna` on 2026-11-10 the review ended in `invalid_model_review` on
   11-11, 11-13 and 11-14, and with an unconfirmed result on 11-12. A 200 response was
   either accepted or called "invalid" with no record of its status or stop reason, so a
   truncated, filtered or refused answer looked exactly like bad JSON. The review now
   inspects the response (`harness/model_response.py`) and logs one
   `daily review model call attempt=N ...` line per call with the status, stop reason and
   token counts, never any text. A cut-off or unusable answer is retried up to three times
   with a progressively shorter brief and a larger output cap (2400, then 4000, then 6000
   tokens); a connection error is retried unchanged; a refusal or
   content filter is not retried. The failure notice names the failed check, for example
   `(review_output_truncated)`.
2. **One transient model error cancelled the whole briefing.** 10-22 (`APITimeoutError`)
   and 11-03 (`ConnectError`) lost the morning plan. The plan call now repeats once after a
   connection error, timeout or 5xx while at least 25 seconds of the run's budget remain.
3. **`fetch_open_loops` timed out.** memex `/state` takes 12-15 s every day against the
   shared 15 s client timeout, so any slow GitHub day failed it (10-26, 10-30, 11-13). The
   call now waits up to 25 s, still clamped by the run's execution budget.
4. **`capture_drain` raised scale-controller errors all day.** Its queue trigger listened
   to `capture-events`, which does not exist on the host storage, and nothing enqueued to
   it, so the scale controller logged about 100 `RequestFailedException`s a day. The function
   is removed; the app now registers 12 functions. The queue definition in Bicep is untouched.

Also fixed: an anonymous request to `/api/tasks/auth/callback` with a non-ASCII `state`
(or an owner request with a non-ASCII `X-MindMe-CSRF` header) made `secrets.compare_digest`
raise and returned HTTP 500. Both now fail closed as `auth_state_invalid` / `csrf_rejected`.

**Deployed** 2026-11-15 12:51 UTC from `cfb397b` with
`func azure functionapp publish func-mindme-ymcptc --python` (12 functions). Afterwards
`/api/health` returned 200 on both the `azurewebsites.net` and `mindme.naurolabs.com` hosts,
anonymous probes of the health, tool and webhook endpoints answered 200 / 401 / 403 as
before, the 50 app settings and the `MINDME_*` flags were unchanged, and every
`reaper_poll_timer` tick through 13:00 UTC succeeded. The only error at the host swap was
the old host's `capture_drain ... queueTrigger ... not registered` line (12:50:43 UTC); the
scale controller's `QueueRestClient.GetPropertiesAsync` `RequestFailedException`s (16 in
the four hours before) had not recurred when checked 25 minutes later.

**Confirming the review fix.** Whether `gpt-6-luna` truncates the review on real data
cannot be tested without reading the private vault, which the repo rules forbid for smoke
tests, so the scheduled run is the test. After the 07:30 UTC run, query
`daily review model call` and `daily knowledge review` (see *Querying telemetry* above):

- `status=incomplete reason=max_output_tokens` on all three attempts, each with
  `output_tokens` equal to its cap, means the model does not stop writing even with 6000
  tokens. The prompt asks for statements under 700 characters but the schema does not
  enforce a length, so look at the model's behaviour, not the cap.
- `reason=content_filter` or `refused=yes` points at the packet content, not the code.
- `status=completed` followed by `invalid_model_review` means the service called the
  answer complete but it was not a JSON object.

Follow-ups that are deliberately not part of this change:

- **memex `build_open_loops`** (`memex/functions/state.py`) reads up to 100 items from
  GitHub one after another, which is why `/state` takes 12-15 s. Reading them concurrently,
  or caching by source revision, removes the delay at its source. memex deploys separately.
  *Resolved by memex#42, see [Follow-up pass](#follow-up-pass-2026-11-15-chat-budget-weather-request-guards-browser-ci).*
- **No alert rules exist on `appi-mindme`.** A failing timer is visible only as a Telegram
  notice (or its absence).
  *Resolved by `infrastructure/alerts.bicep`, see [Alerts](#alerts-2026-11-15).*
- **`mindme-task-web-client-secret`** in `kv-mindme-ymcpt` expires **2027-01-07**. Task web
  sign-in stops when it lapses, so rotate it before then.

### Rotating the host storage key without downtime

`AzureWebJobsStorage` and `DEPLOYMENT_STORAGE_CONNECTION_STRING` hold a key of
`stmindmedepymcpt` (the shared-key host storage; the data storage stays MI-only). To rotate:
point both settings at the *other* key, confirm `/api/health` returns 200 and the host
starts cleanly, and only then renew the old key. Build the connection string in a script
variable and set it from there. `az functionapp config appsettings list` prints secret
values in full, so never run it unfiltered; select the names you need explicitly.

## Hardening pass: 2026-11-15 (assist, voice, `/dig`, briefing timeout)

A second review of the same period covered the paths production telemetry rarely
exercises: task assist, voice notes and `/dig`. It found five more defects, each fixed with
regression tests. No flag, setting or timer changes.

1. **A failed assist request kept its money and its slot.** A request that failed *before*
   the model call (stale task revision, unreadable source, context limit) stayed
   `uncertain` and kept its reservation (the worst case: 100,000 input tokens plus the
   output cap at the model's price), so repeated failures could exhaust the monthly assist
   budget, and the 160-request ledger, without a single model call. Such a request now
   returns both. A failure after a provider call that may have been billed still stays
   `uncertain`, so a paid call is never repeated.
2. **A settled voice request was never reclaimed.** The transcript is not stored, so the
   marker that refuses a replay of the same audio can only say no. It was left `uncertain`,
   which retention never removes. It is now `recorded` with no stored response, so the
   14-day retention reclaims it and a replay is still refused.
3. **A transcript that could not be delivered was lost.** When a voice note was transcribed
   but could not be forwarded to memex as a capture, the webhook answers 503 so Telegram
   retries, but the marker made the retry refuse the same audio. The webhook now releases
   that exact marker (same audio, no stored response, no reservation), so the retry
   transcribes again. Release is best effort and logs only the error class. A failure in an
   earlier handler (assist, task, review, proposal or knowledge reply) keeps the marker on
   purpose: that handler may already hold the update's claim, so a second transcription
   would be paid for and then dropped as a duplicate, refused as a conflicting request, or
   run again, depending on how that handler keys its claim. That retry is answered with the
   "unconfirmed outcome" message, as before.
4. **An edited `/dig` message opened a second research issue**, and an undeliverable
   confirmation became a 5xx that made Telegram resend the update and open another. Edits
   are now ignored for `/dig` and the confirmation is sent best effort.
5. **A timed-out action briefing was silent.** When the 75 s briefing budget ran out the
   timer logged `morning briefing incomplete ...`, still ran the independent knowledge
   review and then failed, but the owner was never told there was no morning plan. It now
   sends "The action briefing could not finish in time ... Try /briefing now." under a
   fresh 10 s budget, and the run is still reported as failed. The notice is sent only when
   action briefings are on, because it points at `/briefing now`. The legacy briefing falls
   back to a locally composed one when its model call is slow, and ends without a notice if
   its budget runs out later.

Caveats:

- Voice rows written before this change stay `uncertain`, and retention removes only
  `recorded` rows. They cannot be told apart from the guard rows that must stay, so they are
  not migrated. Each pins one of the ledger's **160** request slots; if they ever filled it,
  assist would answer `assist_request_capacity` until the stale rows were removed from
  `system/mindme/task-assist-state-v1.json`. Production assist use has been sparse, so this
  is not expected to happen. *Resolved by the 35-day guard retention in the
  [Follow-up pass](#follow-up-pass-2026-11-15-chat-budget-weather-request-guards-browser-ci).*
- Rollback is safe. A `recorded` voice row without a response is refused on replay exactly
  as the old `uncertain` row was.

**Deployed** 2026-11-15 14:49 UTC from `e66c79a` with
`func azure functionapp publish func-mindme-ymcptc --python` (12 functions;
`check-deploy-readiness.ps1` reported READY first). Afterwards `/api/health` returned 200 on
both the `azurewebsites.net` and `mindme.naurolabs.com` hosts, anonymous probes answered
200 / 401 / 403 as before, the 50 app settings and the `MINDME_*` flags were unchanged, and
the `reaper_poll_timer` tick at 15:00 UTC succeeded. The only exception and error trace
since the swap were the old worker's `ConnectionAbortedException` and
`Exception encountered while listening to EventStream` pair (14:49:18 UTC), which also
appeared once or twice a day on 2026-11-11 to 2026-11-14; there was no
`RequestFailedException`.

**Not yet confirmed by traffic.** Two paths are covered by tests only, and neither can be
provoked safely on demand:

- Releasing an assist voice marker needs a voice note whose forward to memex fails: memex
  unreachable or rejecting the capture, or `MEMEX_WEBHOOK_URL` unset. Look for
  `capture forward failed error=<class>`, `capture forward rejected status=<code>` or
  `capture forward skipped` followed by a 503 `telegram_webhook` request. Text captures fail
  the same way, so the 503 alone does not identify a voice note. A release that worked logs
  nothing: Telegram's retry of the note is transcribed again and echoed with 🎤. A release
  that failed logs `task assist voice release failed error=<class>`
  (`harness/task_assist.py`), and the retry is refused with the "unconfirmed outcome" reply.
- The owner notice for a briefing timeout needs the 07:30 UTC briefing to outrun its 75 s
  budget. That logs `morning briefing incomplete error=BudgetExceeded
  reason=execution_budget_exhausted`; `action briefing timeout notice unavailable` appears
  only if the notice itself could not be sent.

Neither had happened by 15:05 UTC on 2026-11-15. The only `telegram_webhook` request since
the swap was an unauthenticated probe that returned 403, so no voice note had arrived, and
the next 07:30 UTC briefing is on 2026-11-16.

## Follow-up pass: 2026-11-15 (chat budget, weather, request guards, browser CI)

This pass closes the follow-ups left open by the two passes above. No flag, setting or timer
changes.

1. **memex `/state` read open loops one at a time.** memex#42 reads the up to 100 GitHub
   items concurrently, so `fetch_open_loops` should drop from 12-15 s to a few seconds.
   memex is deployed separately. mindMe keeps its 25 s `fetch_open_loops` limit as
   headroom for a slow GitHub. Confirm after a 07:30 UTC run: the `fetch_open_loops`
   dependency duration in `appi-mindme`.
2. **A Telegram chat reply had no time limit.** Outside a budget, `_ask_companion` used
   the OpenAI SDK defaults (600 s, two retries), so a slow model outlived the HTTP front
   end and Telegram redelivered the message while the first answer was still pending. A chat
   reply now runs under a 60 s execution budget with one model attempt of at most 45 s.
   When it runs out the owner gets the usual fallback reply and the webhook answers 200.
3. **A weather outage cancelled the action briefing.** `_action_briefing_extras` let a
   wttr.in `ConnectError` or bad payload escape, which aborted the whole briefing context.
   The briefing now goes ahead without weather and carries the
   warning "Weather is unavailable right now." A malformed wttr.in payload (a list, a string,
   a missing index) used to raise `AttributeError` or `KeyError`. It is now a `ValueError`,
   so `/api/tools/weather` answers 503 instead of 500.
4. **`/api/tools/briefing_context` could still answer 500 for an unexpected source failure.**
   Known memex, weather and GitHub failures are already turned into an "unavailable" result
   or a `SourceError` before they reach the handler. As a safety net it now also answers 503
   instead of 500 for any other `httpx.HTTPError` and for `KeyError` (a source without an
   expected field).
5. **Unrecorded assist requests held a request slot for good.** Retention removed only
   `recorded` rows, so every `claimed` or `uncertain` row, including the pre-fix voice rows
   in the caveat above, kept one of the **160** request slots indefinitely. Those rows are
   replay guards, and a replay can only come from the original sender: a web session holds
   its request ID for at most an hour, and Telegram stops redelivering an update after a
   day. They are now removed after **35 days** (`GUARD_RETENTION_DAYS`); `recorded` rows
   still go after 14. A removed row's reservation stays in its ledger bucket, so monthly
   spend is never under-counted. Pruning runs when assist is next used, so the old voice
   rows are cleared lazily, with no migration.
6. **The 134 browser UI tests never ran in CI.** They skip without Playwright and Chromium,
   and the `pytest` (harness unit tests) job has neither. A new `browser UI tests` job installs
   `harness/requirements-ui.txt` and Chromium on `ubuntu-24.04` and fails if any test is
   skipped, so a broken browser setup cannot pass as green.
7. **The local venv drifted from the runtime pins** (for example `openai` 1.109.1 against
   the pinned 2.36.0). A newer interpreter could not be provisioned here because package
   downloads are blocked on this machine. Instead, pytest prints a `runtime pins:` header
   that lists every pin the running interpreter does not satisfy. CI installs the exact
   pins, so CI is the authority for SDK behavior.

Rollback is safe. Older code reads the same state file and only stops pruning unrecorded
rows; rows already pruned stay gone, and their reservations remain counted in the ledger.

**Deployed** 2026-11-15 20:06 UTC from `eb1dc48` with
`func azure functionapp publish func-mindme-ymcptc --python` (12 functions;
`check-deploy-readiness.ps1` reported READY first). Afterwards:

- `/api/health` returned 200 on both the `azurewebsites.net` and `mindme.naurolabs.com` hosts.
- Anonymous probes were refused as before: 403 from the webhook, 401 from
  `/api/tools/weather` and from a POST to `/api/tools/briefing_context`.
- The 50 app settings were unchanged.
- The `reaper_poll_timer` tick at 20:30 UTC, the first on the new build, succeeded.

The only exceptions were two `ConnectionAbortedException` /
`Exception encountered while listening to EventStream` pairs (20:10:30 and 20:10:39 UTC).
They came from two instances shutting down during scale-in. The same exception pair, from an
instance shutting down, also appeared after the previous deploy.

**memex#42 confirmed.** memex was deployed separately at 19:34 UTC. One authenticated call to
`/api/tools/briefing_context` at 20:13 UTC measured a **935 ms** `fetch_open_loops`
dependency, against 12-15 s before. The `/state` response was complete, with 17 open
tasks. On the memex side, before the deploy the median `/state` request took 9.2 s. After it,
four cold calls had a median of 4.5 s: the function itself ran for about 2.7 s, and the rest
was instance cold start. A warm call, mindMe's own at 20:13:58 UTC, took 0.86 s.

The whole briefing-context call still took 11.2 s:

- about 1.9 s was instance cold start;
- about 8.1 s went to `_load_briefing`'s source reads before `fetch_open_loops`. These are
  the sequential GitHub calls of `load_sources()` plus three small blob reads. Telemetry
  does not break them down: the only exported spans are `fetch_open_loops` and
  `telegram.send`.

The 07:30 UTC run on 2026-11-16 is the first warm measurement to check.

## Alerts: 2026-11-15

Until now a failure was visible only as a Telegram notice, so the worst failures were
silent: a briefing that never runs sends nothing. On 2026-11-13 and 11-14 the 07:30
`morning_briefing_timer` failed and nothing reported it.
[`infrastructure/alerts.bicep`](../infrastructure/alerts.bicep) adds three log search alert
rules on `appi-mindme`. They notify the existing, already verified action group
`prime-alerts`.

| Rule | Severity | Window | Fires when |
|---|---|---|---|
| `alert-mindme-scheduled-run-failed` | 2 | 30 min | a `*_timer` request has `success == false` (one alert per timer) |
| `alert-mindme-heartbeat-missing` | 1 | 2 h | no `reaper_poll_timer` request at all (it runs every 30 min) |
| `alert-mindme-http-server-errors` | 2 | 1 h | any 5xx other than 503, or 503 at least three times |

- **Why these three.** Every timer writes a `requests` row with a `success` flag, so the
  first rule covers the briefing, the weekly review and the reaper. The heartbeat rule
  catches what the first cannot: a host that is down writes no failed rows either. The HTTP
  rule tolerates an isolated 503, because 503 is the designed answer for a dependency that
  is briefly unreachable (memex, the model, the weather). Only a run of them is a problem.
- **The counts are exact.** `host.json` excludes `Request` from sampling.
- **No content in alerts.** The queries project only timestamps, function names and
  counts. A notification never carries message or task text.
- **Behaviour.** Each rule evaluates every 15 minutes and is stateful (`autoMitigate`). It
  notifies once when it fires, and once more when it resolves. An open alert does not
  notify again, so the scheduled-run rule is split by timer name. Otherwise a reaper that
  keeps failing (for example with an expired GitHub token) would hide a failed morning
  briefing. Its window is twice its frequency, so a run whose telemetry lands late is still
  counted.
- **Who is notified.** The rules use the existing action group `prime-alerts` in
  `prime-rg`. It already holds the owner's verified email receiver and an Azure mobile app
  push receiver. A new group would not work without the owner present:
  - a new email receiver needs a one-time code confirmed within 30 minutes;
  - the subscription Owner's Entra profile has no email address, so an Owner-role
    receiver would reach nobody.

  Reusing the verified group keeps addresses out of the repository and survives redeploys.
  If `prime-alerts` is ever removed, pass another verified group:
  `-p actionGroupName=<group> actionGroupResourceGroup=<rg>`.
- **Cost.** A log search alert at a 15-minute frequency is USD 0.50 a month per monitored
  time series. The heartbeat and HTTP rules are one series each. The scheduled-run rule is
  billed only for timers that actually fail, because its query returns only failing timers.
  That makes **USD 1.50 to 2.50 a month**.
- **Validated against real data.** Over the past 72 hours the scheduled-run query returns
  the two pre-fix `morning_briefing_timer` failures. The heartbeat query sees four reaper
  runs in any two hours. The HTTP query returns nothing; over 30 days the only 5xx were two
  503s on 2026-10-19.

The template is standalone on purpose. Do **not** redeploy `main.bicep` to add alerts: it
is the clean-rebuild recipe, and it would create a new plan and replace the live app
settings. `alerts.bicep` only creates the three rules and is idempotent:

```powershell
az deployment group what-if -g foundrylab-rg -f infrastructure/alerts.bicep
az deployment group create  -g foundrylab-rg -f infrastructure/alerts.bicep --name mindme-alerts
```

**Reading an alert.** The notification names the rule and, for a failed timer, which
timer. Its results link opens the matching rows in `appi-mindme`. For a failed timer, find
that run's traces with the
[Querying telemetry](#production-confirmation-2026-09-07) recipe and the table in
[ARCHITECTURE.md §8](../ARCHITECTURE.md#8-when-production-misbehaves). A missing heartbeat
means the host is down, timers stopped firing, or telemetry stopped arriving. Check the
health endpoint first, then the deploy-readiness script.

**Turning alerts off.** Disable a single rule with
`az monitor scheduled-query update -g foundrylab-rg -n <rule> --disabled true`. To remove
them all, delete the three rules; leave `prime-alerts` alone, because prime uses it too.
Nothing in the app depends on the rules.

**Deployed** 2026-11-15 20:37 UTC from `0347b99` with the `create` command above. The three
rules are enabled, scoped to `appi-mindme`, and each notifies `prime-alerts`. The
scheduled-run rule splits by `name`.

**Proved end to end.** A temporary copy of the scheduled-run rule
(`alert-mindme-test-verify`, severity 4, a two-day window) was deployed at 20:39 UTC so that
it would catch the real `morning_briefing_timer` failure of 2026-11-14 07:30 UTC. It fired at
20:45 UTC with the dimension `name=morning_briefing_timer` and a count of 1. The alert
history records "Action group prime-alerts executed" about a second later. The temporary rule
was then deleted and its alert closed. That one notification, to the owner, was the only
one sent.

## Incident: 2026-11-26 knowledge review lost to unparsed replies

`alert-mindme-scheduled-run-failed` fired at 07:38 UTC for `morning_briefing_timer`. The
briefing itself was delivered; the run failed because the knowledge review that follows
it ended in `daily knowledge review failed error=EvolveError reason=invalid_model_review`,
and the timer deliberately reports that as a failure.

All three review calls logged `status=completed reason=- refused=no` (467, 270 and 216
output tokens), so this was the case the 2026-11-15 pass left open: the service called the
answer complete but `json.loads` rejected it. It is not new. Attempt 1 on 11-20 failed the
same way and its retry succeeded; 11-25 and 11-28 had attempt 1 run to the 2400-token cap.
Synthetic packets of the same shape (27 calls, including tabs, newlines and markdown in
quotes) all returned valid JSON, so the trigger is in the real packet, which may not be
read or logged.

The fix (`parse_json_object` in `harness/model_response.py`) accepts a reply only when a
complete JSON object parses from it, and now tolerates the shapes that strict output can
still produce: a fenced block, raw control characters inside strings, and text after a
complete top-level object. A reply that does not start with a whole object is still
retried. The object is still validated by
`complete_review`. Each attempt that needs a tolerance, or still fails, now logs one
content-free line:

- `daily review answer recovered attempt=N via=<fenced|trailing_data> ...`
- `daily review answer unusable attempt=N via=... error=<decoder message> pos=P length=L parts=K`

`error` is the JSON decoder's fixed message in snake_case (for example `extra_data`,
`expecting_value`, `unterminated_string_starting_at`) and `pos` its character offset; no
reply text is logged. If the alert fires again, query `daily review answer` with the
*Querying telemetry* recipe: the error and position say what to fix next.

**Deployed** 2026-11-28 11:46 UTC from `8628942` with
`func azure functionapp publish func-mindme-ymcptc --python` (12 functions), after
`check-deploy-readiness.ps1` returned READY and the Key Vault checks passed. Afterwards
`/api/health` returned 200 on both hosts and the 12:00 UTC `reaper_poll_timer` tick
succeeded. The only error lines were the host's `Exception encountered while listening to
EventStream` / `The request stream was aborted.` at the instance swap (11:49:44 UTC). The
next 07:30 UTC run is the real test.

> **Status (2026-06-30): LIVE.** The bot runs on **`func-mindme-ymcptc`** in
> `foundrylab-rg` / `swedencentral`. Telegram webhook is connected and the
> Foundry `companion` agent calls back to this app. Do not infer the current
> version from this historical deployment note; query the project when rolling out.
> The sections below are the maintenance runbook + the hard-won deploy recipe.

## ⚠️ Root cause: the 503 SCM wedge (read before touching infra)

Getting the first deploy live took 4 days because of a Flex Consumption trap:

- **Symptom:** `func azure functionapp publish` fails with
  `Uploading archive... (ServiceUnavailable)` / HTTP 503, and
  `https://<app>.scm.azurewebsites.net` returns **503** permanently. It does
  **not** recover from restart, stop/start, deployment-storage swap, or even
  deleting and recreating the site/plan under the same name.
- **Cause:** the app's **host storage** (`AzureWebJobsStorage`) was configured
  with **managed-identity auth** (`AzureWebJobsStorage__accountName` +
  `__credential=managedidentity` + `__clientId`) against a storage account with
  **shared-key access DISABLED**. On Flex Consumption this wedges the SCM/deploy
  plane for good. A throwaway app created with shared-key storage got SCM **401**
  (healthy) and deployed first try — that's how it was isolated.
- **Fix (the working recipe):** host/deploy storage must use a **shared-key
  connection string**, on a storage account separate from the (MI-only,
  shared-key-disabled) **data** storage. `infrastructure/main.bicep` now encodes
  this: data storage `stmindmeymcpt` stays MI-only; a dedicated
  `stmindmedepymcpt` (shared-key enabled) holds the app package +
  `AzureWebJobsStorage`. Personal data is never on the shared-key account.

The live app was ultimately hand-created with `az functionapp create
--storage-account stmindmedepymcpt` (which wires connection-string storage by
default), then configured + published. The Bicep is the clean-rebuild recipe;
it will create a fresh `plan-mindme-ymcptc` rather than adopt the live
auto-created plan `ASP-foundrylabrg-c0d2`.

### Reading a deploy 503 — three cases, only one config-fixable

`Uploading archive... (ServiceUnavailable)` / SCM 503 has three very different
causes. The running app is unaffected in all of them (dig, captures, briefings
keep working) — the difference is in the *deploy* plane. Run the preflight first;
it classifies the case for you:

```powershell
pwsh scripts/dev/check-deploy-readiness.ps1
# exit 0 = ready · 1 = deploy-plane 503 (transient or app-specific) · 2 = config wedge
```

1. **Config wedge** (preflight exit 2) — host/deploy storage uses managed-identity
   auth on a shared-key-disabled account (the original saga). Fix the storage, then
   redeploy. Permanent until fixed.
2. **Transient / regional** (exit 1; a known-healthy peer app's SCM is *also* 503, or
   it clears within minutes) — an Azure-side blip. Just wait and retry the publish.
3. **App-specific platform wedge** (exit 1; config correct **and** a peer app's SCM is
   healthy **and** it persists for hours) — the Flex deploy plane for *this* app is
   stuck even though nothing is misconfigured. Restart / stop-start / storage-swap do
   **not** clear it. The documented remedy is to rebuild under a fresh `functionSuffix`
   (the Bicep param exists for exactly this) — a new SCM hostname while storage / Key
   Vault / identity stay stable — then **re-point the Telegram webhook and re-register
   the Foundry `companion` agent's tool URLs** to the new hostname. Disruptive; only do
   it when a deploy actually must land.

The regional-vs-app-specific probe the preflight uses, by hand:

```powershell
curl.exe -s -o NUL -w "mindMe %{http_code}`n" https://func-mindme-ymcptc.scm.azurewebsites.net
curl.exe -s -o NUL -w "peer   %{http_code}`n" https://func-memex-f5o6h2un2sqiu.scm.azurewebsites.net
# both 503 -> regional/transient (wait) · mindMe 503 + peer 401 -> app-specific (case 3 if it persists)
```

## Pre-deploy checklist

**Privacy-preserving verification:** do not run `test_briefing_snapshot.py` or
download private blobs as a deployment smoke test. Use the mocked test suite,
`/api/health`, anonymous/authenticated invalid-path probes, and synthetic Foundry
requests. Read only `_manifest.json` **blob properties** to check mirror freshness;
its contents and the briefing are personal data.

```powershell
# 1. Active subscription is the personal one
az account show --query name -o tsv
# Expect: Visual Studio Enterprise Subscription

# 2. Function App is the right one
az functionapp show -g foundrylab-rg -n func-mindme-ymcptc --query '{name:name, state:state, kind:kind}' -o jsonc
# Expect: kind=functionapp,linux (state may show null on Flex — use the health probe instead)

# 3. The personal-os container is populated
az storage blob list --account-name stmindmeymcpt --container-name personal-os --auth-mode login --query 'length([])'
# Expect: 68 (67 markdown files + _manifest.json) or more if you've re-synced

# 4. Run mocked tests using Python 3.11 (same as the deployed runtime)
python -m pytest
# Expect: all checked-in tests pass; no personal content or cloud calls

# 5. Ensure the dig PAT secret exists (used by `/dig` issue creation)
az keyvault secret show --vault-name kv-mindme-ymcpt --name dig-github-token --query id -o tsv
# Expect: a Key Vault secret resource ID (non-empty)

# 6. Ensure the memex webhook secret exists. MEMEX_WEBHOOK_URL is now a Key Vault
#    reference (note/URL/YouTube/voice captures forward here), so a redeploy resolves
#    it from this secret — a missing/empty value silently breaks the capture flows.
az keyvault secret show --vault-name kv-mindme-ymcpt --name memex-webhook-url --query id -o tsv
# Expect: a Key Vault secret resource ID (non-empty)

# 7. Verify memex-state-url actually CARRIES a Function key, not just that it exists.
#    Both URLs need `?...&code=<memex function key>`; without it memex answers 401 and
#    the briefing loses open ideas/tasks. Check the shape, never print the value:
az keyvault secret show --vault-name kv-mindme-ymcpt --name memex-state-url `
  --query "contains(value, 'code=')" -o tsv
# Expect: true. Bicep declares this as a Key Vault reference, so a redeploy takes
# whatever this secret holds.
```

> **Seed both memex URLs with a key.** On 2026-09-07 `memex-state-url` held
> `.../api/state?vault=mindMe` with **no `code=` parameter**, so every call returned
> 401 and open ideas/tasks never reached a briefing. It was invisible because the old
> code swallowed the error and reported zero open loops; the current code reports
> *unavailable* and logs `fetch_open_loops failed`, which is how it was found.
>
> Set it with the `code=` query parameter appended. On Windows, pass the value
> through the CLI's Python directly — `az.cmd` treats the `&` in the URL as a
> command separator and silently stores a truncated value:
>
> ```powershell
> & "C:\Program Files\Microsoft SDKs\Azure\CLI2\python.exe" -IBm azure.cli `
>   keyvault secret set --vault-name kv-mindme-ymcpt --name memex-state-url --value $full
> ```

## Deploy

The harness uses Azure Functions Core Tools (`func`). From the harness folder:

```powershell
cd c:\vsCode\.nauroLabs\mindMe\harness
func azure functionapp publish func-mindme-ymcptc --python
```

Expect ~2–4 minutes for a Python Flex Consumption publish. Watch for these
markers in the output:

- `The deployment was successful!`
- `Functions in func-mindme-ymcptc:` followed by the 12 functions in `harness/function_app.py`
  (order varies): `health`, `morning_briefing_timer`, `reaper_poll_timer`, `task_site_root`,
  `task_web_root`, `task_web_route`, `telegram_webhook`, `tool_briefing_context`,
  `tool_vault_read`, `tool_vault_recent`, `tool_weather`, `weekly_review_timer`

> The local Python is 3.14; the app targets 3.11. `func` prints a version-mismatch
> warning — it's harmless for this app (remote build installs against 3.11).

If publish fails with `Uploading archive... (ServiceUnavailable)` / 503, see the
**Root cause** section above — it's the host-storage-MI wedge, not a transient
outage. Do not bother retrying; fix the storage auth.

If publish fails with a build error about a missing package, double-check
`harness/requirements.txt` — the 2026-05-16 rev removed `cryptography` and
`azure-keyvault-secrets`. Both are confirmed unused by the new code.

## Re-register the Foundry agent (when tool URLs or hostname change)

### Tool authentication rollout (required)

All four `/api/tools/*` endpoints require Function auth. The agent registration
uses `MINDME_TOOLS_CONNECTION_NAME` (default `mindme-tools`) and refuses to create
a tool-enabled version if that connection cannot be resolved.

1. Create a **dedicated named host Function key**, not a master key:

   ```powershell
   az functionapp keys set -g foundrylab-rg -n func-mindme-ymcptc `
     --key-type functionKeys --key-name mindme-tools -o none
   ```

2. Create a **project-scoped Custom Keys connection** named `mindme-tools` in the
   Foundry `mindMe` project. Its target is the Function App's `/api` URL and its
   only credential entry is `x-functions-key`, containing the named Function key.
   Keep the key in the connection, not `.env`, prompts, source, or the OpenAPI spec.
   For scripted rotation, capture the key/API response in memory and suppress
   request/response logging. Update both ends together.
3. Register the authenticated companion version **before** publishing the
   Function-auth routes. The header is accepted by both the old and new app,
   avoiding a coordination outage.
4. Publish the harness, then verify all four routes reject a missing/wrong key.
   Verify a valid key reaches validation using
   `/api/tools/vault_read?path=__invalid_review_probe__` (HTTP 400, no file read).
   Never use real personal paths to smoke-test authentication.
5. Verify Foundry tool authentication using a synthetic, weather-only test agent
   with the same connection. Delete that temporary agent after testing.

If a test fails, repair the connection or key; do not roll back to anonymous
private-data tools. `/api/health` remains anonymous; the Telegram webhook uses its
own secret header and single-chat allowlist.

The `companion` agent calls back to this app's `/api/tools/*` endpoints, so its
tool URLs are pinned to the function app hostname. If you rebuild the app under a
new name (as happened here), re-point the agent:

```powershell
# create_agent.py uses DefaultAzureCredential, which on Python 3.14 CANNOT spawn
# the az/PowerShell CLI subprocess (azure-identity bug). Use Python <= 3.13.
$py311 = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
& $py311 -m venv "$env:TEMP\mmagentvenv"
& "$env:TEMP\mmagentvenv\Scripts\python.exe" -m pip install "azure-ai-projects==2.1.0" azure-identity python-dotenv
$env:MINDME_FUNCTION_APP_HOSTNAME = "func-mindme-ymcptc.azurewebsites.net"
cd c:\vsCode\.nauroLabs\mindMe
& "$env:TEMP\mmagentvenv\Scripts\python.exe" scripts\dev\create_agent.py
# Writes AZURE_AI_AGENT_NAME + AZURE_AI_AGENT_VERSION to .env. The Function App
# resolves the agent by NAME (latest version), so no app-setting change needed.
```

Then re-point the Telegram webhook at the new hostname:

```powershell
$bot = az keyvault secret show --vault-name kv-mindme-ymcpt --name telegram-bot-token --query value -o tsv
$sec = az keyvault secret show --vault-name kv-mindme-ymcpt --name telegram-webhook-secret --query value -o tsv
curl.exe -sS "https://api.telegram.org/bot$bot/setWebhook" `
  -d "url=https://func-mindme-ymcptc.azurewebsites.net/api/telegram_webhook" `
  -d "secret_token=$sec" -d "drop_pending_updates=true"
```

## Post-deploy verification

### 1. Webhook still alive

```powershell
# Edit the value for your bot if it's different.
$bot = az keyvault secret show --vault-name kv-mindme-ymcpt --name telegram-bot-token --query value -o tsv
# (Or just DM /ping to @mindMeTo_bot from Telegram.)
```

DM `/ping` to `@mindMeTo_bot`. Expect `pong` back within a few seconds.

### 2. Briefing-context tool

```powershell
# Hit the Foundry-agent-facing tool endpoint directly.
$fn = az functionapp show -g foundrylab-rg -n func-mindme-ymcptc --query defaultHostName -o tsv
curl.exe -sS -X POST "https://$fn/api/tools/briefing_context" -H "Content-Type: application/json" -d '{}' | jq
```

Expect a JSON snapshot with `date`, `top_goals`, `this_week`, `today_focus`,
`yesterday`, `areas`, and `vault_state` (inbox / projects / reviews /
stale_areas). Same shape `scripts/local/test_briefing_snapshot.py` produces.

### 3. The 07:30 timer (the moment of truth)

The morning briefing timer fires at `0 30 7 * * *`, which is **07:30 UTC** (Flex
Consumption has no `WEBSITE_TIME_ZONE`; the 2026-09-07 run above fired at 07:30:00 UTC).
Watch in two places:

- Telegram: a message from `@mindMeTo_bot` ~07:30.
- App Insights: filter on `mindMe.harness` source and `briefing sent` /
  `briefing failed` log lines.

If you want to verify the wire-up without waiting until morning, you can
manually invoke the timer from the Azure Portal under the Function App's
**Functions → morning_briefing_timer → Code + Test → Run**, or programmatically:

```powershell
$resp = az rest --method post `
  --uri "https://management.azure.com/subscriptions/$($env:AZURE_SUBSCRIPTION_ID)/resourceGroups/foundrylab-rg/providers/Microsoft.Web/sites/func-mindme-ymcptc/host/default/triggers/morning_briefing_timer?api-version=2022-03-01" `
  --body '{}'
```

(The manual invoke sends a real Telegram message to the allowlisted chat, but only
within 60 minutes after the configured briefing time and only if that day has not run.
At any other time it does nothing; send `/briefing now` instead.)

The first deploy that includes `system/mindme/morning-run.txt` has no record of an
earlier run. Do not publish it within 60 minutes after the briefing time, or that day's
briefing is sent twice.

## Rolling back if something goes wrong

The previous implementation read `briefing-context/today.bin` decrypted from
the KV-stored key. To roll back:

1. `git revert <this commit>` in the mindMe repo, OR check out the previous
   `harness/function_app.py` from git.
2. `func azure functionapp publish func-mindme-ymcptc --python` again.
3. From the laptop:
   `.\.venv\Scripts\python.exe scripts\local\briefing_builder.py` to refresh
   `briefing-context/today.bin` (the script is still there, marked DEPRECATED,
   but functional).
4. Register the laptop scheduled task per the legacy block in git history.

You can verify the old blob is still present:

```powershell
az storage blob show --account-name stmindmeymcpt --container-name briefing-context --name today.bin --auth-mode login --query '{lastModified:properties.lastModified, size:properties.contentLength}' -o jsonc
```

Nothing in the new flow touches the legacy container or KV key, so rollback is
a config flip + a re-publish.

## Cleanup (when you trust the new flow)

After a week or so of successful 07:30 briefings:

```powershell
# Drop the legacy encrypted blob
az storage blob delete --account-name stmindmeymcpt --container-name briefing-context --name today.bin --auth-mode login

# Drop the legacy KV secret
az keyvault secret delete --vault-name kv-mindme-ymcpt --name briefing-encryption-key

# Drop the legacy container itself (purges any residual blobs)
az storage container delete --account-name stmindmeymcpt --name briefing-context --auth-mode login

# Delete the local briefing_builder.py file
Remove-Item c:\vsCode\.nauroLabs\mindMe\scripts\local\briefing_builder.py
```

The Bicep template still provisions some of these (KV secret, briefing-context
container, AES-GCM-related app settings on the Function App). Whether to clean
those up depends on how often the Bicep is re-applied. Easiest path is a
separate small commit to `infrastructure/main.bicep` removing them once the
new flow is confirmed good.
