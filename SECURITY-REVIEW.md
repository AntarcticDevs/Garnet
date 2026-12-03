# Security and implementation review

## Scope and method

This review covers the reported concerns in the Python `discord.py` and Java/JDA implementations. The findings below include the focused fixes made after the initial review. Validation was performed with the repository's Python tests/compilation and Java Maven test suite; no live Discord server or production configuration was tested.

## Security and abuse findings

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🟠 HIGH | [Python/cogs/embeds.py](Python/cogs/embeds.py#L50-L57) | 50-57 | **Fixed:** `/embed send` now requires Manage Server. Java already had the corresponding permission gate. | 10/10 |
| 2 | 🟠 HIGH | [Python/cogs/reaction_roles.py](Python/cogs/reaction_roles.py#L18-L39); [Python/cogs/role_panels.py](Python/cogs/role_panels.py#L19-L39) | reaction roles 18-39; role panels 19-39 | **Fixed:** role configuration requires Manage Roles (except the guild owner), rejects `@everyone` and managed roles, and checks both actor and bot hierarchy. The Java reaction-role and role-panel paths now apply equivalent authorization/hierarchy checks. | 9/10 |
| 3 | 🟡 MEDIUM | [Python/cogs/embeds.py](Python/cogs/embeds.py#L138-L375); [Java/src/main/java/commands/DMCommand.java](Java/src/main/java/commands/DMCommand.java#L39-L208); [Java/src/main/java/commands/DMsAnnouncement.java](Java/src/main/java/commands/DMsAnnouncement.java#L41-L300) | Python 138-375; Java 39-300 | **Fixed:** members manage per-server opt-in themselves; `/dm` and announcements only target opted-in members. Announcements require an invoker-only confirmation, run outside the interaction response window, and write content-free delivery audit records in both implementations. | 9/10 |
| 4 | 🟡 MEDIUM | [Python/cogs/activity.py](Python/cogs/activity.py#L25-L35); [Java/commands/Activity.java](Java/src/main/java/commands/Activity.java) | Python 25-35 | **Fixed:** global activity changes are restricted to the bot owner in both implementations. Python custom status uses `discord.CustomActivity`. | 10/10 |
| 5 | ⚪ LOW | [Python/cogs/tickets.py](Python/cogs/tickets.py) | — | **Fixed:** ticket actions verify a ticket record and authorize its creator or configured staff; deletion is Administrator-only. Python now also supports private ticket creation, panel publishing, and transcripts. | 9/10 |

## Reported correctness and reliability issues

| Concern | Python | Java/JDA |
|---|---|---|
| Counting holds SQLite transaction across Discord awaits | **Fixed.** Database writes finish before reaction/deletion awaits; mistake resets to zero. Counting state/settings are cached, and nonnumeric messages skip the DB read. | Not found in the reviewed path; progress is saved before Discord actions. |
| `/userinfo` and `/avatar` are not loaded | **Fixed.** `information.py` loads the `userInfo` cog. | Both commands were already registered. |
| Bare `!` crashes the tag listener / unknown prefix command logging | **Fixed.** The tag listener handles an empty suffix; `Garnet.on_command_error` ignores only `CommandNotFound` and delegates other errors to discord.py's default handler. | The listener already checks for text after the prefix. |
| Auto-react matching is case-sensitive | **Fixed** by normalizing the saved keyword. | Already normalized the keyword and message content. |
| Log category toggles do nothing | **Fixed.** Python `Logging.send()` now honors disabled categories and logs moderation/ticket actions in addition to member events. | Category filtering and server/ticket logging already existed. |
| LOA ignores `min_reason`/`max_days` and can overflow SQLite | **Fixed.** Requests validate configured limits and reject values beyond SQLite's integer range. Python now supports persistent staff approval/denial, reviewer roles, ending requests, statistics, and scheduled expiry. | Request limits and staff review already exist. |
| Duplicate panel/embed names fail or have ambiguous deletes | **Fixed in Python command paths.** Panel creation reports duplicate names; embed names are rejected on duplicate and deletion removes one match. No schema migration was made, so pre-existing duplicate embed rows may remain. | Java role-panel creation checks for duplicates. |
| `/rules select` can erase existing rules on invalid names | **Fixed** by validating requested names before replacing the current selection. | Already validates before replacing. |
| User-info role fields exceed Discord's embed limit | **Fixed** with bounded role-list output in Python and Java. | **Fixed** with bounded role-list output in Java. |
| Invalid color config breaks `/info` and `/userinfo` | **Fixed.** Python falls back to the default embed color; Java parses hex colors correctly in user-info/avatar commands. | **Fixed** for user-info/avatar color parsing. |
| Kick DM says the member was kicked before the action succeeds | **Fixed.** Python sends the notification only after a successful kick/ban. | Already sent only after success. |
| Custom Status uses the wrong activity type | **Fixed** in Python using `discord.CustomActivity`. | Java already uses its custom-status activity API. |

## Advertised features

Python help now documents ticket panel publishing and transcripts, interactive role panels, LOA review/end/statistics, tag editing and saved-embed tags. `/welcomer setembed` and `/embed edit` remain unavailable and are not advertised. The Java/JDA implementations remain the behavioral reference; the Python feature paths have been validated by compilation, imports, and unit tests, but not against a live Discord server.

## Performance, packaging, and configuration

- Python tags cache prefixes, counting caches settings/state, and auto-react rules are cached rather than queried synchronously from SQLite on every message.
- `Python/build_zipapp.py` builds `Python/main.pyz` excluding tests, `__pycache__`, and bytecode. The rebuilt archive was verified to contain none of those entries.
- Python and Java accept `GARNET_TOKEN` as an environment-variable override.
- Both implementations persist per-server DM consent and content-free delivery audit records in SQLite.
- Python config and database paths still resolve relative to the process working directory. This was left unchanged because moving them could orphan existing deployment data.
- Python's dead `botName is None` branch and import-time class-body print were removed. Command tree sync still occurs at startup.
- The Java/Python port relationship is an inference from repository evidence, not a defect finding.

## Validation

- `py -3.15 -m compileall -q .`
- `py -3.15 -m unittest discover -s tests -v` — 11 tests passed.
- `mvn test -q` — passed.
- Built `Python/main.pyz` and verified there were no `tests/`, `__pycache__`, or `.pyc` entries.
