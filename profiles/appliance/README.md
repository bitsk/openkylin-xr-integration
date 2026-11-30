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

The stock Polkit authority remains present. No spatial authentication agent is registered by this draft. The protocol needs a trusted physical input decision bound to the active login session, requesting subject, action, authentication cookie and one authorization prompt. The current session interfaces cannot attest that decision. Spatial unlock, Polkit approvals, compositor notifications, portals and the application launch suite still require end-to-end tests in the selected image. Physical login, display ownership and headset acceptance remain open.
