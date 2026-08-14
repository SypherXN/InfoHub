# Lenovo Tab One kiosk setup

Target device: Lenovo Tab One (8.7" / 1340×800 / Android 14).

## Network

1. Install Tailscale from Play Store / sideload.
2. Join the same tailnet as the InfoHub API VM.
3. Open the HTTPS InfoHub URL (Tailscale Serve), e.g. `https://<api-tailscale-name>:8443/`. Chrome will not install a real standalone app over plain HTTP.

## Default: Chrome PWA + tap to wake

A normal Chrome **tab** always shows the tab strip. InfoHub has to be **installed** and launched from the home-screen icon.

1. Open Chrome on the **HTTPS** URL (`https://<api-tailscale-name>:8443/`). HTTP `:8080` will not offer a real app install.
2. Chrome menu (⋮) → **Install and create shortcut** → choose **Install** (not Create shortcut).
3. Close every Chrome tab. Open **InfoHub** from the home-screen icon (no tab bar).
4. Enroll the tablet: tap **Request enrollment**, then approve the 6-digit code from Settings on an admin device. Keep the admin token off the tablet.
5. In **Settings → Tablet display**, leave **Tap to wake (default)**.
6. Set idle minutes (default 5). The PWA blacks out; tap anywhere to wake.
7. On Android: use a generous screen timeout (or stay awake while charging) so the OS does not lock before InfoHub’s screensaver.
8. Enable **charging protection** / optimized charging while wall-mounted.
9. Keep Wi‑Fi unrestricted so Tailscale + the PWA stay connected.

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
