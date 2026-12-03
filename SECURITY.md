# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue.

- Use GitHub's private vulnerability reporting: open the **Security** tab of this repository
  and choose **Report a vulnerability**.
- If that option is not available, contact the maintainer through their
  [GitHub profile](https://github.com/chrispt).

Include what you found, how to reproduce it, and which version you tested. You should get a
reply within a few days. This is a one-person project with no bug bounty.

## Scope

The plugin runs inside your own Claude Code session and accounts. Things that matter here:
scripts that could write outside the plugin or data folders, anything that could leak the
contents of your profile, Notion ids or inbox, and any path by which the agent could submit or
send something without you.

## Never post personal data

Do not put resumes, Notion exports, email content, tokens, API keys or job-search transcripts
in a public issue, discussion or pull request. If you posted something by mistake, delete it
and rotate any credential it contained.
