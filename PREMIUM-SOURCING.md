# Big flips: evidence before a junkyard trip

Open **Big flips** under either Twin Cities or Memphis. **Inspect first** is intentionally stricter than the general opportunities list:

- Three distinct recent used-unit sold prices on matching part numbers, not eBay asks, hidden accepted offers, new/remanufactured units, service listings, or incompatible options. The default history window is 90 days.
- A fresh yard listing (within 36 hours of a successful scan), matching donor model/year or documented VIN pattern, and a modeled local checkout price. A donor does not confirm the part is installed, undamaged, or tested.
- At least $150 modeled net per unit, or the trip's higher minimum, after tax, shipping/packing, marketplace fees and a return/defect reserve, before travel. The checkout ceiling includes tax and is a ceiling, not a recommended bid.
- The model uses the lower quartile of qualifying sold prices, discounted further for public displayed-only evidence. A paid/settled price is not inferred from public eBay display prices. A low estimate is not a guarantee that an untested unit will sell.

## First case: RX 400h / Highlander Hybrid

**44510-48060** is the label to look for on the complete actuator. The 2006–08 RX 400h and selected 2006–07 Highlander Hybrid are donor leads, not a blanket interchange guarantee. The exact label and vehicle build still matter. Toyota's [2006 Highlander Hybrid identification guide](https://techinfo.toyota.com/techInfoPortal/staticcontent/en/techinfo/html/prelogin/docs/hlanderhv.pdf#page=5) identifies documented VIN prefixes when a yard lists the SUV simply as “Highlander.” Lexus's [actuator warranty notice](https://static.nhtsa.gov/odi/tsbs/2016/MC-10134412-9999.pdf) describes known failures for certain vehicles; it does not confirm the condition or coverage of a yard donor. Don't sell a recalled or suspect unit. Follow yard and service procedures for pressurized brakes and hybrids.

The initial public evidence includes [$375](https://www.ebay.com/itm/318850622861), [$399.92](https://www.ebay.com/itm/188957519075), [$499](https://www.ebay.com/itm/377518654060), and [$524.99](https://www.ebay.com/itm/287370561137) displayed on sold pages and a separate Best Offer acceptance whose real price is hidden and excluded. With standard modeled settings, that means a $318.75 modeled resale, a $45.19 tax-inclusive checkout ceiling to target $150 net, and about $125 net if checkout is $70. U Pull R Parts lists [ABS Pump at $38.46 plus $3 core](https://upullrparts.com/part-pricing/), before tax and any site/category fees; ask the yard to confirm that line applies to the complete item. This is not the same as the early GX 470/4Runner booster/master cylinder/ABS assembly, which needs its own price and evidence.

## Inventory and research maintenance

Inventory providers sometimes repeat the same donor at a page boundary. Identical rows are now deduplicated, conflicting rows withheld, and incomplete/duplicated pages still rejected. A dated research donor can appear on the watchlist but does not qualify for a route until the tracked inventory is refreshed. Sites that list vehicles do not inventory individual parts.

Sales research is updated through the existing morning task and imported from **sold-data**. Add an exact donor/part rule in `premium_rules.json` and keep observations in the normalized CSV. On-screen sold searches are for cross-checking; the app does not scrape eBay directly. Use [eBay Product Research](https://www.ebay.com/help/selling/selling-tools/product-research?id=4853) for actual accepted offers if you have access. The [eBay fee schedule](https://www.ebay.com/help/selling/fees/fees-sellers?id=4822) can change; adjust the model to suit the seller account.
