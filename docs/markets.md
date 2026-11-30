# Markets brief and price alerts (opt-in)

A small market view for a long-term investor, in support of the owner's written
plan. It shows market figures only: never amounts or holdings. It never gives trade
advice and never places an order. The owner decides and places every order.

The feature is **off by default**: `MINDME_MARKETS_ENABLED` must be `true`. While it
is off, mindMe makes no market request, adds no briefing section, and every markets
command replies that markets are disabled.

## What it adds

| Where | What |
|---|---|
| Sunday 18:00 UTC, after the weekly review | One separate message: global stocks and the S&P 500 (last close, weekly change, distance from the 52-week high), the dip rule status, the ECB deposit rate and the next ECB rate decision, EUR/USD (ECB reference rate), Latvian savings bond offers, your watchlist and your price alerts |
| Morning briefing, 07:30 UTC | Nothing on a calm morning. One **Markets** note only when a rule fires: the dip rule level is reached, a savings bond rate changed, or a price alert was reached |
| `/markets` | The weekly block now |
| `/alerts` | Your alerts and their status, the dip rule status and your watchlist. It makes no network request |
| `/watch TICKER.EXCHANGE`, `/unwatch TICKER.EXCHANGE` | Add or remove a watchlist symbol (at most 8). `/watch` alone lists them |
| `/alert TICKER.EXCHANGE above PRICE`, `/alert TICKER.EXCHANGE below PRICE` | Set a price alert, or replace the alert in the same direction (at most 8 alerts) |
| `/alert clear TICKER.EXCHANGE` | Remove the alerts for that symbol |

Symbols use the price source's format, `TICKER.EXCHANGE`: for example `VWCE.XETRA` for
Xetra or `GSPC.INDX` for an index; US listings end in `.US`. `/watch` and `/alert` check
the symbol with the price source and refuse one that has no data. A price uses a dot or
a comma for decimals and no thousands separator. Commands work only in the allow-listed
chat and come before every other text handler, so a reply binding cannot claim them.

`/briefing +markets` and `/briefing -markets` turn the scheduled messages on and off.
If no briefing preferences were ever saved, every section is on, so markets start as
soon as the flag is set. With a saved selection, add the section explicitly. With the
section off, nothing is checked or sent on schedule, but `/markets` and the commands
still work. While the flag is off, the `markets` section does not exist at all: a saved
`markets` entry is ignored and the briefing behaves exactly as without this feature.
The section never adds input to the briefing itself: with only `markets` selected, the
morning message is the short "sections are switched off" greeting plus any note.

## Rules

The maths is deterministic code in `harness/markets_rules.py`. A model never computes,
receives or phrases a market figure: the morning note and the weekly block are fixed
templates.

- **52-week high:** the highest daily close in the 364 days to the last close. It needs
  at least 300 days of history, otherwise the distance is not shown and the dip rule is
  not checked. Prices are closing prices, not adjusted for dividends.
- **Weekly change:** the last close against the last close 7 to 14 days earlier.
- **A close counts** only when its session has finished: a close dated today counts from
  22:00 UTC.
- **Dip rule:** the global equity proxy closes 15% or more below its 52-week high. The
  note says "Dip rule level reached: review your plan." It fires once and re-arms when
  the proxy is again 14% or less below its high. The weekly block's dip line states the
  level for the close it shows, so it is correct even before the first morning check.
- **Price alert:** `above` fires when a close is at or above the level, `below` when it is
  at or below. It fires once and re-arms after a close at least 1% back on the other side,
  so a price that stays near its level does not alert every morning. A new alert starts at
  the last close and does not replay older history. After missed mornings, each new close
  (up to 10 days) is checked in order, so a crossing between checks is still reported.
- **Savings bond rates:** a new Treasury offer is reported once, when a term's rate differs
  from its previous rate. On the first check, only an offer from the last 7 days is reported.

