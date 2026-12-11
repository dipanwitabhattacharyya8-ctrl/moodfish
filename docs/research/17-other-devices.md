# 17. Using a PC-hosted Moodfish app from a phone or tablet (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Recommend for the owner's own phone: **Tailscale + `tailscale serve`**. The app stays bound to 127.0.0.1; Tailscale forwards one port to devices signed in to the owner's tailnet only, over WireGuard with an HTTPS certificate. No router ports, works on and off the home Wi-Fi. Effort S (setup about 1 hour, no app code). Free for personal use.
2. Catch before (1): traffic forwarded by Serve, like the private site's cloudflared tunnel, reaches the app from 127.0.0.1. Any check that treats "from localhost" as "the host" would let tailnet devices act as host. Forward only a visitor port, never the port with host controls (Online listens on 127.0.0.1:8765 and 8766 per HANDOFF.md; which one holds host controls is not recorded here). Effort S to verify.
3. Recommend for "just look at the PC from the sofa": **Chrome Remote Desktop** (any Windows edition per Google, encrypted, PIN, phone app) or **Moonlight + Sunshine** on the same Wi-Fi (PIN pairing, smoother). Zero code. Windows' own Remote Desktop needs Windows Pro or Enterprise as the host.
4. Plain **same-Wi-Fi web page** (bind to the LAN address) is the simplest code change but conflicts with the Online site's "127.0.0.1 only" rule, sends the secret key in clear HTTP over Wi-Fi, and blocks the phone camera (browsers allow it only on HTTPS or localhost). Only for Next Move, opt-in, with a key and a firewall rule limited to the Private profile and local subnet. Effort S. Rank below (1).
5. The **private site** (secret link through the tunnel) already works from any phone browser (tests include `test_phone_browser.py`), but anyone with the link reaches it from the internet and host controls stay PC-only by design. Fine for friends; not needed for the owner if (1) is set up.
6. Never: router port forwarding, UPnP (Sunshine can open router ports by UPnP; keep it off), or a Windows firewall rule open to the Public profile.
7. Decision needed: which apps should be reachable from the owner's phone (Next Move only, or Play and the host page too) and whether a tailnet visitor may ever use host controls.

## Today (from the repo)
- Online: `server.py --light` listens on `127.0.0.1:8765,8766` only; friends reach it through `cloudflared` with a new random key per start (BUILD_BRIEF N1; HANDOFF.md, 11 Dec 2026). Full power can be started only from the PC; the site sends no evaluation or best move.
- Next Move and Play run on the PC (`X:\Moodfish\next-move`, `X:\Moodfish\play`); whether they are browser pages or windows is not recorded in the repo.

## Options compared
| # | Approach | Who can reach it | Encryption | Phone setup | Code change | Main risk | Effort |
|---|---|---|---|---|---|---|---|
| 1 | Tailscale Serve to one 127.0.0.1 port | Devices signed in to the owner's tailnet | End-to-end WireGuard; HTTPS cert for the tailnet name | Tailscale app, sign in | None (maybe read `Tailscale-User-*` headers) | Proxied requests look local (see summary 2); a lost, signed-in phone keeps access until removed from the tailnet | S |
| 2 | Chrome Remote Desktop | Whoever has the Google account and PIN | "Fully encrypted" (Google) | CRD app | None | Full control of the PC, not just chess | S |
| 3 | Moonlight + Sunshine (same Wi-Fi) | Paired devices (PIN) | Not checked here | Moonlight app | None | Full control of the PC; UPnP must stay off | S |
| 4 | Windows Remote Desktop | Windows user account | Not checked here | RD app | None | Host must be Pro/Enterprise; Home can't host | S if Pro |
| 5 | LAN web page (bind to 192.168.x.x) | Anyone on the same Wi-Fi who has the key | None unless self-signed HTTPS (browser warnings) | Browser | Bind address, key, firewall rule | Breaks "127.0.0.1 only"; key readable on the Wi-Fi; camera and some APIs blocked on plain HTTP | S |
| 6 | Private site link (cloudflared) | Anyone on the internet with the link | TLS to Cloudflare's edge, which decrypts and can inspect | Browser | None | Link leak = access; Cloudflare sees traffic | none (exists) |

