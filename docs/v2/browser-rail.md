# Start and stop Decision Studio

Open a terminal in your Library folder and use the launcher for your platform:

- macOS: double-click `Launch Decision Studio.command`, or run
  `sh "Launch Decision Studio.sh"` in a terminal.
- Windows: run `Launch Decision Studio.cmd`. It checks `py -3`, then falls
  back to `python` when a compatible Python is available.
- Linux/POSIX: run `sh "Launch Decision Studio.sh"`.

Each launcher checks the existing Library layout, then runs
`scripts/librarian_rail.py` in the foreground. Nothing is installed. Core
Studio needs Python 3.8 or later; verified software updates need CPython
3.9.2–3.14. The POSIX launcher prefers a newer installed Python, and an explicit
`LLM_WIKI_PYTHON` executable can select your existing interpreter.

Keep the terminal open while reviewing. The server prints a local URL after
it binds the listener. Open that exact URL in your browser; a vague “started”
message before a URL is not a readiness result. Press Control-C in the terminal
to stop. Closing a browser tab leaves the server running. Review decisions and
drafts belong to the Library, so stopping the server does not erase them.

For a terminal-only or SSH session, prevent an automatic browser open and let
the server choose an unused local port:

```bash
sh "Launch Decision Studio.sh" --no-open --port 0
```

The same arguments can be appended to the Windows launcher. The default
listener is loopback on the machine running the command. When it runs in a
container or through SSH, your browser needs a connection to that machine's
loopback listener; the printed URL is not an externally published website.
Use your existing local SSH/container connection rather than guessing that a
remote port is reachable. Inspect the terminal error and exact command if no
URL appears. A port conflict can use `--port 0` or an explicitly chosen unused
port. Do not disable Gatekeeper or install Python packages to diagnose a
missing listener. If macOS blocks double-clicking the downloaded `.command`,
the explicit terminal invocation above reaches the same existing entrypoint.

If a required folder moved, the launcher stops before starting the server.
Read the layout result and preview its explicit canonical repair; the
launcher never silently moves or merges your files.

Container and SSH connections need their own working loopback route. A configured profile, printed URL or successful launcher check does not establish model/backend access. Keep security controls enabled and use the reported diagnostic if a prerequisite fails.

## Keep Windows launch errors visible

Open Command Prompt in the Library folder and run `call "Launch Decision Studio.cmd"`. If startup exits before the browser opens, the prompt stays visible. Copy only its short error, excluding any local authorization URL and full environment or source output. In Studio, use **Expansions → Setup diagnostic → Copy setup diagnostic** for the bounded prerequisite, install, health and recovery report. See [[librarian-setup|Setup and diagnostic-copy guidance]].
