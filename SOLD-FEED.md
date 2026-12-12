# Researched sold-price feed (`market_sales.csv`)

The app reads `market_sales.csv` from the `sold-data` branch about once an hour
(`raw.githubusercontent.com`; the app itself never contacts eBay). Each row is one sold
eBay listing. A missing or unreadable file keeps the last good copy.

| Column | Required | Meaning |
|---|---|---|
| `part_number` | this, or the four below | Exact OEM number printed on the part, e.g. `44510-48060` |
| `make`, `model`, `year`, `part_type` | this, or `part_number` | A vehicle the sale fits, and a `master_parts.json` id such as `overhead-console` |
| `sold_date` | yes | `YYYY-MM-DD` the listing sold |
| `price` | yes | Final item price in US dollars, shipping excluded |
| `status` | yes | `displayed` (the sold price eBay shows) or `confirmed` (the actual accepted price) |
| `url` | yes | `https://www.ebay.com/itm/<item number>` for that sold listing |
| `title`, `condition`, `notes` | no | Shown with the sale |

## How a row is used

- **`part_number`** feeds that exact OEM family. It counts like any other sale: tiers,
  "If confirmed" and verified totals.
- **`make` + `model` + `year` + `part_type`** feeds the model-generation ballpark for that
  part type (generations come from `model_generations.tsv`). It shows as "Ballpark sold
  median", ranks cars, and never counts toward verified totals.
- A row with both feeds both.

## Rows that are skipped

- Anything that isn't a US `www.ebay.com/itm/` listing (search pages, other eBay sites)
- Sold dates in the future or more than 365 days old
- `offer_unknown` or other statuses, prices of 0, unknown `part_type` without a part number
- The same listing twice for the same part (counted once); at most 60 recent sales per part

Never record asking prices, active listings, or a Best Offer whose accepted price isn't shown.
