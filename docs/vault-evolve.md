# Daily idea (mindVault knowledge review)

This is an executable cloud adapter, not a claim that an Azure Function can load
editor skills. Its reasoning and evidence format implement the shared
`vault-evolve` **receipt v1**, reviewed at shared-toolchain revision
`995257cdc183c8c12a15ee43b3c210db6da7a0d9` (2026-09-13).
The canonical skill remains in the shared skills library; no corporate repository
credential or customer source is required by this personal runtime.

When changing that shared contract, explicitly review this adapter and the memex
writer together. Keep the synthetic quote-ID, proposal-only and readable-pair tests
green. Do not silently fork the contract or describe integrity checking as proof of
factual correctness or knowledge acquisition.

## Purpose since 2026-12-13: one idea you can act on

The first version looked for "connections, evidence gaps or small applications" in a
rotating selection of notes and sent up to three cards every morning. Its history
showed little value: 196 findings in 75 reviews, 24% of them only described what the
selected excerpts did not show, many linked unrelated topics (a shopping note and an
AI delivery note),
and the last 29 delivered cards got no button press or reply. Since 2026-11-29 the
model also had no goals, because `home.md` has no confirmed focus section.

Now the review sends **at most one idea**, or nothing:

- An idea is one specific action that helps an open task, a confirmed goal or an
  active project, or gives a clear gain in time, money, health or learning. It names
  what to do, why it helps the owner and a first step of 30 minutes or less.
- The model sees the confirmed goals (often none), up to eight open tasks from the
  memex open-loops projection, and note excerpts. Tasks are anchors, never quotable
  evidence. Test tasks (`synthetic`, `fictional`, ...) are ignored.
- Source selection reads changed notes first, then notes whose **file names** share a
  word with the open tasks, then the ordinary rotation. Only paths are compared; the
  inventory never reaches the model.
- The model returns up to three candidates with an honest value of 1 to 5. Code keeps
  the single highest-value new candidate with value 4 or more. A candidate whose text is
  about the notes or the review itself ("the excerpts do not show ..."), asks a
  question, or contains a word that the memex writer rejects is dropped, not sent.
  Dropped candidates are counted in the receipt limitations, never shown as findings.
- The generation schema offers only `application` and `conceptual` kinds and
  `observed`/`inferred` basis: no connections, evidence audits or familiarity questions.
  The published receipt still has the v1 shape. The finding statement is
  "headline. idea\nWhy it helps: reason", and the proposal is the first step.
- gpt-6-luna uses low reasoning effort for this one daily call (0 to about 400
  reasoning tokens in the 2026-12-13 shadow runs). Every other luna call stays at none.
- A quiet day sends nothing and creates no review PR. `/evolve` shows the result.

## Runtime and boundaries

- `MINDME_DAILY_EVOLVE_ENABLED=true` opts in to the existing **07:30 UTC** morning
  timer. There is no new cron, workflow, model deployment or infrastructure SKU.
- The saved `knowledge` briefing-section preference controls the scheduled review.
  `/briefing off knowledge` pauses it; `/briefing on knowledge` resumes it.
  Explicit `/evolve now` is an on-demand request even while that section is off.
- The original briefing and the knowledge review are independent deliveries.
  Failure is surfaced, not treated as a successful empty review; one failing
  review does not prevent the original briefing. Failures log the error type and
  its fixed snake_case reason code (for example `reason=review_sources_unavailable`),
  never content; non-internal errors log `reason=-`.
- The host timeout is five minutes for the combined timer workload, within the
  existing consumption plan. An HTTP caller can time out earlier; inspect retained
  state before retrying rather than inferring failure or success from that timeout.
  Invocation-local elapsed budgets reserve cleanup time: 285 seconds for the timer
  (which also holds the opt-in markets check and its save, 10 seconds each),
  75 for the original briefing, up to 170 for the independent review, and 180 for
  on-demand controls. Sources, model, publication and delivery have child limits.
  Two admitted SDK I/O workers and one separate outcome worker bound buffered
  reads/authentication without an unbounded queue. A timed-out issued mutation may
  still finish remotely; it is reconciled, never described as cancelled.
- Only the configured personal **mindVault** repository is permitted. Work vaults,
  the private mirror, raw/ignored material and generated reviews are excluded.
  Source selection and approved focus extraction reuse the existing safe reader.
- At most 16 source fetches, 12 evidence sources, 9,000 quotation characters, three
  model candidates and one published idea per review. Model output is capped at 2,400
  tokens on the existing configured briefing model; at most two generation attempts per
  UTC day.
  Review files are capped at 64,000 bytes each, 512,000 bytes total and six path
  components, matching the writer without narrowing legacy briefing reads.
  Project evidence requires `status: active`; a focus link alone is not independent
  authorization for the writer to admit a project README.
- The model selects supplied source/quotation IDs. Code restores the actual
  literal quotations, raw-byte SHA-256 hashes and proposal-only receipt.
  Source revisions are rechecked before publication. memex independently checks
  source bytes, quotations and source eligibility before accepting the pair.
