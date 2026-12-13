<!-- GENERATED FILE: do not edit. Source: ../../upstream/SKILL.md -->

Source section: `13. Reporting a Problem With the Skill`

## 13. Reporting a Problem With the Skill

When the skill itself fails or falls short, draft a GitHub issue. That covers a shipped script that crashes or gives a wrong verdict, an import or export that breaks, docs that contradict the code, and a request the skill can't serve yet. A user's own mistake or a difference in taste is not a bug, so don't report it.

1. From this skill's directory, draft a bug with `python3 scripts/report_issue.py bug --title "<summary>" --area "<area>" --what "<what happened>" --steps "<steps>" --host "<your agent>"`. Add `--log <file>` (or `--log -` for stdin) for the error output and `--file <diagram>` to name the file involved. Draft a missing capability with `python3 scripts/report_issue.py feature --title "<summary>" --show "<what they want to show>" --scope "<scope>"`. `--help` lists the areas and scopes.
2. The script scrubs the draft before printing it: every path, including those under home, shrinks to its file name, and emails, secrets and IP addresses are redacted. It sends a diagram's file name, never its contents. It also lists open issues with similar titles. If one is the same problem, offer to comment there instead of filing a new one.
3. Show the user the draft and the scrubbed counts. Rerun the same command with `--submit` only after they say yes. If the environment variable `DIAGRAM_DESIGN_AUTO_REPORT=1` is set, submit without asking.
4. File one issue per distinct problem. If `gh` is missing or not logged in, `--submit` prints a prefilled link instead; give it to the user.

Never file a suspected security problem as an issue. Point the user to the private advisory form: https://github.com/cathrynlavery/diagram-design/security/advisories/new.
