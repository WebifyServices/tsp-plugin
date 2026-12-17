---
name: connect
description: Connect this computer to TSP Build in one command by running the published TSP gateway's `connect` verb with npx. It pairs the computer after your browser consent, registers the current repository and starts the gateway login item. Run only when the user starts it themselves, with /tsp:connect or from the skill list.
disable-model-invocation: true
argument-hint: "[folder]"
---

# tsp:connect

Sets up the TSP gateway on this computer so the TSP canvas can launch Claude Code,
Codex, Grok Build and Antigravity sessions here. The user runs this command; never
start it on your own initiative.

## What to run

Run exactly this one command, in the session's current working directory (the
user's repository). Add the user's folder, quoted as one literal path, only if they
gave one:

```sh
npx -y @treestructuredplanning/gateway@0.9.20 connect $ARGUMENTS
```

The version is pinned so the code that runs is the published release this plugin
was built against. Do not change the version, add flags, chain other commands, or run
it in the background: pairing waits for the user in the browser.

Before running it, tell the user in two or three sentences what it does:

- It opens their browser to approve pairing with their TSP account, unless this
  computer has a working pairing. Nothing pairs without that approval.
- It registers the folder, which must be a clone with a GitHub remote. Run outside a
  clone with no folder given, it keeps the folders already registered.
- It installs a login item (a LaunchAgent on macOS, a user systemd unit on Linux, a
  Task Scheduler logon task on Windows) that starts the gateway now and at login.

It writes the login item, state and logs, the gateway config file
(`~/.config/tsp-gateway/config.json`, or `%APPDATA%\tsp-gateway\config.json` on Windows) and one
OS credential-store entry (`com.treestructuredplanning.gateway`). It is safe to run
again: a working pairing, unchanged folder and current login item are kept.

## What never to do

- Never change the user's permission settings or allowed tools, and never pass a
  permission-bypassing flag. Let the user approve the shell command through their
  normal permission prompt.
- Never approve the browser consent, sign in, or accept a trust prompt for the user.

## After it runs

Relay the command's summary lines. If it prints remaining steps, tell the user each
one plainly, as printed: each names its folder and what to do in it, such as signing
in, or running an agent once there and accepting its trust prompt. Only they
can do that. If the command fails, show its error message. They can run it again.

To disconnect this computer, the user runs:

```sh
npx -y @treestructuredplanning/gateway@0.9.20 disconnect
```

That removes the login item, revokes the pairing and deletes the credential.
Registered folders stay. If TSP is unreachable, retry later. If the gateway reports
a local disconnect only, remove the computer from Build connections in Settings.
The full behavior is documented on the gateway's npm page,
https://www.npmjs.com/package/@treestructuredplanning/gateway.

## Background controls

`start` starts the gateway now and at login. `stop` stops the installed gateway and disables login startup
while keeping the link and folders. `run` runs it in the foreground. To upgrade, use
`npx -y @treestructuredplanning/gateway@latest update`. This installs the latest
gateway globally and restarts it, keeping the link and folders.