When several rules fire on one morning, the note lists them. Above 35 words it becomes one
short summary that points to `/alerts` and `/markets`, so it always fits the one-minute
morning overview.

## Data sources

| Source | Data | Key | Limits | Terms | Cost |
|---|---|---|---|---|---|
| [EODHD](https://eodhd.com) end-of-day API | Daily closes: the global proxy (default `VWCE.XETRA`, the Vanguard FTSE All-World UCITS ETF on Xetra, as a market thermometer), the S&P 500 (`GSPC.INDX`) and your symbols | Yes, free plan, in Key Vault | 20 requests a day, one year of history, reset at midnight GMT. It answers HTTP 402 when the allowance is used up | A non-professional user may store and analyse the data for their own investing. No redistribution or display to others ([terms](https://eodhd.com/financial-apis/terms-conditions)). Prices are indicative | Free |
| [ECB Data Portal](https://data.ecb.europa.eu) | Deposit facility rate (series `FM.B.U2.EUR.4F.KR.DFR.LEV`, one observation for each change) and the EUR/USD reference rate (`EXR.D.USD.EUR.SP00.A`) | No | One small CSV request each, on Sunday and for `/markets` | Official ECB statistics, free to reuse with the ECB named as the source | Free |
| [ECB meeting calendar](https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html) | The next monetary policy decision (the meeting day with the press conference) | No | One page of about 100 KB, on Sunday and for `/markets` | A public ECB page. If its layout changes, the line is omitted | Free |
| [Latvian Treasury savings bonds](https://www.krajobligacijas.lv) | `GET /api/offers/today`: rate and previous rate for each term | No | One small request each morning, on Sunday and for `/markets` | The public JSON that the official site uses. No published API terms | Free |

Rejected sources: Yahoo Finance's terms forbid automated collection without permission,
Stooq now answers scripts with a browser challenge, and Twelve Data's free plan is for
non-display use only.

### Price request budget

One EODHD request returns a year of closes for one symbol.

- Each morning: one for the global proxy and one for each symbol with an alert, so at
  most 9. The morning check always asks for new closes.
- Sunday evening: the S&P 500 and the watchlist symbols that were not fetched in the last
  12 hours, so at most 9. The global proxy and alert symbols come from the morning.
- `/markets`, `/watch` and `/alert` reuse the private 12-hour copy of the closes. A new
  symbol costs one request.

The worst case is 18 requests on a Sunday (19 if the morning's private copy could not be
saved). If the allowance is used up, prices are omitted with a note until midnight GMT,
and the 07:30 UTC check always runs after the reset. The ECB and Treasury sources need no
key and are not counted.

## Timing and cost

No new timer, schedule, model call or Azure resource. The morning check runs inside the
existing 07:30 UTC morning timer, after the previous US close (20:00 or 21:00 UTC), so
each run sees the last finished trading day. Weekends and holidays bring no new close, so
nothing fires twice. The check has its own 10 seconds before the briefing's time limit
starts, so it cannot take time from the briefing, and it never blocks the briefing: a
failed source omits its line. The weekly block follows the existing Sunday 18:00 UTC
review as its own message, so a markets failure cannot hide the review. It uses only the
time the run has left before the host's 5-minute limit, and its sources keep 15 seconds
in reserve for the claim and the send. The only new cost is the free EODHD account.

## Private state

Watchlist symbols, alert levels and their state are personal content. They stay in the
private `personal-os` container, never in Git, logs, spans, documentation or test
fixtures:

| Blob | Holds | Written by |
|---|---|---|
| `system/mindme/markets-prefs.json` | The watchlist (at most 8) and alerts (at most 8): symbol, direction, level and creation date | Owner commands, with ETag compare-and-swap |
| `system/mindme/markets-state.json` | For each alert and the dip rule: waiting or reached, the last checked close, the last bond offer and its rates, and today's weekly claim | The morning check, saved only after its note is delivered |
| `system/mindme/markets-cache.json` | Daily closes fetched in the last 3 days (at most 512 KB) | Each price request, best effort |

Invalid preferences or state fail closed: nothing is overwritten and nothing is sent.
To delete everything, use `/alert clear` and `/unwatch`, or delete the three blobs.

The morning note is delivered first and the state is saved after that, only when a sent
message contained the note. If delivery fails, or the briefing completes a message that
was prepared earlier that day, the same note comes again the next morning. If the save
fails after delivery, the note can come once more. When the action briefing itself
fails, its failure notice carries the note. The weekly block is claimed before it is
sent, so a timer retry does not repeat it. Use `/markets` to see it again.

## Telemetry

One manual span, `markets.fetch`, for each request, with `markets.source` (one of `eod`,
`ecb_rate`, `ecb_fx`, `ecb_calendar` or `lv_bonds`), `http.status_code` and
`response.length`. Never the URL (the EODHD URL holds the key), a symbol, a price or a
level. Request errors become fixed codes such as `symbol_not_found` or
`price_source_limit`, raised without the original error, because an `httpx` error can
name the URL. Logs carry counts, durations and codes only, for example
`markets check done checked=3 failed=0 fired=1`.

## Enable

Deployment needs the checks in [deploy.md](deploy.md#pre-deploy-checklist): the personal
subscription and the budget come first.

1. Create a free EODHD account for personal use and copy its API token.
2. Confirm the identity and budget:

   ```powershell
   az account show --query name -o tsv   # Expect the personal subscription
   ```

3. Store the token in Key Vault. Never commit it, log it or paste it into a chat:

   ```powershell
   $secure = Read-Host -AsSecureString "EODHD token"
   $token = [Net.NetworkCredential]::new("", $secure).Password
   az keyvault secret set --vault-name kv-mindme-ymcpt --name markets-eod-api-key --value $token --query id -o tsv
   Remove-Variable token, secure
   ```

4. Reference it and turn the feature on:

   ```powershell
   az functionapp config appsettings set -g foundrylab-rg -n func-mindme-ymcptc --settings `
     "MINDME_MARKETS_EOD_API_KEY=@Microsoft.KeyVault(VaultName=kv-mindme-ymcpt;SecretName=markets-eod-api-key)" `
     "MINDME_MARKETS_ENABLED=true"
   ```

   Optional: `MINDME_MARKETS_GLOBAL_PROXY=<TICKER.EXCHANGE>` uses another global equity
   symbol for the dip rule. An invalid value falls back to the default.

5. Publish the code from `harness/`: `func azure functionapp publish func-mindme-ymcptc --python`.
   Then refresh the command menu with `scripts/dev/set_bot_commands.py`.
6. In Telegram, send `/briefing +markets` and `/markets`. Add symbols with `/watch` and
   alerts with `/alert`, and check them with `/alerts`.

To turn it off, set `MINDME_MARKETS_ENABLED=false`. The private blobs stay until you
delete them.

`infrastructure/main.bicep` declares `marketsEnabled` (default `false`) and
`marketsGlobalProxy`. A Bicep deployment replaces all app settings, so set
`marketsEnabled = true` in `main.bicepparam` before any rebuild once the feature is live.

## Verify

- `/markets` returns the block. A source that could not answer is listed under
  "Not available now". A missing key shows "Prices need the price source key".
- `/alerts` shows new alerts as "not checked yet" until the next morning check.
- After 07:30 UTC, Application Insights `traces` contain `markets check done`. A fired
  rule adds the **Markets** note to that morning's briefing.
- After Sunday 18:00 UTC, `traces` contain `weekly markets brief sent`.

## Limits

- Prices are end-of-day closes from one provider, not exchange data. They can lag or
  differ from your broker.
- No currency is shown. A level uses the quote's own unit, for example pence for some
  London listings.
- The free plan has one year of history, which is just enough for the 52-week high.
- The next ECB decision is read from a web page. A redesign removes that line until the
  parser is updated.
- Information only: no trade advice, no broker connection and no orders.
