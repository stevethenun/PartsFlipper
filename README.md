# Used Parts Flipper v1.0

A local, single-user, mobile-friendly web dashboard for the two Twin Cities U Pull R Parts yards. Python 3.10+; standard library only. No npm, pip installs, database service, or API key required for the baseline features.

## Quick start (Windows)
1. Extract the entire ZIP to a permanent folder, e.g. `C:\UsedPartsFlipper`.
2. Install Python 3.10+ if necessary. Double-click **Start-Flipper.bat**. Or open PowerShell in the folder and run `py -3 app.py`.
3. Open http://127.0.0.1:8765. If the browser opens before startup, reload once.
4. Open **Settings**, review the defaults (Cameron WI, $300 inventory budget, tax assumption, 6:30 AM departure, 7 PM return, yard hours and drive durations). Choose the intended trip date. Check source terms/permission, then enable website monitoring if authorized. Save and press **Scan now**. See **Monitor** for errors, full snapshot status and refresh timestamps.
5. Open **Day plan** and choose a route. Export the offline HTML pack, task CSV, or Print / Save PDF from your browser. The HTML file can be copied to a phone, opened in a browser and read without internet; external links still need internet. Some mobile file previewers do not run JavaScript, so checkbox persistence requires a browser with local storage support.

Mac/Linux: `python3 app.py`; open the same address. Default bind is loopback only, intentionally not publicly exposed. To access the dashboard remotely, use a secure authenticated private tunnel or remote desktop; do not expose this unauthenticated server to the Internet. The trip pack is designed for phone use without remote server access.

## Automatic monitoring
- With monitoring enabled, the app scans the two inventory pages and official pricing approximately every six hours (editable) while the process is running. It is a foreground local service, not a cloud subscription. A sleeping or powered-off computer cannot scan.
- For always-on operation, run `app.py` at sign-in using Windows Task Scheduler with **Start in** set to the extracted folder, Python executable as Program and `app.py` as argument. Set it to restart on failure and avoid parallel instances. Keep the machine awake. Enable monitoring from the dashboard first. A single service instance is recommended. Or schedule `py -3 app.py --scan-once` at intervals **when the server is not running**; do not use both simultaneously. The same state file is used.
- Inventory source: the JunkyardInventory.com aggregator for East Bethel and Rosemount; official yard inventory at https://upullrparts.com/inventory/ is linked for cross-checking. Its dynamically loaded inventory was not integrated directly. Aggregator may lag or be incomplete. The initial 13 vehicles are a partial December 5, 2026 research snapshot, not a live scan or full yard inventory. Initial 8 comps are provisional research evidence. The UI warns about missing/stale full refreshes.
- Refresh checks robots.txt; only enable where authorized by site terms. The table parser checks pagination, unique VIN count, and expected total; if retrieval fails or total changes, it retains the last snapshot and logs the error. It does not bypass blocks or CAPTCHAs. Official catalog prices are matched by label and refreshed when accessible; absent labels retain baseline prices. Verify exact classification and any core charges at checkout.
- The yard inventories vehicles, not individual components. No guarantee a vehicle remains or a part is present. Call and verify. Do not pull restricted/unsafe components.

