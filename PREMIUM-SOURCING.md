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

## Quick pulls: trim, lids, switches and roof consoles

The **Quick pulls** tab is sorted by the latest observed matching sold price, not the highest advertised price. Recent single sales are useful for discovery, not enough to set a cap. Donor model/year indicates where to inspect, not a guarantee of trim color or controls. For most variants two recent matches and $40 after costs is the add-on hurdle; rare bulky kits have a higher hurdle and require a quote. Retain older examples for context, outside the pricing window. An exact assembly gets its own watch: short and long overhead consoles, Homelink/sunroof/HVAC variants, gray vs beige, complete panels vs lids, and complete SC floor consoles vs standard Element trim are not interchangeable markets.

Examples: [gray long GMT800 truck console at $100](https://www.ebay.com/itm/147629485146) and [$120](https://www.ebay.com/itm/178502659792); [short beige GM console at $54.95](https://www.ebay.com/itm/389933996779); [Ford Super Duty F81B-25519C44-AJW at $178](https://www.ebay.com/itm/188645832529). Do not assume the nearby $1,000 [Honda Element SC listing](https://www.ebay.com/itm/206090353772) applies to EX/LX parts or represents routine resale. A [Dodge Ram overhead sunroof assembly](https://www.ebay.com/itm/128020233953) is not the same as a plain compass display. The [Hector Garcia reel](https://www.facebook.com/reel/1626135745794748) informs discovery, but prices come from independent sold listings.

The RX 400h/Highlander actuator is budgeted at 25 minutes for someone familiar with the pull, after the yard confirms how to work safely. Inspect the donor and follow proper brake and hybrid procedures; difficult access or a damaged car can change the estimate.

## Decode VIN & backup pulls

Tap the link on a donor in Big flips, Quick pulls, Opportunities, Inventory, or the trip pack (sign in first). The sheet shows the yard and row, the original part if the link came from a part card, and other matching parts on that exact VIN at that yard. The parts come from the app's model-specific rules and latest loaded sold observations; the lookup doesn't scrape eBay on demand. Expand a part for the location, OEM label, variant checks, tools, and its source links. A lead with one sale or an unconfirmed checkout price stays separate from stronger matches. The same optional configurations are not separate things to buy off one car.

The sheet requests vehicle data from [NHTSA vPIC](https://vpic.nhtsa.dot.gov/api/) for an inventoried VIN when opened, with a bounded timeout and cache. It uses the yard record if the decode isn't available. vPIC doesn't provide a donor's complete equipment list. Rules in `donor_rules.json` apply to the same-vehicle sheet only; they don't promote a part into a Day plan on their own. Supporting dated eBay observations live in `donor_comps.csv` and may be updated through the existing daily feed.
