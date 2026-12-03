# Install

This is the full install guide. The short version is in the [README](../README.md#quick-start).
The plugin is published from the repository `chrispt/job-hunt-autopilot` and installs under the
name `job-search-agent`.

## Requirements

- **A Claude account that can run Claude Code:** a paid Claude subscription or an
  Anthropic Console account. The desktop app requires the subscription. Anthropic's
  [Claude Code overview](https://code.claude.com/docs/en/overview) lists which plans include
  Claude Code today.
- **Claude Code**, in either form:
  - the **Claude desktop app** (macOS and Windows, Linux in beta). Claude Code is built in:
    sign in and open the **Code** tab. Download from the overview page above.
  - the **terminal CLI**. macOS, Linux and WSL: `curl -fsSL https://claude.ai/install.sh | bash`.
    Windows PowerShell: `irm https://claude.ai/install.ps1 | iex`.
- **The desktop app, if you want the weekday schedule to run by itself.** The three scheduled
  tasks are local desktop tasks: they run on your computer and only fire while the app is open
  and the computer is awake (turn on **Keep computer awake** in Settings if you want 8 AM
  runs). A run missed while the computer slept is made up once, when the app opens or the
  computer wakes. With the terminal CLI alone everything still works, but you start `/sweep`
  and `/apply-prep` yourself.
- **Python 3.11 or newer** (no third-party packages). The scripts need `python`, `python3` or
  `py` on your PATH.
- **A Notion workspace.** The free plan works; the plugin routes routine reads through saved
  views, which are not quota-limited.

### Connectors

This plugin does not bundle MCP servers. A plugin can only ship servers it launches itself,
and each connector below is a remote connector you connect in your own account. In the desktop
app, use **+ > Connectors** next to the prompt box in the Code tab. For terminal setups see
Anthropic's [MCP guide](https://code.claude.com/docs/en/mcp).

| Connector | Needed for | Status |
|---|---|---|
| Notion | The pipeline database. Routine reads go through saved views (quota-exempt). | Required |
| Gmail | Read-only inbox reconciliation and LinkedIn job-alert digests. | Required for status updates and digests |
| Indeed job-search connector | Discovery (`search_jobs`) and job details (`get_job_details`). | Recommended |
| Google Drive | Reading the master resume by id and recording Drive links on tailored documents. | Optional |
| Claude in Chrome extension | LinkedIn postings and ATS forms behind logins. | Recommended |

## Install the plugin

Add this repository as a plugin marketplace and install the plugin. Use whichever fits how you
run Claude Code. The terminal, the desktop app's local sessions and the VS Code extension read
the same user settings, so installing one way makes it available in all.

- **Terminal:**
  ```
  claude plugin marketplace add chrispt/job-hunt-autopilot
  claude plugin install job-search-agent@job-hunt-autopilot
  ```
- **Inside a Claude Code session:** one command adds the marketplace and starts the install
  (needs Claude Code 2.1.275 or later). Choose **Install for you (user scope)**:
  ```
  /plugin install job-search-agent --marketplace chrispt/job-hunt-autopilot
  ```
- **Desktop app:** add the marketplace once (run the first terminal command, or ask Claude in
  a Code session to run it for you), then click **+ > Plugins > Add plugin** next to the
  prompt box, pick `job-search-agent`, and choose your user account as the scope. If you
  have no terminal CLI, ask Claude in a Code session to run the two terminal commands above.
- **From a clone** (to read or change the code): `claude plugin marketplace add <path to
  your clone>`, then the same install command.

## After installing

1. Restart Claude Code, or run `/reload-plugins`. Check that it loaded: `claude plugin list`
   shows `job-search-agent@job-hunt-autopilot`, and typing `/` lists its skills.
2. Connect the connectors above.
3. Run `/setup-job-search` (it may be listed as `/job-search-agent:setup-job-search`). It
   checks connectors and Python, creates the Notion database and its saved views, writes the
   ids into `data/notion.json`, and walks you through your profile
   (`context/candidate-profile.md`), accuracy rules, search queries (`data/queries.json`),
   screens (`data/screens.json`), and the three scheduled tasks.
4. Run `/sweep` once with you watching, then `/apply-prep 1`.

## Troubleshooting

- `claude` is not found after installing the CLI: open a new terminal window.
- The marketplace will not clone: try the full URL,
  `https://github.com/chrispt/job-hunt-autopilot.git`.
- The plugin does not appear: run `/reload-plugins` and check the **Errors** tab in `/plugin`.
- Settings are not being saved between sessions: see
  [Updating](updating.md#where-your-settings-live).

Next: [Updating](updating.md), [How it works](how-it-works.md).
