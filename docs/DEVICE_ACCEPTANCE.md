# Device Acceptance Runbook

Device acceptance is the only level that may be called `device-verified`. It means
the unmodified Linexa install pipeline — download, checksum, extraction, staging,
metadata, generation, terminal — installed and ran the exact artifact whose SHA-256
is recorded in the catalog.

This runbook defines what to capture. It does not claim that any run has happened.

## 0. Preconditions

- A physical ARM64 Android device (API 34 target) is listed as `device` by
  `adb devices`; `offline` or `unauthorized` is not a device.
- The APK is built from the current app tree at version `0.2.0` (or the version the
  catalog declares as `min_app_version`).
- Free storage is at least extracted size + archive size + 2 GiB.
- The catalog under test is served over HTTP(S) from a host the device can reach.
  Because `LrsCatalogConfig.CATALOG_URL` is intentionally empty until publication,
  device acceptance uses a **test build** that sets that constant to the local
  catalog URL. The install pipeline itself is unchanged; the catalog is the only
  variable. A test build is not a release artifact and must be labeled as such.

## 1. Serve the local release

From the repository root:

```sh
python3 -m http.server 8080 --directory dist
```

Build the test catalog by replacing every `example.invalid/.../releases/download/<id>`
prefix with `http://<host>:8080/<id>` and setting `draft: false`. Keep a copy of the
exact catalog bytes used; its SHA-256 goes in the evidence.

On the device, `adb reverse tcp:8080 tcp:8080` lets the app use
`http://127.0.0.1:8080/...` without exposing the host to the network.

## 2. Install (per distribution)

For each of Debian 12 and Debian 13:

1. Fresh app data (`adb shell pm clear com.fem.linexa`) so no cached archive or
   catalog can mask a defect.
2. Open **Download a Distribution**, select the distro, and install normally.
3. Record the state transitions and any prompt (for example, reuse of a downloaded
   archive must not appear on a clean install).
4. Do not use `adb push`, a manual extraction, or a second installer. Any of those
   invalidates the acceptance claim.

Evidence to capture:

- screenshot of the distro picker showing the catalog entry,
- screenshot/log of checksum verification and extraction,
- the app's reported artifact SHA-256 (must equal the catalog digest),
- logcat from `DownloadService`, `RootFsArchiveDownloader`, `StagedRootFsInstaller`,
  and the generation step,
- the workspace id and its on-disk path.

## 3. Verify inside the installed workspace

Run inside the app's terminal, or capture the same commands through the app's
terminal session. Save the full transcript.

| Check | Command | Expected |
|---|---|---|
| Architecture | `uname -m` | `aarch64` |
| Distro identity | `. /etc/os-release; echo "$ID $VERSION_ID"` | `debian 12` / `debian 13` |
| Package DB arch | `dpkg --print-architecture` | `arm64` |
| Shell | `echo $SHELL; /bin/sh -c 'echo shell-ok'` | a shell path and `shell-ok` |
| DNS | `getent hosts deb.debian.org` | at least one address |
| HTTPS | `curl -fsSI https://deb.debian.org/debian/ \| head -1` | `HTTP/... 200` or `3xx` |
| Package refresh | `apt-get update` | exit 0, no signature error |
| Package install | `apt-get install -y --no-install-recommends ca-certificates` | exit 0 |
| Package upgrade | `apt-get upgrade -y` (or a package with an update available) | exit 0 |
| Workspace access | create a file under `$HOME`, list it, read it | round-trip works |
| Persistence | close the workspace, reopen, re-read the file | content unchanged |
| Stop/restart | stop the workspace, start it again | shell starts, file still present |
| Recovery | kill the app process, reopen the workspace | workspace listed and usable |
| No init assumption | `ps -p 1 -o comm=` | app-owned process, not a systemd requirement |

Also record:

- `dpkg --audit` is empty and `apt-get check` exits 0,
- `/etc/passwd` contains the app-created `linexa` account, not one baked into the
  image,
- no host path (`/data/data/com.termux`, `/data/user/0`) is visible from the guest,
- `find / -xdev -name '.l2s.*'` finds nothing.

## 4. Record the result

Create `build/<artifact-id>/evidence/device/` containing:

```text
device-acceptance.md      # device model, Android version, app version, artifact SHA-256
picker.png                # catalog entry visible
install.log               # state transitions and verification
terminal.txt              # the command transcript from section 3
logcat.txt                # filtered app logs for the install and first start
```

`device-acceptance.md` must state, per distribution:

- artifact id and SHA-256,
- device model, Android release, ABI,
- app version and catalog URL used,
- pass/fail for every row in section 3,
- exact failure text for anything that did not pass.

Only after this file exists may `docs/audit/2026-12-10-build-evidence.md` and the
catalog entry be upgraded to `device-verified`. Until then the highest honest level
is `linexa-compatible`.

## 5. Failure handling

A failed step is evidence, not a reason to relax a check. Record it, keep the
artifact in `draft`, and fix the cause. Do not:

- bypass checksum verification,
- use a second installer or manual extraction,
- mark `device-verified` from a host PRoot run,
- delete failing evidence.
