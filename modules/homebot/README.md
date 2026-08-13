# HomeBot InfoHub module

Reads the local HomeBot SQLite database and reports a full household snapshot (calendar, buy/wishlist, meals, budget, money, Google sync). **No API token.**

```json
{
  "database_path": "/opt/homebot/app/homebot.db",
  "stale_buy_days": 14
}
```

Env: `HOMEBOT_DATABASE_PATH`.
