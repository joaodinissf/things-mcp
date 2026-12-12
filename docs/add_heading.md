# add_heading (fork-only, experimental, opt-in)

`add_heading(project_id, title)` adds a heading to an **existing** Things project.

Things offers this only as the Apple Shortcuts action "Create Heading"; the URL
scheme and AppleScript cannot do it. The tool therefore runs a Shortcut from your
Shortcuts library with Apple's `shortcuts run`, then reads the result back from
Things. Without the setup below every other tool works and `add_heading` returns
an error that says what is missing.

This exists only in the `jdf` fork and needs the server to run from a checkout of
it. It is not meant for upstream: it needs a manual one-time setup, macOS may show
permission prompts, a call takes seconds, and the Shortcut lives in the user's
library.

## Parameters

- `project_id`: UUID of an existing, open project.
- `title`: title of the new heading. One non-empty line. Refused if the project
  already has a heading with that title.

## Result

JSON with a `status`:

| status | meaning |
|---|---|
| `created` | The new heading was read back from Things in that project. |
| `error` | Nothing was sent to Things, or the Shortcut refused (output starting with `ERROR`). |
| `unverified` | The Shortcut timed out, failed, or reported success but the heading was not seen. It may still appear (for example once a permission prompt is answered): check `get_headings` before retrying. |
| `wrong_project` | A heading with that title appeared, but not in the requested project. |

## One-time setup (Things 3.17+, macOS 14+)

```bash
python3 scripts/build_heading_shortcut.py /tmp/unsigned.shortcut
shortcuts sign --mode people-who-know-me --input /tmp/unsigned.shortcut --output "/tmp/Things MCP Create Heading.shortcut"
open "/tmp/Things MCP Create Heading.shortcut"
```

Click **Add Shortcut**. Then open it for editing and check that the Find step
reads "ID is Project ID" and "Type is Project". If the second row says "Choose",
pick **Project** there; a blank value makes every run fail.

On the first runs macOS may ask whether the Shortcut may share data with Things;
choose **Always Allow**, or every call prompts.

Never commit or share the signed file: its signature identifies you.

## Updating the Shortcut

Delete the old Shortcut in the Shortcuts app first, then import the new file. Do
not rely on the import dialog's **Replace** button: on macOS 27 it kept both and
named the new one "… 2", which the tool does not call. Afterwards
`shortcuts list` must show exactly one `Things MCP Create Heading`.

## Limitations

- A call usually takes a few seconds and can take up to about a minute (Shortcut
  timeout plus 10 s of read-back) when a prompt is waiting.
- Only open projects are accepted. The heading is added at the end of the project.
- Do not run the Shortcut by hand. It only accepts projects and stops on a missing
  input, but it does not reject an empty title: Shortcuts treats empty text as a
  value, so a blank heading would be created. The tool rejects empty input first.
- The Shortcut lives in your Shortcuts library (and syncs to your other devices if
  Shortcuts sync is on). Renaming or deleting it disables the tool.
- After a timeout it is unknown whether the Shortcut keeps running; hence
  `unverified` and the advice not to retry blindly.

## Settings

- `THINGS_MCP_HEADING_SHORTCUT`: Shortcut name (default `Things MCP Create Heading`).
- `THINGS_MCP_HEADING_TIMEOUT`: seconds to wait for the Shortcut (default 45).
- `THINGS_APP_PATH`: path to Things, for the version check.

## Code

- `src/things_mcp/server.py`: the `add_heading` tool (validation, read-back).
- `src/things_mcp/heading_shortcut.py`: preflight checks and `shortcuts run`.
- `scripts/build_heading_shortcut.py`: generates the unsigned Shortcut file.
- `tests/test_add_heading.py`: fully mocked tests; none touches Things or Shortcuts.
