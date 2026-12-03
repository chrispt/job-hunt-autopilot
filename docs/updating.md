# Updating

## Where your settings live

Your profile, Notion ids, queries, screens and config are saved automatically in Claude Code's
persistent data folder for this plugin, which survives updates:
`~/.claude/plugins/data/job-search-agent-job-hunt-autopilot/` (on Windows,
`C:\Users\<you>\.claude\plugins\data\...`). Two small hooks do it: at session start your
saved files are restored into the plugin folder, and when a turn ends anything you changed is
saved. The saved files are `context/candidate-profile.md`, `context/accuracy-rules.md`,
`context/config.md`, `data/notion.json`, `data/queries.json`, `data/screens.json`,
`data/exclusions.md` and the pipeline snapshot. Uninstalling the plugin removes that folder
unless you pass `--keep-data`.

## Update commands

```
claude plugin marketplace update job-hunt-autopilot
claude plugin update job-search-agent@job-hunt-autopilot
```

Restart Claude Code. Your saved files are restored into the new version folder. If a release
changed a data file you have customized (for example `data/screens.json` in 0.2.7), the first
session after the update tells you; your copy stays in use, so read the
[changelog](../CHANGELOG.md) and merge the new defaults by hand if they matter to you.
Marketplaces added from GitHub do not auto-update by default, so nothing changes until you run
the update. The scheduled tasks live outside the plugin folder, in `~/.claude/scheduled-tasks/`,
and survive updates.

## Coming from 0.2.x

Your setup is in the old version folder, not the data folder. After updating, your first
session prints the exact command; or run it yourself, with the old folder under
`~/.claude/plugins/cache/job-hunt-autopilot/job-search-agent/`:

```
python <plugin folder>/scripts/userdata.py import <old version folder>
```

## Checking what is saved

```
python <plugin folder>/scripts/userdata.py status
```

The hooks need `python`, `python3` or `py` on your PATH. If saving is not happening, `status`
says the folder is not restored, and running `userdata.py apply` once by hand fixes it.
