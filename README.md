# orberad-limits

<img src="docs/orberad.svg" align="right" width="72" alt="The logo of Orberad">

See how much of the usage windows of your coding harnesses is left, and what each agent used. A plugin of
[Orberad](https://github.com/Vasissualiyp/orberad).

![The Limits page: a ring gauge and bars per tool, and the usage table](docs/screenshots/limits.png)

## What it does

- A page "Limits" with a ring gauge and bars per tool, and small gauges at the foot of the icon rail.
- A banner in a chat whose harness is near its limit or out of it.
- Cost, tokens, working time and turns per agent, group, host, project or kind, kept after the agent is
  gone.
- `orberad limits` in the terminal, and a tool `limits_show` for agents.
- With other machines, the freshest numbers of each tool win and say `via <machine>`.

Where the numbers come from:

- **Claude Code**: a status line recorder keeps the 5-hour and 7-day windows and the session's cost that
  Claude Code reports. Your own status line keeps showing.
- **Codex**: the rate limits its rollout files hold. No setup.
- **opencode**: the usage endpoint of your subscription, only when you switch it on and name a key.

<img src="docs/screenshots/phone.png" width="300" alt="The Limits page on a phone">

## What you need

- Orberad, interface 1.13 or newer (below 2). No other plugin.
- `sh`, for the recorder's command and your own status line command.
- For opencode: a key of your subscription in a file or an environment variable.
- For other machines: this plugin installed there too (a machine without it is left out).

## Install

1. Install [Orberad](https://github.com/Vasissualiyp/orberad) and check it with `orberad doctor`.
2. Add the plugin. It shows what it declares and asks before it installs:

   ```
   orberad plugin add https://github.com/Vasissualiyp/orberad-limits
   ```

3. No setting is needed. If the web server runs, `orberad web restart`.
4. For Claude Code sessions you start yourself, add the recorder. Agents that `orberad` starts have it
   already (unless their project sets a status line of its own).

   ```
   orberad limits statusline install
   ```

   It shows the change to your Claude Code user settings and asks. It writes only the `statusLine` entry,
   remembers yours and runs it. Agents cannot run it.

5. See that it works: after an agent answered once, `orberad limits` shows its windows, and the page "Limits"
   the same.

**From a checkout** instead of step 2:

```toml
[plugins]
paths = ["~/src/orberad-limits"]
```

**Update, switch off, remove** (restart the web server after each). Take the status line out before you
remove the plugin:

```
orberad plugin update limits
orberad plugin disable limits     # back on: orberad plugin enable limits
orberad limits statusline uninstall
orberad plugin remove limits      # --purge also deletes its state and settings
```

## Use it

```
orberad limits [--local] [--json]
orberad limits usage [--since 7d] [--by agent|group|host|project|kind] [--local] [--json]
orberad limits statusline install|uninstall [--yes]
orberad limits statusline status|record
```

`--since` takes a number with `m`, `h`, `d` or `w` (default `7d`). `--yes` writes without asking. `record` is what
Claude Code runs for its status line.

![orberad limits and orberad limits usage in the terminal](docs/screenshots/terminal.png)

## Settings

`[plugins.limits]` in `config.toml`. "web" means the Settings page can change it too; "file" means only the config
file can, because it names a command, file, address or key.

| Key                 | Default                  | Changed by | Meaning                                                                     |
| ------------------- | ------------------------ | ---------- | --------------------------------------------------------------------------- |
| `statusline_inject` | `true`                   | web        | add the recorder to Claude Code agents that Orberad starts                  |
| `statusline_chain`  | `""`                     | file       | command whose output is the status line (empty: your own)                   |
| `claude_settings`   | `""`                     | file       | Claude Code user settings file (empty: `$CLAUDE_CONFIG_DIR` or `~/.claude`) |
| `codex_home`        | `""`                     | file       | Codex home (empty: `$CODEX_HOME` or `~/.codex`)                             |
| `stale_s`           | `1800`                   | web        | seconds after which numbers count as old                                    |
| `warn_at`           | `90`                     | web        | percent from which the chat warns and the gauge turns red                   |
| `fleet`             | `true`                   | web        | ask your other machines too                                                 |
| `fleet_poll_s`      | `60`                     | web        | seconds between asking them                                                 |
| `usage_keep_days`   | `90`                     | web        | days the usage of an agent is kept                                          |
| `opencode_enabled`  | `false`                  | file       | ask the opencode usage endpoint                                             |
| `opencode_url`      | the endpoint of opencode | file       | must be https, or http on this machine                                      |
| `opencode_key_file` | `""`                     | file       | file that holds the key                                                     |
| `opencode_key_env`  | `""`                     | file       | environment variable that holds the key                                     |
| `opencode_ttl_s`    | `120`                    | web        | seconds between asking the endpoint                                         |

## Privacy and security

- Kept, under the plugin's state directory: percentages, reset times, cost, token counts, turns, and per agent its
  name, kind, project and machine. No prompts or replies. Also kept there, and not shown by the web or sent to other
  machines: session ids (to count cost), the path of each transcript that was counted, and after `statusline install`
  your previous status line entry and the path of the settings file.
- Read: Codex rollouts and agents' transcripts (numbers only), your Claude Code user settings, and the `.claude`
  settings of a new agent's directory (to leave a project's own status line alone).
- The home is the one `HOME` names. Without `HOME` no settings of yours are looked for in a home; without `ORBERAD_HOME` too
  the status line is a short one of the plugin's own, and nothing is kept.
- Written outside its state directory: your Claude Code user settings, only by `statusline install` and `uninstall`.
- Network: nothing, unless `opencode_enabled` (one GET with your key, no redirects) and your own machines over the
  base's ssh transport. The key is never stored, logged or shown.
- The web routes are read only and open to the viewer role. In the usage table a viewer sees short ids in place of the
  names of agents.

## Limits and what is not verified

- Tested with made-up status lines, rollout files and a stand-in usage endpoint. No real subscription,
  key or harness was used. The shapes these tools report may differ in other versions.

## For other plugins

The service `limits.windows` and the node operations: [docs/for-plugins.md](docs/for-plugins.md).

## Development

```
PYTHON=/path/to/python JS_TOOLS=/path/with/node_modules scripts/check fast   # lint, unit, JavaScript
scripts/check e2e        # browser tests; pictures land in test-results/shots/
scripts/check full
orberad plugin check .
```

`PYTHON` must have Orberad and its development packages; `JS_TOOLS` provides prettier and eslint. The tests use
temporary homes and stand-ins: no real harness, key or service.

## Licence

AGPL-3.0-or-later. See [LICENSE](LICENSE).
