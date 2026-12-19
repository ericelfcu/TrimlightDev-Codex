# Optional private remote access

The dedicated Pi retains both LAN origins and the household CA. Remote access defaults to off. The remote endpoint uses Tailscale Serve over HTTPS, a protected Unix socket and an isolated Caddy gateway. A separate credential binds that gateway to the approved MagicDNS host. No new LAN port, second lighting process, router rule, Funnel or scheduler is needed.