- Connections are no longer generated. Published reviews from before 2026-12-13 can
  still hold a `connection` finding, and the dashboard still validates its two
  distinct sources.
- Review selection and revalidation apply the writer's stricter privacy,
  metadata and derived-source rules. Ordinary action-briefing eligibility is
  unchanged. A retained prepared review with an ineligible source is invalidated,
  not repeatedly resubmitted or rewritten under its existing action ID.
  A matching, allowlisted writer policy rejection is retained as a failed receipt,
  with only its fixed code logged; it is not reported as a service outage.
- New observations, evidence gaps, conceptual bridges and application candidates
  are interpretations of a bounded selection, not a diagnosis of the owner's
  knowledge. Repeated summaries are not independent corroboration. Ideas are
  suggestions; nothing starts until the owner taps a button.

## Persistence, publication and approval

The existing private container holds
`system/mindme/vault-evolve-state-v1.json`: up to 14 daily records, source manifests,
review/delivery receipts and scoped feedback. It uses the existing 1 MiB CAS
store at a separate blob path; action-briefing state is not repurposed.

Findings produce immutable `review.md` and `review.json` files under
`reviews/vault-evolve/YYYY-MM-DD/` through the existing authenticated memex
`personal_action` writer. A submitted PR is described as **not yet canonical**;
neither submission nor Telegram delivery means its proposals are approved.
Quiet/no-action reviews remain private and do not create empty vault PRs.
Published reviews are derived artifacts, never sources for the next review.

One date-bound action ID is reused after an uncertain write; prepared content is
not regenerated or substituted. The canonical commit pin remains outside the
exact v1 receipt in the writer request envelope and is reused unchanged. A CAS
claim prevents simultaneous preparation.
Message IDs are checkpointed after each confirmed Telegram send. An interrupted
send with unknown outcome blocks automatic retry: `/evolve retry` explicitly
accepts that the last message may be duplicated. Completed daily runs are no-ops.

The idea card's Already know and Not useful buttons save feedback only. They do not
start research, create tasks, edit wiki conclusions or mark material read.
Curation remains a reviewed edit. The existing `brief1|` proposal approvals and
memex capture callbacks are unchanged. Two buttons start one explicit, bounded action
each, because the owner asked for this flow on 2026-12-13:

## Tell me more and Create GitHub issue

```mermaid
flowchart TD
    Card["Idea card: headline, why it helps you, first step, web question"] -->|Tell me more| Claim{"Claim for this idea; 5 a day"}
    Card -->|Already know / Not useful| Feedback["Save feedback; remove the buttons"]
    Claim -->|Already sent or busy| Toast["Short notice only"]
    Claim -->|Claimed| Web["Web search for the one public question (optional)"]
    Web --> Brief["Private brief: what it is, how others do it, plan, watch out"]
    Brief --> Details["Details message: Create GitHub issue / Not useful"]
    Details -->|Create GitHub issue| Issue["One mindVault issue, label idea, hidden marker"]
    Issue --> Link["The button becomes a link to the issue"]
```

