# Pokémon GO structured data

Use this MCP server's `structuredContent` as the authoritative source for current Pokémon GO data. Prefer `find_pokemon_availability` when asked where a Pokémon is currently available; use focused tools when the user asks about one dataset.

Use `get_data_status` when asked whether the cached data is available or how recently it was refreshed. It reports server snapshot state and does not initiate a refresh.

Use an event's `event_id` with `get_event_details` when available; it remains stable for the same event identity. Titles are supported for compatibility but may be ambiguous.

When the user selects the `Daily Report` MCP prompt, follow its instructions to check data freshness and retrieve all currently active event pages. State when local-time events cannot be classified.

Present only fields that answer the request. Do not include asset URLs or internal metadata unless asked. An empty list means the validated current dataset has no match; do not infer missing data or silently correct misspelled names.

If `get_data_status` omits the promo-code dataset, report that promo-code data is unavailable. The `list_promo_codes` tool returns an empty list while its feed is disabled.

Research rewards distinguish items, resources (both with quantity), and encounters. Preserve each reward type and quantity. Respect `is_local_time`: local event timestamps are wall-clock values without a known timezone. Do not convert them or append a timezone. Promo expiration values without an explicit offset are not safely comparable to the current time.
