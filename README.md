# PureX

PureX is a UNIX desktop session for X11 inspired by Mac OS X 10.1. Its session manager supervises the desktop shell and Marco, which handles X11 window management. Finder, the Dock, Sherlock, preferences and desktop services share the shell. The [40 bundled clients](APPLICATIONS.md) run independently and export commands to the global menu bar over D-Bus. The icons, blue wave wallpaper and traffic-light window controls are drawn locally.

![PureX running on Xvfb with the Finder and System Preferences open](screenshot.png)

## Try it in a window

From an existing graphical session with an X display, run

```sh
./preview
```

This starts a separate Xephyr display and D-Bus session. To change the window size, use `PUREX_SIZE=1024x768 ./preview`. The preview skips XDG autostart and disables the shell’s host audio, network, display, lock and power actions. It still has access to your real files, preferences and installed applications. Save your work in those applications before choosing **blue droplet → Log Out**. Closing Xephyr ends its X clients.

### Requirements

- Python 3.10+, PyGObject, Pycairo, GTK 3 with X11 support, libwnck 3 and their introspection data
- X11 with Composite, libX11, Marco with its GSettings schemas, GLib tools, GdkPixbuf with the librsvg loader
- Xephyr, xauth, xdpyinfo and dbus-run-session for the preview
- D-Bus and dbus-run-session, VTE 2.91 with introspection for Terminal, Keybinder 3 for global shortcuts, and xset for the optional input settings
- Optional host integrations use NetworkManager (`nmcli` and `nmtui`), PulseAudio or PipeWire (`pactl` or `wpctl`), login1 through `gdbus`, libXss, and i3lock or an active MATE Screensaver. Battery status reads Linux power supply information when available.
- Displays uses xrandr. Finder network volumes need GVfs with the relevant protocol backends. Disc images require xorriso and physical disc writing needs cdrskin. Automatic photo enhancement uses Python Pillow.
- The Dock uses the bundled WebKitGTK 4.1 browser, Mail, Terminal and TextEdit. Set `PUREX_TERMINAL`, `PUREX_EDITOR` or `PUREX_BROWSER` to an executable name or path to change a launcher.
- For the suite, install GtkSourceView 4, WebKit2 4.1, Poppler 0.18, Secret 1, Gst and GstVideo 1.0 introspection data, GStreamer playback and X11 plugins, Python psutil and Mutagen, Stockfish and Pandoc. See [application requirements and scope](APPLICATIONS.md) for codecs, device tools and optional services.

![The bundled browser running in PureX](browser.png)

## Start a desktop session

Run `./purex` on a fresh X display. It checks for an existing window manager before starting Marco. Marco uses a temporary profile so its theme and button layout stay separate from your usual desktop.

For an X11 login manager, install from this directory and choose **PureX** at login.

```sh
sudo make install PREFIX=/usr
```

The Makefile supports `DESTDIR` for packaging and `SESSIONDIR` for an alternate X session directory. For startx, an alternative is to use `exec dbus-run-session -- /absolute/path/to/pureX/purex` as the final command of your xinitrc.

## Session services

PureX uses the current session bus or starts one if needed. Use **System Preferences → Login → Choose Login Applications** to select bundled applications. It runs these and XDG login items once after the shell is ready. User entries in `~/.config/autostart` override system entries by filename. To skip login items, set `PUREX_AUTOSTART=0` or disable them under **System Preferences → Login**. The session creates temporary desktop entries and file associations for Finder and the bundled clients. Existing user associations can take precedence in third-party apps.

The shell provides `org.freedesktop.Notifications` and `org.freedesktop.FileManager1` when those names are available. Click the clock for a calendar and recent notifications. A shell crash restarts the shell while preserving external clients. Notification history and open Finder windows belong to the shell. Enable folder restoration under Login to reopen local Finder folders after a normal logout.

## Aqua and system controls

The shell, Finder and bundled applications use the same pinstripes, segmented view controls, blue selection highlights and glossy buttons. Login also creates a GTK 3 theme and settings in the temporary session profile. Applications with their own styles, GTK preferences or title bars may override these defaults. Marco handles the frame and traffic-light buttons.

**System Preferences** includes Appearance, Keyboard & Mouse, Energy Saver, Login and Desktop. Desktop lets you choose a custom background picture, position the Dock at the left, bottom or right, automatically hide the Dock, hide Finder extensions or hide mounted volumes from the desktop. Appearance controls Dock magnification, Dock size, the desktop picture and clock. Energy Saver controls the X display blanking delay and an optional idle-lock timer. Zero leaves blanking unchanged or disables idle locking.

The sound menu controls the default output. The network menu can activate or disconnect saved NetworkManager profiles. **Network Setup** runs nmtui inside Terminal. The droplet menu offers Lock Screen, Sleep, Restart, Shut Down and Log Out. Power actions depend on login1 and the host's authorization policy. Screen locking is delegated to an installed locker. Use Lock Screen before suspending if your host does not lock on sleep.

## Using PureX

| Shortcut | Action |
| --- | --- |
| Super+Space | Find applications |
| Super+F | Find files and folders by name in Home |
| Super+L | Lock the screen |
| Ctrl+K | Connect to Server in Finder |
| Ctrl+T | Add a Finder selection or the current folder to Favorites |
| Ctrl+A / Ctrl+O / Ctrl+I | Select all, open selection or get info in Finder |
| Ctrl+1 / Ctrl+2 / Ctrl+3 | Switch Finder between icons, list and columns |
| Ctrl+L | Go to a folder or reveal a path |
| Super+E | Open the home folder |
| Ctrl+Alt+T | Launch Terminal |
| Super+H / Super+Alt+H | Hide the active application or hide the others |
| Super+Q | Ask the active application’s windows to close |
| Super+D | Toggle the desktop |
| Shift-click Terminal, Mail, Internet Explorer or TextEdit in the Dock | Open another window |

