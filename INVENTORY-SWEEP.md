# Yard sweep: original research from the cars actually listed

**Yard sweep** builds its queue from actual inventory rows in your selected yards,
including stable row-based yard references when VINs aren't published. It's a queue, not a claim that every eBay result has
been searched. A make/model/model-year and search phrase are grouped to avoid
researching a dozen similar cars separately. Existing watch rules get a known
part lane; the discovery lane covers 42 component categories, from ABS and
option-specific lighting to roof consoles, wheel caps and interior trim.

The first live pass (December 6) loaded 2,751 unique usable inventory rows from
East Bethel (220), Rosemount (242), Pick Your Part Memphis (1,033), and
Pull-A-Part Memphis (1,256). There were 1,794 within the CLI's 45-day window.
The full yard list and default CLI queue use the complete current snapshot. Duplicate VIN rows
are not duplicate cars. A yard lists vehicles, not which parts are still there.

## Morning research instructions

From a current checkout, an isolated read-only queue:

```sh
FLIPPER_DATA_DIR="$(mktemp -d)" python morning_sweep.py --live --city all --budget 120 > /tmp/parts-sweep.json
```

Existing online inventory rules and source protections are respected. The
script fetches yard snapshots/prices and this project's public evidence files;
it **does not** scrape eBay or YouTube. Family/category search possibilities are counted separately from searches actually checked.
Without a permitted bulk sold-results feed, the queue does not auto-verify thousands of searches.
A source outage is reported, and any
fallback rows are not marked newly checked. Query lanes are rotation-ranked
and clearly distinguished from actual researched outcomes. Launch a paid-data
integration only after permission and an approved feed; none is required for
the existing evidence workflow.

- Start with the query queue and an exact, recent sold sample from currently
  accessible pages. Never use ordinary asks, wrong revisions/options,
  remanufactured units, missing components, counterfeit parts, or bundled
  prices as exact used-unit evidence. Keep a hidden Best Offer out of dollars.
- Prefer exact part label, matching trim/side, chronological comparable dates,
  and an identified donor. Use NHTSA VIN decode where necessary, keeping in mind
  that the VIN does not reveal every option or what's still installed.
- Validate each yard price separately. Core, tax, checkout add-ons, selling
  fees, shipping/packaging and returns all reduce modeled profit. The tool
  uses lower observations and a return reserve; don't extrapolate demand
  percentages from a few indexed pages.
- New exact-number discoveries can appear in the **Daily Trip** and in **VIN
  backup pulls** when the make/model/year is documented, the actual part has
  at least two distinct recent sold records, and the donor inventory is fresh.
  A catalog fit does not confirm the part is installed; check the option and
  number. Without a documented same-yard base and core, or an exact local
  quote, the result stays quote-only. Set/pair prices require a set/pair quote.
  Discoveries do not automatically enter timed routes. The existing checked
  part and missing car controls apply.

Update existing exact rules in `daily_sold_comps.csv` on branch **sold-data**.
New discoveries, catalog observations and coverage go to
`sweep_market.json` on that same branch. Its validated starter example is
`sweep_market_seed.json`. The application keeps last good evidence if the
remote file is invalid or unavailable. Only actual research outcomes get
entries in `checked_jobs`. Public creator leads can go into
`creator_sources` with the source URL and the publicly visible suggestion.
The board doesn't scrape, copy or purchase private paid lists.

The free [eBay Product Research help](https://www.ebay.com/help/selling/selling-tools/product-research?id=4853)
describes how a seller can see the actual Best Offer prices and research a longer
window. This workflow uses public observations and does not claim to have that
account-level data or complete platform-wide sales counts.

For independent public cross-checks, see the provenance on
[UPullScan](https://upullscan.com/about) and its
[Pull-A-Part Memphis page](https://upullscan.com/y/pull-a-part-memphis-memphis-tn/).
Its own estimated parts totals are not independent confirmations of every sold
price, fitment, availability or your actual net; don't copy the whole dataset.

### Day Plan

The **Latest yard and sold checks** section distinguishes qualifying pulls, pulls
that fit the selected route, and newer research leads that are not trip picks.
It shows inventory snapshot timestamps separately from the morning research date
and the app's sold-file check. Retained or stale inventory cannot qualify for
route exports. **Scan this city** is an owner-only, rate-limited inventory and
catalog check; it doesn't start a new eBay research run or enable monitoring.

### Video research lane

The morning research task finds and reviews public YouTube, Shorts and indexed
social clips. It records only a verifiable **donor make/model + part** lead,
the public source, optional observed OEM label and an option/fitment check.
Video revenue, onscreen prices and creator estimates are not sold comps.

The queue matches leads against in-window yard inventory, merges repeat source
mentions, rotates checked queries, and reserves up to one tenth of a
full research batch after independent inventory candidates for matched video leads when there are enough candidates.
The app shows them under **Yard Sweep → Video leads**. Only independently
verified, compatible item-level sold listings belong in the pricing feeds.
Use `--video-input` with a local JSON array for newly found public clips, and
persist the validated rows in the sold-data feed's optional `video_leads` array
so they remain available when the donor shows up. Seed rows in
`video_leads_seed.json` illustrate the format. No inventory VINs belong in the
public evidence branch.
Use `--video-plan` for the rotating search suggestions and retain
`video_checks` rows (`url`, `checked`, `status`) to avoid repeating unrelated or
inaccessible clips. Valid results are `extracted`, `no_part_detail` and
`source_limited`. These are coverage records, not sales data.


### Reference photos on trip cards

Optional `photo_url` in `daily_sold_comps.csv` is the primary eBay image from
that exact sold listing (`https://i.ebayimg.com/images/g/.../s-l500.jpg` or
another supported size). Capture it only when the listing and part match and
the page exposes the original listing’s photo. Never reuse the photo of a
recommended item or a different listing. Leave it blank if the listing or image
is unavailable. The card links back to that listing and hides a broken image.
The image is a reference for recognition, not a photo of the car’s part in the
yard. Existing known photos are keyed by exact eBay listing ID in
`sold_photos.json`. The app does not scrape marketplaces during a trip page load.
