# Standalone XR appliance profile

This optional package supplies an image-builder plan, a systemd login template and the session idle inhibitor. Install it only in the standalone image variant. The stock integration metapackages do not select it. Package installation leaves login activation to the image builder.

## Plan the image

Run the resolver against an extracted openKylin filesystem with its dpkg database and APT lists. It uses the target architecture and performs an offline APT simulation. It retains installed UKUI application libraries, themes, portal and keyring services, owners of GSettings schemas and icon theme indices. An APT plan that would install replacement packages or remove any protected package fails.

```sh
profiles/appliance/plan "$IMAGE_ROOT" > "$LUMEN_BUILD_ROOT/appliance-plan.json"
jq '{remove, mask_system, mask_user, start_xdg_autostart}' "$LUMEN_BUILD_ROOT/appliance-plan.json"
```

On the frozen huanghe ARM64 image, the plan removes only `lightdm` and `ukui-greeter` and protects 117 installed packages. In particular the stock screensaver package owns a GSettings schema that applications still use. Package presence and desktop autostart are independent. The XR session launches its configured child list and does not enumerate the UKUI XDG autostart directory.

The system mask list includes the installed source update timer, its updater, unattended upgrades and smartmontools. It also masks the optional PackageKit unit on images that acquire it later. Bootloader and OSTree rollback units need the selected image's boot and recovery contract before changing their activation.

For an isolated target image under construction, use the verified removal list with the image builder's target package manager. Build the masks from the same plan, selecting the system and global user managers explicitly.

```sh
: "${IMAGE_ROOT:?select the isolated target image}"
plan="$LUMEN_BUILD_ROOT/appliance-plan.json"
jq -r '.mask_system[]' "$plan" | xargs -r systemctl --root="$IMAGE_ROOT" mask
jq -r '.mask_user[]' "$plan" | xargs -r systemctl --root="$IMAGE_ROOT" --global mask
```

## Session and hardware ownership

`xr-login@ACCOUNT.service` selects the dedicated VT7 through logind. systemd opens a `login` PAM session as ACCOUNT on that VT. The session starts the ScreenSaver service on its user bus, then replaces the launcher with `xr-session desktop`. Supply ACCOUNT's owner-controlled `$XDG_CONFIG_HOME/xr/native-desktop.json` before enabling that instance. Without XDG_CONFIG_HOME the path is `$HOME/.config/xr/native-desktop.json`. The selected desktop profile must provide the ARM64 board's real OpenXR runtime, executables, the session-owned runtime directory and the readiness sockets.

The user manager can own the configured user processes. The root-owned tracking and SteamVR services in the L3.3 profile still require their existing privileged session owner. Wiring that owner to the PAM session in a finished image is an open integration gate. Enabling arbitrary systemd unit management for the login user would bypass that boundary. The image builder can explicitly enable `xr-login@ACCOUNT.service` after installing a board profile with a verified service ownership model.

## Session APIs and gates

The `org.freedesktop.ScreenSaver` service implements `Inhibit(ss) → u` and `UnInhibit(u)` on the session bus. Each cookie belongs to the unique sender and holds an actual logind `idle` lock. Closing a caller's connection releases its outstanding locks. A private session-bus integration test exercises simultaneous clients, foreign-cookie rejection, explicit release and client disconnect, and reads the system logind inhibitor list at each step.

```sh
dbus-run-session -- /usr/bin/python3 tests/idle-inhibit-session.py ./profiles/appliance/screensaver
```

Two runs passed with a private session bus and a real system logind. A host session ran as a regular user. An openKylin ARM64 systemd guest ran under QEMU with a disposable root. Both runs observed zero initial inhibitors, two live locks, denial of the foreign cookie, one remaining lock after explicit release, and zero after owner disconnect. The target image's login unit also passed systemd unit verification.

### Polkit challenge lifecycle prototype

Run the opt-in agent in a disposable, local, active PAM/logind seat with the stock system D-Bus and Polkit services. The test takes the agent registration for that login, so use a dedicated session. Installation of the appliance package leaves the system's existing Polkit agent in place.

```sh
/usr/bin/python3 tests/polkit/session.py tests/polkit/agent
```

The authority begins an actual `org.freedesktop.policykit.exec` request. The agent verifies the authority's D-Bus owner, checks logind seat activity and user ownership, and pins the requesting process with a pidfd. The authority cookie stays private. The launching process receives a fresh challenge nonce, action and requesting identity over its inherited anonymous Unix socketpair. It can cancel that challenge. A stale nonce and a client-generated approval are both rejected. Cancellation by the authority, removal of the requesting process, loss of the active seat and shutdown retire the challenge.

The host remote login failed the local-seat check before registering. The non-root ARM64 guest exercised the actual authority, local seat, distinct nonces and rejected foreign D-Bus callback. A physical controller hit on a compositor-protected card, secure credential collection and successful Polkit/PAM authorization remain outstanding. The prototype supplies no authorization response and ships outside the installed session. Spatial unlock, portals and physical headset acceptance remain open.

### Application smoke on an isolated XR desktop

Set `XDG_RUNTIME_DIR` and `WAYLAND_DISPLAY` for the running test session. For the X11 case, also set `DISPLAY` from the test provider's Xwayland announcement. Use an unprivileged test account, a private session bus and a fresh output directory per invocation.

```sh
dbus-run-session -- /usr/bin/python3 tests/desktop-app-smoke.py \
  --shellctl "$SHELLCTL" --socket "$SHELL_SOCKET" --case gtk \
  --match '(?i).*pluma.*|.*Lumen-document.*' --work "$OUTPUT/gtk"
```

The other cases are `qt` (kylin-calculator), `peony` (a fresh directory), `browser` (Firefox with a separate profile and local HTML) and `x11` (kylin-calculator via Qt/xcb). Supply a full regular expression for the observed application ID or unique window title in the selected locale. The test checks a new mapped window with an actual frame, requests close on that window's generation and surface ID and awaits removal. It records the session's buffer commit/release and protocol error deltas. Private snapshots and client logs remain in the output directory. These checks measure application surface delivery and teardown. Menu interactions, accessibility, portals and wearer-visible fidelity need separate observations.

## Native MIX image

The MIX image enables `xr-lumen-session.service` in multi-user mode. It runs
the existing root-owned session supervisor with a direct desktop profile.
The supervisor starts one shared hardware tracker and drops privileges for
the compositor and desktop clients. Only the designated QSP1 reader receives
the camera group. The Direct compositor starts with `--atw` on KMS. Settings
and the managed cognitive workers use their existing user sockets. The system
service and the dynamically generated tracker use the packaged realtime
slice. The image installs the session identity and the private hardware
profile separately from this package.

The hardware provisioning profile must use the `mix` account (UID 1000),
the `xr-lumen-tracking.service` owner, the application scene mode and its
private QSP1 reader GID. The image must import the matching per-headset
calibration before the first physical session. Systemd checks the two private
configuration inputs at startup. A fresh installation leaves activation under
the image builder's control.