- **Tell me more** (`evolve1|more|DATE|F1`, or a reply such as "tell me more" to the
  card). mindMe acknowledges the tap at once, rechecks the cited note versions, and
  claims the idea in the private evolve state (a five-minute lease). With
  `MINDME_IDEA_WEB_SEARCH=true`, it sends only the idea's public research question to
  the Responses API `web_search` tool (`tool_choice=required`). Web IQ can process the
  query outside the Azure compliance boundary, so nothing else is sent: no note text,
  task or idea wording. The card shows the exact question before the tap ("Tell me
  more searches the web for …"), and only a question that the delivered card showed is
  searched. A card made while web search was off, or by an older build, gets a brief
  without the web. So nothing leaves mindMe that the owner did not see.
  The question is checked when the idea is made and again before the search
  (`research_question` in `vault_evolve.py`). It is not searched when it:
  - contains a private word (`public_knowledge_question`, the rule for other
    model-written public questions: my, our, client, employer, household, personal,
    private, repository, mindVault, salary, medical, an email address or a secret), or
    a hidden control or format character, or
  - copies 4 words in a row, with at most one common word, from an open task, a goal,
    the owner's feedback, an earlier idea or a note, or contains a whole task title of
    3 or more words, or
  - repeats a number of 3 or more digits (years too: "2000 EUR" is an amount) from the
    owner's tasks, goals, feedback or earlier ideas, or
  - repeats a name (2 or more capitalized words in a row) from those texts that the
    notes do not use. A name that the notes also use is a tool or a topic, for
    example "GitHub Actions".

  A shared topic word is allowed. A one-word name cannot be told from a tool name, and
  a note about a person makes that person's name look like a topic. In those cases the
  card is the guard: the owner decides when the card shows the question. Before the
  search, the stored record holds only the notes, so the second check uses the note
  rules. A
  second call without tools writes the brief from the idea, the cited note quotes and
  that research, with strict JSON output. Each practice can cite one returned web
  source by number. Links lose tracking parameters, and a link with a credential-like
  parameter is dropped. The brief shows the exact search text again, or says that the
  web was not searched.
- At most five paid attempts a day (web search plus model calls), failed ones included.
  The brief is saved before it is sent. A repeated tap, a reply or a Telegram retry
  never pays twice: if Telegram does not confirm the delivery, the next tap sends the
  saved brief again. The paid work stops 15 seconds before the invocation limit, so a
  failure can still release the claim. The failure notice is best-effort, and the
  webhook answers 200 so that Telegram does not repeat paid work.
- **Create GitHub issue** (`evolve1|issue|DATE|F1`) works only on the details message.
  It opens one issue in `MINDME_IDEA_ISSUE_REPO` (default `DIG_REPO`, the mindVault
  repository) with the `idea` label, which no workflow acts on. The body holds the
  idea, the brief, the note and web links and a short checklist, with Markdown and HTML
  from model text escaped. A hidden `<!-- mindme-idea:DATE:F1:ACTION -->` marker lets an
  uncertain create (lost reply or 5xx) find the issue by listing recent `idea` issues
  instead of creating a second one. A body that matches the private-content patterns
  is refused. The button then becomes a link to the issue.
- The brief, its citations and the issue receipt live in the idea's delivery record
  (`follow_ups`) and expire with it after 14 days. A changed or newly excluded note
  removes them with the rest of the derived text. Logs hold only status codes,
  counts and lengths.
- Feedback records the strongest signal for the next ideas: "Wanted more details",
  "Made a GitHub issue", "Not useful", "Not useful after the details" or
  "Already familiar". It is still feedback, not a permanent profile.

## Telegram controls and feedback

| Command/interaction | Meaning |
|---|---|
| `/evolve` | Show today's idea and its recorded publication receipt |
| `/evolve now` | Look for today's idea if the daily run did not finish |
| `/evolve retry` | Explicitly retry an unconfirmed delivery; last message may repeat |
| Tell me more | Research the idea and send a short brief (see above) |
| Create GitHub issue | Open one issue for laptop work from the brief (see above) |
| Already know / Not useful | Save feedback bound to the actual message/idea and remove the buttons; the authenticated web inbox uses the same feedback service |
| Reply with text or voice | Save at most 280 non-sensitive characters of scoped feedback |
| Reply `why` | Show literal supporting quotations |
| Reply `snooze YYYY-MM-DD` | Reconsider within the 13-day feedback horizon |
| `/evolve feedback` | Inspect retained feedback |
| `/evolve forget YYYY-MM-DD` | Remove that day's feedback, not a published artifact |

Cards sent before 2026-12-13 keep their Useful / Already know / Not useful buttons,
which still save feedback. A reply "tell me more" to such a card also sends a brief.

Feedback expires with the 14-day review window and is not a new permanent profile.
`evolve_feedback.py` owns that transport-independent persistence and evidence
recheck. The web uses canonical review/finding IDs, not replayed Telegram
callbacks, and includes the last feedback version in each mutation. Retrying the
same choice is idempotent; a changed concurrent choice is not overwritten.
For a canonical review with no retained delivery record, an explicit web feedback
write may seed a `canonical`-phase receipt in the same private evolve state.
It has no Telegram message IDs and is not described as delivered. The ordinary
loop can later deliver that exact canonical review without model generation or
republishing. Explicit web feedback constrains repetition even before Telegram
delivery; merely opening a review does not.
Deletion removes it from future model inputs; it is not retained in cached prompts.
A changed/deleted or newly excluded source invalidates retained derived text on
the next daily scan or relevant interactive read. Delivery retries recheck sources
and cannot overwrite a concurrent invalidation. Expiry applies on access too,
not just when the timer runs; accepted snoozes cannot outlive their review record.
Only confirmed delivered findings suppress repetition, identified by source
versions, finding kind and exact quoted evidence rather than model wording.
Distinct evidence from the same page remains eligible for a new finding.
Content-free finding/message bindings survive invalidation for the retained review
window, so a reply to removed evidence is refused instead of becoming a new capture.

The writer uses an immutable per-day PR, not an accumulating mutable review branch.
Unmerged review PRs can therefore accumulate; quiet days do not add one. A branch-only
uncertain write requires operator reconciliation instead of blind retry or revival.

## Release and rollback

Deploy the memex writer first; deploy this runtime with its flag off; verify
existing capture, owner auth and `/ping`. Enable only after the writer and current
model work. Verify `/evolve now` against real allowed sources and actual Telegram
message receipts plus the paired artifact PR. Run again to prove daily idempotence.
Health HTTP 200 alone is insufficient.

Rollback: set `MINDME_DAILY_EVOLVE_ENABLED=false` without deleting receipts or
changing the original action-briefing flag. The Bicep template default is off;
the approved personal production parameter is on. Use the existing safe
configuration-update procedure, not a full clean-rebuild deployment.

The 2026-12-13 idea flow adds no timer, model deployment or Azure resource. Before
its first use, create the `idea` label in the issue repository
(`gh label create idea --repo samoletovs/mindVault --description "Daily idea to investigate on a laptop"`).
`MINDME_IDEA_WEB_SEARCH=false` turns off only the web step: Tell me more then writes
the brief from the idea and its notes and says that the web was not searched.
