# HAL briefing and phone dashboard

Curated source snapshot of the daily briefing generator and static dashboard. Live source is currently `/root/hermes-workspace/scripts` and `/root/hermes-workspace/dashboard/site`; this repository is not wired into the active timer. Generated daily briefings, dashboard JSON/history, provider credentials, sessions and delivery settings are deliberately excluded. Do not deploy by replacing live paths without comparing and testing.

The scripts assume host-specific Hermes tooling, a configured model/web backend, the dashboard's generated JSON files, and timer/delivery setup. Transfer those separately as appropriate. This is source control, not a backup of briefing history or the running server.