- Desktop icons reflect mounted local volumes and the XDG Desktop folder. Right-click the background to create a folder or a desktop file to rename it, inspect it or move it to Trash. Drag files or folders between the desktop and Finder to copy them. A copy never replaces an existing name.
- Use **Open With** to launch a file with another application and optionally remember the choice by content type in PureX. Choose **PureX Default** and tick the same box to clear the override.
- Finder opens supported documents, web pages, media and archives in bundled clients. Unrecognized types use GIO associations.
- Double-click Finder items to open them. **Applications** includes **AppleScript** and **Utilities**. Host applications are under **Other Applications**. **PureX HD** opens the filesystem root.
- **Go → Connect to Server** accepts SMB, AFP, NFS, FTP, SFTP and WebDAV addresses when supported by GVfs. Enter credentials in the system prompt. Local mount paths open in Finder. The remote browser supports multiple files and recursive folder transfers. Stop cancels the current transfer and keeps items already copied. Right-click a mounted desktop volume to disconnect.
- **File → Burn Disc** gathers files and folders into a hybrid ISO with HFS+ and Joliet. Save the image outside the source folders or write to /dev/cdrom with compatible media in a full session.
- **Go → Favorites** stores file and folder shortcuts. **Recent Items** in the blue droplet menu remembers up to ten apps, files and folders each in the Finder database. Use Clear Menu to remove this history.
- Click the Displays icon to select an active output’s resolution. Confirm within 15 seconds or PureX requests the previous mode.
- Press Ctrl+J to adjust icon sizes and file size labels. **Get Info** can save searchable comments on filesystems supporting extended attributes.
- Use **View** to switch between icons, a list and a column browser with a path and item preview. Click list headings to sort by name, size, modification date or kind. Ctrl-click or Shift-click to select several items. Backspace goes back, Ctrl+H toggles hidden files, and F5 refreshes.
- Ctrl+N creates a folder, F2 renames, and Delete asks before moving an item to Trash. Ctrl+C and Ctrl+V copy files and folders. Right-click an item for Get Info and file commands. In Trash, **Put Back** restores an item to its original location. **Empty Trash** asks before permanently deleting the contents of the home volume's Trash.
- Use Ctrl+D to duplicate a Finder item or Ctrl+M to make an alias. Aliases use relative UNIX symlinks, so moving or renaming the target can break the link.
- Drop a document on a compatible Dock application to open it, or on the separator to keep a file or folder shortcut. Right-click a shortcut to reveal its target or remove it. Dropping local items on Trash asks for confirmation.
- Right-click a running bundled app in the Dock and choose **Keep in Dock** to pin it. Right-click it again to remove the pin. With auto-hide enabled, move the pointer to the center of the chosen edge to reveal the Dock.
- Use the red, yellow and green buttons to close, minimize and zoom. Select a window in the Dock or **Window** menu to restore it.
- **System Preferences** saves the desktop, Dock, clock, Finder, input and login settings under `$XDG_CONFIG_HOME/purex/preferences.json` (normally `~/.config/purex/preferences.json`).

![Left Dock and Finder preview in an isolated X11 session](finder-columns.png)

## Scope

The global menu bar hosts the bundled applications' commands. Third-party clients keep their own menus. The desktop targets one X screen. Logout, restart and shutdown ask visible applications to close and wait for them. Save work before ending a session, especially in clients that may exit without prompting. Restart and shutdown may still require host authorization after applications close.

PureX is an independent UNIX implementation of the desktop experience. It does not run Mac binaries or include Apple's applications. Networking, sound and power features require the relevant host services. Finder's Trash covers the home volume.

## Tests

`make test` runs component tests and four X11 suites with separate temporary homes, Xvfb displays and session buses. Install xvfb-run, Xvfb, xauth, xdotool, xprop, timeout, xterm, notify-send, gdbus, ps, Pillow, FFmpeg with libx264, LAME or FFmpeg with libmp3lame, and GStreamer WAV and H.264 playback support alongside the runtime dependencies. Tests assume standard GTK scaling and Keybinder shortcuts. Optional checks for disk images and display profiles use e2fsprogs and Little CMS.

The application suite opens every client. Offline fixtures exercise Finder associations, browser downloads, browser navigation, HTML favorites, Page Holder, Scrapbook, MHTML export, Mail drafts and attachments, mocked mail transports, contacts, notes, arithmetic, RTF, PDF forms and printing, image export, screen and selection capture, playlists, audio and video playback, project editing and Terminal settings. Unit tests include chess, scripts, archives and movie rendering. External accounts, printers, optical drives, cameras, keyrings and package installation are outside the automated checks.

Component tests cover copying, collision handling, Trash behavior, preview restrictions and host command construction with mocks. They do not shut down, lock or reconfigure the host. The session tests exercise startup, duplicate-session refusal, panel reservations, Finder file operations, window controls, launching xterm and logout. Side Dock tests verify both vertical work areas. The desktop tests cover XDG autostart precedence, persisted preferences, notifications, opening a desktop document, saving through the global menu, terminal input, application and file search, Preview, Finder view changes, file-manager D-Bus calls and application survival across a forced shell restart.
