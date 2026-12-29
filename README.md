# mindMe

> *Mind me, so I can mind what matters.*

A single-user Telegram companion for a [Personal OS (mindVault)](https://github.com/samoletovs/mindVault). It sends briefings, hands captures to memex, reads selected vault material, and starts research requests. Its success criterion is calmer mornings, not more messages.

**Name:** *mindMe* — imperative "mind me" (attend to me, look after me) layered with the camelCase compound "my mind, externalized". A second mind, attentive to one. Renamed from `comes` on 2026-05-11.

---

## Solution flow

In the standard morning briefing, mindMe uses the enabled sections. It checks
mirror freshness when a non-weather section needs it. The timer runs without the laptop.

```mermaid
flowchart TD
    Timer["Morning timer"] --> Sections["Read preferences; check freshness if needed"]
    Sections --> Agent["Ask the companion for the selected sections"]
    Agent -->|Ready| Send["Send the briefing to the authorized Telegram chat"]
    Agent -->|Generation unavailable| Fallback["Compose without the model"]
    Fallback -->|Composed, even if no updates| Send
    Fallback -->|Context or preferences could not be loaded| Notice["Send an explicit unavailable notice"]
```

Follow the [timer and delivery branches](harness/function_app.py) and the
[private context data flow](docs/architecture.md#2-data-flow). No personal
records are needed to explain the flow.

## What it does now

| Capability | Trigger | Channel |
|---|---|---|
| **Morning briefing** | Daily at the configured UTC time (**07:30 UTC** by default) | Selected dashboard text, previous day's journal summary, vault counts, open ideas/tasks, optional weather |
| **Daily idea** | After the morning briefing (`knowledge` section) | At most one idea that helps an open task or project, or nothing. **Tell me more** researches it; the details can become a GitHub issue. See [Daily idea](#daily-idea) |
| **Quick capture** | `/note`, `/idea`, `/task`, `/diary`, capture prefixes, or a URL | Forwarded to **memex**, which owns storage and review; ordinary text is conversation, not capture |
| **Voice capture** | Voice/audio message | Forwarded to memex; local transcription requires `AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT` (legacy name: `AZURE_OPENAI_WHISPER_DEPLOYMENT`) |
| **Vault status / daily summary** | `/status`, `/summary` | Counts, focus, journal summary, and mirror-freshness warnings |
| **Weekly review** | `/review`; Sunday **18:00 UTC** | With action briefing enabled: one decision brief, dated follow-through and up to three individually approved actions. Otherwise the original checklist/nudge |
| **Briefing customization** | `/briefing [sections]`; `/briefing time HH:MM` | Telegram slash command → `system/mindme/briefing-prefs.json` in `personal-os/` |
| **Vault questions** | Ordinary conversation | Foundry can list recent research/notes/ideas/wiki files and read one allowed markdown file |
| **Deep research** | `/dig <question>` | Creates a research issue in mindVault; downstream Copilot workflows produce the report |
| **Markets brief and price alerts** (opt-in, `MINDME_MARKETS_ENABLED`) | Sunday 18:00 UTC after the weekly review; one morning note only when a rule fires; `/markets`, `/alerts`, `/watch`, `/unwatch`, `/alert` | ECB deposit rate and next decision, EUR/USD, Latvian savings bond offers, the S&P 500, a global UCITS ETF and your watchlist. Dip-rule, bond-rate and price-alert notes. Information only, never orders. See [docs/markets.md](docs/markets.md) |
| **Workflow housekeeping** | Every 30 minutes | Dispatches vault reaper workflows when candidate work exists |

Ordinary companion conversation remains **single-turn**: it does not remember the
previous chat message. The action-briefing workflow below has scoped durable
decisions and approval-gated task updates. There is no semantic search, calendar
integration or autonomous task scheduling. `/task` captures an action; it does not schedule it.
Onboarding, `/start`, `/ping`, and `/help` are also available.

### Personal task workspace

The default-off [single-owner task workspace](docs/task-workspace.md) adds a
responsive phone/laptop surface on the same Functions host and owner/message-bound
Telegram clarification. It reads the same canonical task Markdown and reuses the
existing proposal ledger, approval engine and memex writer. Exact owner approval
precedes task edits, bounded preparation or public research; submitted writes are
not described as saved until canonical readback succeeds. Closing a task requires
the owner to verify its done condition and retain the result/evidence/learning.

The ordinary **Add task** form saves one rough request in Clarify without a
separate JSON approval step or model call. That click authorizes only the new
record, not purchases or other work. Unconfirmed saves retain the same request;
the UI says saved only after merged/current canonical proof.

Microsoft sign-in is a server-side code+PKCE flow with an exact personal-directory
owner allowlist. It is not enabled merely by checking out or merging this code.
App registration, secrets, HTTPS-only host configuration and deployment require
the separate release gate; there is no production demo-account fallback.

The [hosted vault dashboard first release](docs/vault-dashboard.md) extends this
same surface with Today and a Knowledge inbox. It displays eligible approved
focus, existing task attention, changed captures/research, daily review findings
and weekly digests with an authenticated evidence reader. Review feedback reuses
Telegram's private state; making a task from a source still needs an exact preview
and explicit approval. This is application behavior, not evidence that the planned
`vault.naurolabs.com` origin or domain cutover is deployed.

Use `/briefing time 08:15` to set the morning delivery time in 24-hour UTC time.
The briefing runs once per UTC day. If the timer is late, it still runs up to 60 minutes after that time.
The default remains `07:30` UTC. Invalid times do not change the saved preference.

### Telegram voice

The reader is busy, technically capable and reading on a phone. English is not
their first language. English replies follow
[ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (Issue 9):
simple words with one meaning, active voice, simple tenses, no -ing verb forms,
one topic per sentence (20 words for an instruction, 25 for a description),
instructions as commands, conditions first, lists for steps and no semicolons.
Use a calm, direct voice with no corporate language, AI preamble or empty sections.
Explain necessary terms. Say “saved note”, “file version” and “I could not
confirm delivery”, not internal workflow terms. Keep uncertainty and approval
limits; “submitted for review” never means “done”. Russian task-assist replies
keep the same short, plain style; the STE rules apply to English only.

`harness/telegram_voice.py` is the shared generation guidance for companion
registration, daily/weekly plans, knowledge answers and vault-evolve reviews.
`STE_RULES` holds the paraphrased STE rules. The standard and its dictionary
are ASD copyright, so do not copy dictionary entries into this repository.
Fixed Telegram copy is checked in `harness/tests/test_telegram_voice.py` for the
rules a test can measure: no semicolons, no contractions and at most 25 words in
a sentence.
It is not a send-time text rewriter. Quotes, commands and inspection IDs stay exact.
Ordinary replies are short by default. **More details** uses the unchanged
`cap1|explain|<key>` callback and asks for reasoning, a useful example where
supported, and important limits—not another recap. Explicit detail requests,
topic comparisons and inspection commands can span messages without losing text.
Dig, Apply, familiarity/usefulness feedback and all topic/memory commands remain.
The fuller answer lists the optional replies: “research this” prepares research,
“help me use this” prepares a task, and “connect ideas” compares saved sources.
“Useful”, “already know” and “correction: ...” save feedback about those sources.
Reply to that answer, not a new unconnected chat message. Research and tasks still
need approval on their own proposal card; feedback never approves work.

Runtime prompt/copy changes need a Function App deployment. Companion voice also
needs a new hosted agent version from `scripts/dev/create_agent.py`; deploying
Functions alone does not update its instructions. The menu descriptions need
`scripts/dev/set_bot_commands.py`. See [deployment checks](docs/deploy.md#telegram-copy-rollout).

### Article and TikTok links

Send an article URL or a public TikTok video/share link directly, with commentary,
as a named Telegram hyperlink, or in a media caption. mindMe forwards the link to
the same memex capture pipeline: retrieve source content, analyze it, connect it
to existing knowledge, and send a contextual Telegram briefing. Routine validated
captures merge automatically into mindVault after its checks pass; a queued
acknowledgment or pending PR is not proof that the note is saved.
Successful URL or `/recap` forwarding adds no mindMe success message or
capture-category tip, including links with commentary. Capture requests defer
the first-contact tutorial until the next non-capture interaction, so memex owns
the completed summary without extra mindMe messages. Forwarding failures still
return a retryable error, not a success response.

Articles use readable page text. TikTok uses available captions/transcription,
not visual analysis; a metadata-only result explicitly states that limitation.
For an already saved metadata-only TikTok, `/refresh <original URL>` requests a
guarded speech refresh without deleting the earlier note. Private/restricted or
unavailable content cannot be promised. `/dig <question>` remains explicit deep
research, even when its question contains a link; proposal-bound replies retain
their decision/feedback behavior. As before, one message captures its first URL.

### Markets brief and price alerts

The default-off [markets capability](docs/markets.md) (`MINDME_MARKETS_ENABLED`) adds a
weekly market block after the Sunday review and, on the rare morning when a rule fires,
one **Markets** note in the briefing: the dip rule level is reached (global stocks 15% or
more below their 52-week high), a Latvian savings bond rate changed, or a price alert was
reached. All maths is deterministic code on public end-of-day data; the model never sees
or phrases a market figure. `/watch`, `/unwatch`, `/alert`, `/alerts` and `/markets`
manage a private watchlist and alerts, which stay in the private container. Turn the
section on with `/briefing +markets`. It is information only: no trade advice, broker
connection or order execution. Prices need a free EODHD key in Key Vault; the ECB and
Treasury sources need none. No timer, model call or Azure resource is added.

## Opt-in action briefing

The [action-briefing implementation](docs/design-action-briefing.md) adds a separate,
feature-gated loop. It is **enabled in the existing deployment and live-verified
on 2026-09-13**; a fresh code checkout alone does not enable it:

- Canonical, revision-pinned goal/knowledge context and date-aware task state.
- Source-linked proposals; owner approval before research, task creation or edits.
- Proposal-specific text/voice replies, corrections, declines and dated snoozes.
- Private decision receipts, retry-safe task handoff and read-only research-result
  reconciliation; no claim that a submitted PR is already a completed task.
- `/briefing now`, `/briefing details`, `/proposals`, `/memory`, and `/memory forget <id>` when enabled.
  Reply directly to the proposal message. Bare unrelated conversation remains
  single-turn, and existing capture/review commands are unchanged.

Proposal cards and their "Why this?" explanations use calm Telegram formatting:
bold section headings, short paragraphs, and named source links without link
previews. Internal IDs stay out of the message body; a single suggestion has no
"1 of 1" counter. Text, voice, and button requests for an explanation share the
same formatting. Long explanations continue in complete sections rather than
dropping the action or rationale. Explanations are read-only: approval, edits,
corrections, and snoozes still target the original proposal message.

See [rollout and acceptance](docs/deploy.md#action-briefing-rollout) for configuration,
privacy controls and verified release evidence. No new schedule or service was added.

The model's 24-source packet reserves evidence for changes and goals before filling with
tasks. Omitted records are disclosed, and model-generated focus, changes, and proposals
must cite a source actually included in that packet. Due-task selection remains
deterministic and is not restricted to the model's source budget.

### A one-minute morning read

The action-enabled morning overview uses Telegram headings, named source links
and no link previews. It is capped at 190 visible words and 3,200 UTF-16 units
including HTML. Since 2026-12-13 it reads top to bottom like this:

```text
☀️ Sunday 13 December
Riga: Cloudy, −2 °C (feels like −5 °C)

🎯 Focus: Book the exam
Pick a date in January and book it.
Due Fri 18 Dec, in 5 days · Open task

📅 Also due
• Send the papers — Review was due 1 day ago

📝 In your notes
• December AI platform trends: it lists new agent controls.

All tasks and notices: /briefing details
```

The focus is the most urgent task with a hard deadline within seven days, a task
chosen for today, or a due review. A task that only waits for someone else is listed
under **Also due**, never chosen as the focus. Without such a task, the model suggests
one concrete action from an open task or confirmed goal, or the message says that
nothing is due from you. Timing uses plain words ("in 5 days", "was due 2 days ago"),
not abbreviations. Up to three other tasks with dates follow; the focus task is not
repeated. Useful note updates follow only when they fit.

Routine notices (an old personal snapshot, a partial source view) and approval
explanations are not repeated every morning: they are in `/briefing details` and on
the proposal card. Only a task list that could not load is named in the overview,
because a short message could otherwise look like a quiet day.

`/briefing details` reads the **current** source view without generating a plan,
changing preferences, advancing delivery state or executing work. It exposes the
full due-task inventory returned by the source, complete next-action wording,
source limitations and current personal-snapshot signals. Omitted task counts are
explicit in the overview; an abbreviated summary is not a claim that other work
does not exist. Changes not shown do not advance presented-source fingerprints.

Out-of-date or undated personal snapshots are labelled and excluded from both
recommendations and routine counts. This does not prevent recommendations based
on current connected notes. No private snapshot is refreshed automatically.

At most one separately bound action card follows, and only when the model expects
the owner to approve it today. **Start research**, **Draft task**
and **Select next step** say what approval does; selecting a step does not perform
or complete it. The exact proposed action, rationale and scope are on the card.
Research/task results remain submitted until verified. Nothing starts during
briefing generation, and repeated approvals cannot start duplicate work.

### Daily idea

After the morning briefing, the daily review looks for **one** idea that helps an open
task, a confirmed goal or an active project, using the owner's newest notes and notes
whose file names match open tasks. It sends nothing when no idea is useful enough.

```mermaid
flowchart TD
    Timer["Morning timer, after the briefing"] --> Read["Read new notes, notes that match open tasks, goals and open tasks"]
    Read --> Model["Model: up to three candidates with an honest value"]
    Model --> Gate{"Best new idea with value 4 of 5 or more, and about real work?"}
    Gate -->|No| Quiet["Send nothing today"]
    Gate -->|Yes| Card["Idea card: headline, why it helps you, first step, note links, the web question"]
    Card -->|Tell me more| Brief["Web search for that one public question, then a short brief"]
    Card -->|Already know / Not useful| Learn["Save feedback for the next ideas"]
    Brief -->|Create GitHub issue| Issue["mindVault issue with label idea, for laptop work"]
```

The [runtime contract](docs/vault-evolve.md) explains the quality gates, the privacy
boundary of the web search, the daily limits and how a repeated tap stays safe. Edit
this diagram when a depicted step, choice or output changes.

### Weekly decisions, not a second status report

With the action briefing enabled, `/review` and the existing Sunday timer use the
same review flow. One formatted message explains the evidence limitations, observed
changes and recommended priority, followed by **at most three** separate action
cards. A card names its exact scope and links its source; selecting a next step
does not complete a task, and opening a research issue or task PR is not a verified
result. Reply to that card to approve, dismiss, revise (`change: ...`) or defer
(`snooze YYYY-MM-DD`). There is no blanket approval.

Use `/review sources` for a read-only source check: candidate/read/selected counts,
all evidence limits, task availability, last delivered weekly baseline, and private
GitHub link help. This check uses no model and does not advance the comparison,
reconcile actions, change decisions, or sync the private snapshot. A bounded read
is reported as incomplete coverage, not missing notes. The private snapshot is
synced manually from the verified laptop folder; see [the sync guide](scripts/local/README.md).
Source links require the GitHub account with access to the private vault, including
inside Telegram's browser; a signed-out browser can return 404 for a valid link.
The source check uses bold section headings, status icons, highlighted counts and
short bullets. Longer reports continue in complete HTML messages; no warning is
cut off, and source-provided text is escaped rather than interpreted as markup.

The weekly comparison has its own baseline, independent of morning briefings.
Follow-through reports dated observations in a maximum seven-day window, never
lifetime status counts presented as this week's accomplishments. Old receipts
without dates are not backfilled. A result first reconciled today is described as
**verified today**, not necessarily completed today. `/proposals all` includes
the recorded transition dates and result links.

Private-mirror freshness is checked separately from current connected sources.
The weekly model never receives private-mirror counts or journal facts; stale
mirror data cannot manufacture urgency or claims of inactivity. No private sync
or additional source upload is performed by the review.

Repeated requests for an unchanged snapshot do not regenerate or resend it.
Confirmed messages are checkpointed individually. If a send's outcome is
uncertain, `/review retry` explicitly permits repeating that message; it does not
repeat approved work. Source versions and owner-only approval bindings still
apply. This release adds no service, schedule or model deployment.

### Connected knowledge: explain, investigate, apply

With `MINDME_ACTION_BRIEFING_ENABLED=true`, new memex capture summaries offer
source-bound controls. `/recap URL` asks memex for a fresh summary and controls for
an older capture without treating it as another new capture. Reply to any confirmed
summary part or mindMe follow-up: “explain the second idea”, “dig into evidence
against it”, “apply this”, or “compare this topic”. A reply containing a URL stays
in the bound conversation; an unrelated URL keeps its existing capture behavior.
Unthreaded conversation remains stateless, not implicitly attached to the last link.
After verifying the replied-to/callback message binding, mindMe may pass that
message's displayed text/caption (at most 4,096 characters) as transient, untrusted
reference context. This identifies the *displayed* second idea even when the
canonical note orders its ideas differently. It is never citation evidence,
corroboration, approval or a stored transcript. If a numbered/pronominal reference
lacks adequate displayed context, mindMe asks for a short quote instead of guessing.
Bullet-shaped memex recaps are supported when the replied-to part includes the
“What it says — key ideas” heading and the requested item in that section.
An unlabelled continuation or bullets from caveats cannot establish the original
ordinal; those requests get a quote clarification. Explicit visible numbering
works without reconstructing the order from the canonical note.

- **Explain** answers from current canonical evidence and cites exact source
  quotations. It does not browse. Read failures are unavailable evidence, never
  permission to answer from a different note.
  The host supplies bounded canonical snippets with source/quote IDs; the model
  selects enum-constrained IDs, and the host restores the original path and exact
  quote before validation. It never fuzzy-matches or trusts regenerated quotations.
  Snippets replace full source text in the model packet rather than duplicating it.
- **Dig** prepares one impersonal public research question; **Apply** prepares one
  modest task/experiment. Neither starts work. Approve the resulting specific card
  to use the existing action gateway. Changed, deleted or ineligible sources revoke
  old approval. Research remains at most five sources, one short report and no
  follow-on jobs; submitted work is not described as completed.
- **Topic** or `/topics <query>` compares up to five relevant permitted canonical
  sources after at most 16 candidate-file reads. The brief separates agreement,
  conflict, evidence gaps/open questions and changed understanding, with one optional
  experiment. It discloses selection/excerpt bounds. Generated recaps and review
  artifacts are excluded; two notes about one origin are not independent proof.
  An externally captured source about a report or code review is not itself a
  generated review. Knowledge reads distinguish these using the source folder,
  explicit source metadata, original URL and host source-ID footer; all privacy,
  ignore and actual generated/derived exclusions still apply. This knowledge-only
  exception does not change DailyEvolve's publication policy.
  The model schema permits at most eight findings total: two explanations, one
  agreement, one conflict, two gaps and two interpretations. Evidence is capped
  at 48 snippets per source and 16,000 quote characters across five sources,
  inside the existing 36,000-character request and 2,800-output-token ceilings.
- **Already familiar / Useful**, and a reply `correction: <one sentence>`, retain
  explicit scoped feedback. Merely capturing or explaining a source does not prove
  familiarity. Later responses use relevant feedback/corrections and record actual
  recall usage; the system does not infer permanent interests.

| Command | Result |
|---|---|
| `/knowledge [page or id]` | Inspect concise working context, explicit feedback and corrections, source revisions, expiry, supersession and use counts (three records/page) |
| `/knowledge forget <id>` | Idempotently delete a memory and topic briefs that used it; no source edit |
| `/knowledge receipts [page]` | Inspect request outcomes and follow-up message bindings (ten/page) |
| `/knowledge forget bindings` | Explicitly remove follow-up bindings, preserving action/request replay guards |
| `/knowledge proposal <id>` | Explicitly re-present a pending proposal card after uncertain delivery; never executes it |
| `/topics [page or id]` | Inspect retained complete briefs and their source/revision receipts (three records/page; at most 15 source checks) |
| `/topics <query>` | Request one bounded, evidence-linked topic brief |
| `/topics forget <id>` | Idempotently delete that private brief |
| `/proposals all` | Inspect accepted/declined/uncertain/submitted/verified outcomes in the existing approval ledger |

All runtime continuity stays in the existing private `personal-os` operational
state, not Git or a raw conversation archive. Working memory/bindings expire after
14 days, feedback after 90, topic briefs after 35; corrections last until deletion
or source invalidation. Superseded memories are removed after a 35-day grace.
Deleting/changing a source or making it private/ignored/derived invalidates its
operational derivatives. Expired or invalidated bindings retain source-less
tombstones so an old button cannot silently regain authority.

State caps fail closed: 100 memories, 200 bindings, 300 request guards and 30 topic
receipts, sharing the existing 1 MiB limit. Non-content unresolved replay guards and
unresolved action receipts are not silently removed. Duplicate callbacks/retries
never regenerate or resend an uncertain response automatically. Re-present a
pending card explicitly with `/knowledge proposal <id>` when necessary; a fresh
`/recap URL` supplies a new capture context. Memory cleanup and approved-action
follow-through attach to the existing morning/Sunday jobs, with no new schedule.
Each confirmed response part is privately bound before sending the next, so a
later send failure does not orphan already delivered parts. An expired,
never-executed proposal may be renewed by a fresh explicit request; old cards
remain expired, and submitted/uncertain/completed actions are never renewed.

The deployment must ship memex's `capture_context` contract first (see
[the approved design](docs/design-knowledge-loop.md)). mindMe sends the exact
owner chat and actual callback/replied-to message ID to the existing
`MEMEX_WEBHOOK_URL`; callbacks additionally send their 32-hex capture key. Unknown,
unpublished, deleted or ambiguous captures cannot establish authority.
memex may resolve a confirmed summary before its source PR is merged. In that
case mindMe reports the canonical source as pending/unavailable (503), creates no
memory/proposal, and never interprets it as missing personal knowledge. The same
control can resolve after publication; no failed request is treated as approval.
No new SDK, model deployment or infrastructure is required. The optional
`MINDME_KNOWLEDGE_MODEL` selects an existing deployment only for explicit knowledge
follow-ups, falling back to the briefing model when empty. The production recipe
originally selected `gpt-4.1` because the smaller briefing model invented a conflict
between complementary sources. Both retire 2027-04-14; the recipe now selects
`gpt-6-luna` for both after a synthetic complementary-sources check invented no
conflict. The template exposes this as `knowledgeModelDeployment`; do not
redeploy the infrastructure just to change this setting (see the rebuild caveat
in the parameter file). Model calls remain on demand and bounded.

Owner-only live acceptance after deployment (use a non-sensitive, already
published test source):

1. Send `/recap <public-source-url>`. Reply to an early summary part with
   `Explain the second idea`, then reply to mindMe's answer with
   `Dig into evidence against it`. Check source quotations and the proposed public
   question; no issue or task should exist until approving its individual card.
   Real Telegram replies carry the original shown text. A synthetic request must
   carry the actual returned bot text, not reconstructed text; otherwise ask an
   unambiguous question or expect a clarification.
2. Tap **Already familiar**, ask another explanation, inspect `/knowledge`, and
   `/knowledge forget <feedback-id>`. Check that it stops skipping basics based on
   the deleted feedback. A `correction: ...` should supersede the earlier scoped
   working assumption and be inspectable/deletable.
3. Send `/topics <source-topic>`, inspect `/topics <brief-id>`, verify every quote
   against the linked canonical revision, then `/topics forget <brief-id>`.
   Assess semantic usefulness as well as quote matching: the validator establishes
   citation provenance, not scientific truth or semantic entailment.
4. Change/delete or mark the synthetic canonical source ignored. Its old message
   must not authorize work or silently switch context. `/recap <url>` is the path
   to a new context, not a retry of revoked authority.
5. Inspect `/proposals all` and `/knowledge receipts`. If approving a test task is
   appropriate, repeat the same approval and confirm only one external effect.
   Verify submission versus canonical completion separately. An uncertain card
   can be explicitly re-presented with `/knowledge proposal <id>`.

Offline regression: from the repository root run `make test` (the same as
`python -m pytest -q`; the install command is in [harness/README.md](harness/README.md#tests)).
No live deployment or model quality claim follows from passing synthetic tests; record
those checks separately.

---

## Architecture

```
┌────────────────────────────────────────┐
│ Laptop (occasional, on-demand only)    │
│  - .me (Personal OS, markdown)         │  When you edit, run:
│  - scripts/local/sync_os_to_blob.py    │  → pushes markdown to personal-os/
└──────────────────┬─────────────────────┘
                   │ (on-demand, never scheduled)
                   ↓
┌──────────────────────────────────────────────────┐
│ Azure (foundrylab-rg, swedencentral)             │
│                                                  │
│  Storage Account                                 │
│   ├─ personal-os/      ← OS markdown mirror      │
│   ├─ briefing-context/ ← LEGACY, no longer read  │
│   └─ legacy capture queue (not the active flow)  │
│  Key Vault   (bot token; legacy encryption key)  │
│  App Insights                                    │
│                                                  │
│  Function App (Python, Flex Consumption)         │
│   ├─ telegram_webhook        (HTTP)              │
│   ├─ morning_briefing_timer  (07:30 UTC default) │
│   ├─ weekly_review_timer    (Sun 18:00 UTC)      │
│   ├─ reaper_poll_timer      (every 30 minutes)   │
│   ├─ capture forwarding → memex                │
│   ├─ tool_briefing_context   (HTTP, agent tool)  │
│   │     reads personal-os/ blobs, builds         │
│   │     selected context JSON in-process         │
│   ├─ tool_weather            (HTTP, agent tool)  │
│   └─ vault_recent / vault_read → mindVault      │
│         │                                        │
│         ↓ calls                                  │
│  Foundry project: mindMe                         │
│   └─ Hosted agent: companion                     │
└──────────────────────────────────────────────────┘
           ↑↓
┌─────────────────────┐
│ Telegram bot        │
│ allowlist: [me only]│
└─────────────────────┘
```

**Key principle (revised 2026-05-16):** the morning briefing pipeline runs
entirely in Azure — no laptop required at run-time. The Personal OS markdown is
mirrored to a **private** blob container (`personal-os/`) guarded by
managed-identity RBAC and Microsoft-managed at-rest encryption. The previous
application-layer AES-GCM briefing blob is now legacy only. See
`docs/architecture.md` for the trade-off discussion and the current security
boundary. Agent tools require a Function key supplied through a Foundry project
connection; only the health probe and secret-verified Telegram webhook are anonymous.
The snapshot selects fields; it is **not a general-purpose personal-data sanitizer**.
Dashboard bullets and area/project titles can reach the companion and Telegram.

---

## Repo layout

```
mindMe/
├── ARCHITECTURE.md           # code map: entry points, routing, modules, rules, examples
├── AGENTS.md                 # hard rules for anyone changing the code (read first)
├── Makefile                  # `make test`
├── pytest.ini                # test discovery: harness/tests
├── agent/                    # Foundry agent-facing tool schema / metadata
│   └── openapi-tools.json
├── harness/                  # the Azure Functions app (webhook, timers, task web)
│   ├── function_app.py       # entry points and wiring
│   ├── *.py                  # one module per concern (see ARCHITECTURE.md §4)
│   ├── web/                  # static task workspace and dashboard shell
│   ├── tests/                # offline pytest suite
│   ├── host.json
│   ├── vault-layout.json
│   ├── requirements.txt
│   ├── requirements-dev.txt  # pytest deps for the unit tests
│   ├── requirements-ui.txt   # Playwright for the browser UI tests
│   └── README.md
├── infrastructure/           # Bicep deployment definitions
│   ├── alerts.bicep          # alert rules; deploys on its own
│   ├── main.bicep
│   └── main.bicepparam
├── scripts/
│   ├── audit-leaks.ps1       # personal-data scan, run before every push
│   ├── dev/                  # bootstrap, deploy-readiness and smoke-test helpers
│   └── local/                # runs on laptop on demand
├── knowledge/wiki/           # pages added by the memex pipeline (not code)
└── docs/                     # architecture, deployment record, one design doc per feature
```

Layout borrows patterns from [`agentMode`](https://github.com/samoletovs/agentMode) and [`foundryLab`](https://github.com/samoletovs/foundryLab). `harness/function_app.py` registers the functions, routes Telegram updates and injects every external effect; the rules live in the sibling modules. Start with [ARCHITECTURE.md](ARCHITECTURE.md) before changing either.

---

## Status

The Function App is deployed; see [the deployment record](docs/deploy.md).
The September 2026 review found that healthy HTTP responses did not establish
end-to-end usefulness. The private mirror's sync manifest was last modified
**2026-07-30**, and the queried seven-day telemetry contained no recorded briefing
sends. That is missing evidence of delivery, not proof that every briefing failed.

Reliability guards now cover authenticated tools, retryable capture failures,
complete delivery of long Telegram replies, yesterday's journal, explicit
unavailable states, section-safe fallbacks, and mirror freshness. A mirror two
calendar days old is labelled stale. Local sync compares content hashes and refuses
to publish a successful manifest after file/transfer errors.

No personal data was refreshed as part of that review. The mirror remains
**upload-only**: deleting a local file does not delete its cloud copy. After the
next successful sync, the source inventory excludes retained, deleted files from
runtime reads. Legacy manifests without an inventory cannot certify freshness.

---

## Operating constraints

- **Cost cap:** €5–10/month. Azure budget alert set at €8.
- **Model:** `gpt-6-luna` (routine, `reasoning: none`). `gpt-4o-mini`/`gpt-4.1` retire 2027-04-14.
- **Region:** `swedencentral` (matches foundrylab-rg).
- **Identity:** separate Telegram bot from `agentMode`. Allowlist of one. Never has access to family chat or Microsoft work account.

---

## Out of scope (v1)

Vision, multi-agent orchestration, family-context bridge, long-term memory,
calendar integration, and RPA remain outside the current scope. Voice forwarding
and research requests are already implemented.

## What would make it valuable

1. **Fresh, approved inputs.** Decide which non-sensitive mindVault files should
   feed the briefing; do not automatically expand uploads from the sensitive vault.
   Add reliable event-driven refresh and an explicit deletion policy.
2. **Close a loop, not just capture it.** Surface at most three actionable items,
   with Done / Later / Drop actions persisted by memex. Show overdue work, not
   just the nearest future deadline.
3. **A genuinely conversational review.** Keep short-lived chat context with an
   explicit reset and retention policy, then guide one weekly-review step at a time.
4. **Make delivery observable.** Record last attempted/delivered briefing,
   source age, capture acceptance, and downstream completion separately.
   Choose the owner's local timezone explicitly; current timers use UTC.
5. **Prove value before adding RAG or more agents.** Run a two-week trial:
   useful briefing on at least 10 of 14 days, zero silently lost captures,
   at least five tasks closed from Telegram, and less than one minute of
   daily inbox maintenance. If that fails, simplify the loop rather than
   adding more generated text.

---

## Related

- **[samoletovs/mindVault](https://github.com/samoletovs/mindVault)** — Personal OS this agent operates on (private). Synced zone; sensitive tier stays in the OneDrive `.me` vault.
- **[samoletovs/agentMode](https://github.com/samoletovs/agentMode)** — Family agent. Pattern reference.
- **[samoletovs/foundryLab](https://github.com/samoletovs/foundryLab)** — Foundry research lab. May absorb a port of `mindMe` as agent #6 for comparison.
- **[samoletovs/naurolabs](https://github.com/samoletovs/naurolabs)** — Landing page catalog.