## eBay and sold data
The official Marketplace Insights sold-data API is restricted and not open to new users (https://developer.ebay.com/api-docs/buy/static/ref-buy-browse-filters.html). This version does NOT scrape eBay or present active asking prices as sales. Product Research (https://www.ebay.com/sh/research) and sold searches are linked for each rule. Use exact OEM numbers, same side, trim, quantity, condition and options.

Enter individual comps in Sold research, import a normalized CSV, or place an authorized `sold_comps.csv` in `data/`. For automated sold-price refresh from your own licensed provider/adapter, configure its HTTPS CSV endpoint in Settings and optionally set the environment variable `FLIPPER_FEED_TOKEN` for bearer authentication. The supplied CSV schema is a contract for that adapter, not a claim of compatibility with a specific commercial provider; no paid API subscription is bundled. Only use trusted endpoints and data you have permission to use. Do not enter eBay credentials. Local CSV is re-read on each refresh. A full automatic sold-data workflow requires a compatible authorized feed.

```
rule_id,sold_date,price,status,url,notes
```

Statuses: `confirmed` = user/provider verified actual accepted price, `displayed` = sold listing displayed price but exact accepted price not independently verified, `offer_unknown` = displayed price with unknown accepted offer; excluded from calculation. Price is USD total comparable item price (exclude shipping/tax; use consistent free-shipping comps). Date YYYY-MM-DD. One listing per row. `rule_id` from rules.json. URL is recommended; duplicate listing URLs per rule update the record. Data should be exact matching, used, single-unit comparisons unless a rule is explicitly for a set. Part-level fitment is not automatic. No credible sell-through rate can be computed without active listing counts and complete sales coverage, so none is fabricated.

## How ranking works
- Year/model rules (26 supplied). VIN and donor year are clues, not guaranteed option/part compatibility. Newer arrivals get a small score boost. Only the configured age range is considered. Generic owner-manual rule defaults low and normally fails profit threshold.
- Confirmed comps take priority over displayed sales. Median accepted price is reduced by 5% when >=3 confirmed comps, 15% for fewer confirmed comps, or 20% for displayed-price comps. Otherwise a clearly labelled fallback estimate is used. Unknown offers are ignored in target calculation. Estimates can be disabled. Require confirmed sales for the strictest mode.
- Profit = target sale − tax-inclusive purchase − estimated shipping/packing − marketplace fee − per-order fee − defect/return reserve. Tax and marketplace fee are configurable assumptions; eBay fees can depend on shipping and tax. No income taxes, labor, core deposit, or promoted listing fee modeled unless included in your assumptions. Trip profit also deducts configured fuel/other costs and admission per yard. Include food costs in the fuel/other field if desired. Risk-adjusted score weights net by 1.0 (confirmed), 0.65 (displayed), 0.35 (estimate) before trip cost. This is a ranking heuristic, NOT statistical expected profit or sale probability.
- Plan considers each single-yard option and both two-yard orders, uses a greedy ranked selection within budget, time window, gate cutoff, search buffer, duplicate rule cap and travel durations. It clusters by numeric row; no physical walking map or live traffic. Times are estimates; set actual driving durations before a trip. The optimizer does not guarantee the mathematically optimal plan. Google Maps links provide navigation. A negative risk-adjusted score is flagged as no-go.
- Field status supports found, purchased and skipped. Purchased/skipped targets drop out of the next generated plan. Export your planned trip before visiting for a fixed task list; offline checklist marks are local to the export, not synced back into the app. The profit ledger is separate for actual completed sales; it does not automatically sync with eBay.

## Data / extending
- `rules.json`: model patterns (pipe-separated), year range, part, yard price label, fallback cost, estimate, ship/packing, minutes, tools, inspection, research query. Add rules and restart. Use uppercase model patterns. Avoid mixing incompatible parts under a common rule ID. For high-value exact-match data, create a dedicated OEM-number rule.
- `seed_inventory.json`, `seed_comps.json`: partial historical research, supplied for immediate preview; not live results. 
- `data/state.json`: all settings, snapshots, comp history, pick marks, realized sales. Back up this file periodically. State is written atomically. To reset, stop all instances and rename/delete state.json. The server does not require a database.
- `app.py`: parsers, refresh scheduler, profitability, planning and local JSON HTTP endpoints.
- `dashboard.html`: responsive local UI. No third-party web libraries. 
- `sample_trip_pack.html`: example of exported field instructions, generated from the seed snapshot and not a verified future trip.
- `test_app.py`: local unit tests, `python -m unittest -v`. They use fixtures and do not connect to websites.

Source references: https://junkyardinventory.com/u-pull-r-parts/u-pull-r-parts-east-bethel ; https://junkyardinventory.com/u-pull-r-parts/u-pull-r-parts-rosemount ; https://upullrparts.com/part-pricing/ ; https://upullrparts.com/contact/ ; https://www.ebay.com/help/selling/selling-tools/terapeak-research-and-SEO?id=4853 . Current published hours observed 9 AM–5 PM with entry cutoff 4:30 PM, but confirm before travel. No live scan or provider feed can be tested inside the offline build environment. Website parsing may need adaptation if the provider changes its layout or restricts access.
