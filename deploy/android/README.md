# Lenovo Tab One kiosk setup

Target device: Lenovo Tab One (8.7" / 1340×800 / Android 14).

## Network

1. Install Tailscale from Play Store / sideload.
2. Join the same tailnet as the InfoHub API VM.
3. Confirm you can open `http://<api-tailscale-name>:8080/` (or HTTPS if terminated).

## Default: Chrome PWA + tap to wake

1. Open Chrome → InfoHub URL → **Install app** / Add to Home screen.
2. Open the installed app and enroll a **kiosk** credential in Settings.
3. In **Settings → Tablet display**, leave **Tap to wake (default)**.
4. Set idle minutes (default 5). The PWA blacks out; tap anywhere to wake.
5. On Android: use a generous screen timeout (or stay awake while charging) so the OS does not lock before InfoHub’s screensaver.
6. Enable **charging protection** / optimized charging while wall-mounted.
7. Keep Wi‑Fi unrestricted so Tailscale + the PWA stay connected.

## Optional: Fully Kiosk Browser

Use this when you want boot-on-start, a locked launcher, or camera motion / proximity wake.

1. Install Fully Kiosk Browser.
2. Set the start URL to your InfoHub address.
3. Enable start on boot, kiosk mode / pin as home app, and (optional) motion detection.
4. In InfoHub **Settings → Tablet display**, choose **Fully Kiosk Browser (external)** so the in-app screensaver stays off (avoids double blackouts).
5. Same charging-protection and unrestricted Wi‑Fi tips as above.

## Display tips

- Mount landscape-first for the 1340×800 layout.
- Prefer sleeping/dimming the panel when unused; keep the device powered.
- Avoid true never-sleep backlight unless you specifically need a constantly lit board.

## Credentials

Kiosk credentials are read-mostly. Keep the admin token off the unattended tablet; use a separate browser for module toggles.