## Security notes behind the ranking
- **Tailscale vs Cloudflare:** Cloudflare's edge "terminates TLS connections and can inspect traffic"; Tailscale traffic is end-to-end encrypted between devices; Cloudflare Access is free up to 50 users, Tailscale free for personal use (Tailscale comparison page, © 2026). Tailscale needs its app on each device; a Cloudflare-published page needs only a browser, which is why it suits friends and (1) suits the owner.
- **Serve vs Funnel:** Serve shares only within the tailnet; Funnel would publish to the internet (Tailscale Serve docs, validated 20 Jan 2026). Use Serve only. On Windows, forwarding a port needs no admin rights.
- **Windows network profile:** Microsoft recommends Public for most networks; Private makes the PC discoverable and should be used only on trusted networks. Allowing an app is safer than opening a port, and allowed apps or ports should be removed when no longer needed (Microsoft support pages, read 11 Dec 2026). For option 5, a rule for the app, Private profile only, remote address = local subnet.
- **Browser features on a LAN address:** plain `http://192.168.x.x` is not a secure context, so `getUserMedia` (camera, microphone) is unavailable there (MDN, modified 30 Nov 2025). Tailscale Serve's HTTPS name avoids this, which matters if 16's camera or browser-voice ideas are ever built.
- **Remote desktop vs a web page:** remote desktop gives the phone the whole PC (files, accounts, Full power). It is the least code and the largest exposure if the account or PIN leaks; turn it off when not in use.

## Agent-runnable checks (if (1) is adopted)
1. Keep app bind addresses at 127.0.0.1 (`netstat -ano | findstr LISTENING` shows no 0.0.0.0 or LAN address for the app ports).
2. `tailscale serve status` lists only the visitor port; `tailscale funnel status` shows nothing.
3. From a second tailnet device: the visitor page loads over `https://<pc>.<tailnet>.ts.net`; the host endpoints (e.g. `/api/host/...`) return 403 or are unreachable.
4. From a device not in the tailnet on the same Wi-Fi: no response on the app ports.

## Gaps / unknowns
- How Online decides "host" (separate port, loopback address or key) is not in the repo; it decides whether (1) and (6) are safe for host controls.
- The owner's Windows edition (Home or Pro) is unknown; it only matters for option 4.

## Sources
- Tailscale, "Cloudflare Access vs. Tailscale" (© 2026, read 11 Dec 2026): https://tailscale.com/compare/cloudflare-access
- Tailscale, "Tailscale Serve" (last validated 20 Jan 2026): https://tailscale.com/kb/1312/serve
- Google, "Access another computer with Chrome Remote Desktop" (undated, read 11 Dec 2026): https://support.google.com/chrome/answer/1649523?hl=en
- Moonlight docs, "Setup Guide" wiki (undated, read 11 Dec 2026): https://github.com/moonlight-stream/moonlight-docs/wiki/Setup-Guide
- Microsoft Learn, "Remote Desktop clients: supported configuration" (updated 13 Mar 2025): https://learn.microsoft.com/en-us/windows-server/remote/remote-desktop-services/clients/remote-desktop-supported-config
- Microsoft Support, "Make a Wi-Fi network public or private in Windows" (undated, read 11 Dec 2026): https://support.microsoft.com/en-us/kb/4043043
- Microsoft Support, "Risks of allowing apps through Windows Firewall" (undated, read 11 Dec 2026): https://support.microsoft.com/en-US/Windows/Security/Firewall/risks-of-allowing-apps-through-windows-firewall
- MDN, `MediaDevices.getUserMedia()`, modified 30 Nov 2025: https://developer.mozilla.org/en-US/docs/Web/API/navigator/mediaDevices.getUserMedia
- Repo: BUILD_BRIEF.md Addendum N1 (1 Dec 2026); HANDOFF.md (11 Dec 2026).
