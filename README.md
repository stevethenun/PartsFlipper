# Parts Flipper v2.0 — iPhone cloud edition

## Deploy once; then use your phone

1. Create a new GitHub repository (public source is OK; private is preferable). Upload the **contents** of this folder to its root, including `render.yaml`. Commit the files. Do not upload a ZIP as the only file, your password, exported trip packs, or the `data/` directory.
2. Visit https://dashboard.render.com/ and sign in with GitHub. Select **New → Blueprint**, connect the repository, and review the proposed paid Starter service and 1 GB persistent disk. The service is designed for one always-on instance. Confirm pricing before creating it.
3. When prompted, enter a NEW unique password (12+ characters) for `FLIPPER_PASSWORD`; do not put it in GitHub. Enter your starting town or address privately for `FLIPPER_ORIGIN` (e.g. Cameron, Wisconsin, USA). Username defaults to `SteveTheNun`. Render supplies `RENDER_EXTERNAL_URL` automatically.
4. Apply the Blueprint. Once the service is live, open the HTTPS `onrender.com` URL shown by Render. Sign in. No home computer is needed after deployment. If the name is already in use, Render assigns another URL or asks for a different service name.
5. On iPhone, open this URL in Safari, tap Share → Add to Home Screen (enable Open as Web App if offered) → Add. Open the icon and sign in if prompted. The app uses a server-side session cookie valid up to seven days; server restarts invalidate sessions. Sign out to end the session.
6. In **Settings**, verify trip date (blank means today), budget, drive time estimates, yard hours and taxes. Enable monitoring only if you have permission for automated access; save and press **Scan now**. Check **Monitor** for the actual source health. The scheduler checks for due scans every 20 seconds, refreshing on the configured interval (six hours by default). It runs on Render even if the phone is asleep.

## Features
- Two Twin Cities yards (East Bethel / Rosemount), partial research snapshot + authorized inventory and pricing refreshes, 26 editable part rules.
- Opportunity scoring, estimated fees, return reserve, taxes, shipping, budget and profit; dated evidence clearly differentiated from estimates.
- Compares one- and two-yard route options, schedules tasks by row, aggregates tools, Google Maps links, HTML trip pack, CSV, browser Print / Save PDF, and realized profit ledger.
- Responsive PWA metadata and icons; no server needed for exported HTML itinerary. The authenticated dashboard intentionally does not persist private API responses in browser cache; an already-open page can export its last in-memory data if disconnected. Export a trip pack before losing reception. Treat downloaded exports as private.
- Persistent JSON state stored on the attached disk. It is not committed to GitHub. Back up from Monitor / Export full snapshot JSON; there is no one-click restore UI. To restore a full server backup, use the host's disk backup tools. The public code and sample research data contain no private login password.

## Data and operating limitations
- GitHub Pages is static hosting, not a server for this app. The public GitHub repository is source control; Render provides the live HTTPS URL. No `.bat` or Python install is needed on your phone.
- Render's free web services sleep and lack persistent disks. This Blueprint selects a paid service to avoid losing state and to support scheduled scans. Review the current price at https://render.com/pricing before applying. You pay Render directly.
- Inventory uses the third-party JunkyardInventory.com snapshots and official U Pull R Parts price catalog. Official inventory is linked for verification. Vehicle listing is not proof that the component is attached. The scanner checks robots.txt, does not bypass blocks, and preserves previous data on failure. The initial data is a partial December 2026 research snapshot, not a current full scan.
- eBay sold history is NOT automatically supplied by eBay. The app supports manually entered sales, normalized CSV imports, exact sold search links, and an optional authorized HTTPS CSV feed. See Sold research and Settings. Automated sold-data access needs a compatible permitted data provider; no eBay credentials are required. Feed columns: `rule_id,sold_date,price,status,url,notes`; statuses `confirmed`, `displayed`, `offer_unknown`. An optional `FLIPPER_FEED_TOKEN` environment variable is sent to the owner-configured feed URL; only use a trusted provider. Do not paste API credentials into the public repository.
- Monitoring is opt-in and may fail due to access or page format. Routes use configurable travel estimates, not live traffic optimization; use the Google Maps link for actual routing. Check hours, part numbers and condition before buying. No push notifications or App Store native app included.
- Authentication is single-owner, server-side, HTTPS-only, with random in-memory sessions, secure HttpOnly SameSite cookie, origin checks, request throttling on login, no public API or data directory. Restart or password change via redeploy invalidates all sessions. No account recovery or MFA; manage password in Render. Do not reuse a password shared in chat.

## Tests
`python -m unittest -v` (Python 3.10+). The hosting entry point is `python hosted.py`, not `app.py`. The server expects HTTPS termination and an exact public HTTPS origin. Deployment and live source access must be verified after the service is created.


### Texarkana trip

Choose **A day in Texarkana** to start from Magnolia, Arkansas. This profile
uses Pickers on the Arkansas side and UAPI on the Texas side. Inventory
comes from the public full yard listings; confirm any donor and option
before leaving. Where a source does not publish a VIN, cards show the row,
vehicle, and arrival information without presenting a VIN decode. Duplicate
indistinguishable rows are omitted rather than guessed. Both yards have
published price links. The UAPI catalog uses the non-member price and
includes sales tax; Pickers prices don't include the optional warranty.
