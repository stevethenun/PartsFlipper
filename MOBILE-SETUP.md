# Used Parts Flipper v1.1 — iPhone setup

This is an installable web app (PWA), not an App Store IPA. A private computer or server runs the Python scanner. The iPhone runs the interface. No public hosting or port forwarding is required when using Tailscale Serve.

## Install on your Windows host

1. Extract the ZIP. Install Python 3.10+ if necessary. If upgrading an existing installation, stop the old process and back up its `data/state.json`; copy that file into this version's `data` folder before starting it. Do not run both versions on the same port.
2. Run `Start-Flipper.bat`, and confirm `http://127.0.0.1:8765` loads. Set Windows to keep the host awake. The included README describes scheduled startup. Enable monitoring only after checking the source permissions. Review sold-data provider restrictions in the README.
3. Install Tailscale from https://tailscale.com/download on the host and iPhone, then sign in to the same private tailnet. Limit tailnet access to devices/users you trust: this single-user application has no independent login or authorization.
4. Open an Administrator PowerShell and run:

   ```powershell
   tailscale serve --bg 8765
   ```

   Follow any HTTPS enablement prompts, then copy the private HTTPS URL printed by the command. `tailscale serve status` shows it later. Do not use Funnel, public port forwarding, or expose the Python server publicly. See https://tailscale.com/docs/reference/tailscale-cli/serve.
5. On the iPhone, connect Tailscale, open that HTTPS URL in Safari, tap Share, select Add to Home Screen, turn on Open as Web App if offered, then tap Add. Launch the new home-screen icon and wait for the first successful sync. Apple guide: https://support.apple.com/guide/iphone/iphea86e5236/ios.
6. Before leaving, open the app online to refresh. Check the last successful inventory scan in Monitor. In Day plan, choose a route and export the HTML trip pack or CSV. On compatible devices the system share sheet opens; otherwise a file downloads. Save or share the export from there. The app caches the last successful dashboard snapshot and its shell for offline viewing; tool checkboxes remain local, while changes requiring the server (purchase statuses, ledger, settings, comps, scans) require a connection. Offline data is explicitly marked. iOS can evict cached data, so keep a separate exported trip pack.

## Hosting and limits

The host must be awake and connected for live scans. A hosted private server can replace the home computer, but deployment and costs are separate. No eBay sold feed is supplied; automatic sold-price ingestion still requires an authorized data provider. The inventory source is a third-party aggregator, and monitoring depends on permissions and compatible markup. Route travel times are configurable estimates, not live traffic. The initial inventory is a partial sample. See README.md for scanner and data details. For no computer at all, a deployed cloud backend is required; the ZIP alone cannot be installed on iOS.

To stop access, use `tailscale serve --https=443 off` (if you used the default HTTPS port); see the CLI documentation for other configurations. Stop the Python process to stop scanning.
