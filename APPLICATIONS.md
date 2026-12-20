# PureX application guide

Open **Applications** in Finder or press **Super+Space** and type a name. The suite has 40 independently launched clients plus Finder, System Preferences and Sherlock in the shell. The inventory follows [Table 3-1 of the Macworld Mac OS X Bible](https://vintageapple.org/macbooks/pdf/MacWorld_Mac_OS_X_Bible_thru_10_1_2002.pdf#page=112) and the [10.1 application list](https://en.wikipedia.org/wiki/Mac_OS_X_10.1#Applications_found_on_Mac_OS_X_10.1_Puma). These are independent implementations with varying feature coverage. Original Mac binaries, commercial plug-ins, Classic and hardware-specific bundles are outside this inventory.

![Finder Applications and Calculator](applications.png)

## Web, mail and personal applications

| Application | What works | Limits or dependencies |
| --- | --- | --- |
| Internet Explorer | Open web and local pages, search, navigate, zoom, find text, print, save MHTML, download files and edit and organize favorites, import HTTP and HTTPS links from HTML, export HTML bookmarks, clear history and set the home page. Use the sidebar to filter pages, save offline copies in Scrapbook or follow links from Page Holder | Uses WebKitGTK with the WebKit2 4.1 typelib. Legacy IE plug-ins and rendering quirks are absent. |
| Mail | Import EML and mbox, search, compose, save drafts, reply, forward, Cc and Bcc, signatures, attachments, read status, flags, local sorting rules, local mailboxes, EML export and Trash. HTML bodies are converted to readable text. | Mailbox → Account Settings stores multiple profiles by email address. Select the account in Get Mail or use the From picker when composing. IMAP and POP3 fetch new messages over TLS using server IDs. Send via SMTP over TLS or local sendmail. Passwords are prompted for each connection. Moves and deletes stay local. |
| Address Book | Create, edit, search and delete local contacts, organize groups, compose mail to a group, import and export CSV and vCards, complete addresses in Mail | CSV columns are name, email, phone, address and notes. |
| Calculator | Decimal arithmetic, percentages, sign, memory, keyboard input, copy result | Basic calculator |
| Clock | Analog face, digital time, date, time zones and floating window | Uses system time zone data. |
| Stickies | Multiple notes, color changes, automatic local saves, note picker, floating windows, bold, italic, underline and RTF or text export | RTF export uses the built-in writer. |
| Chess | Play locally against another player or three computer levels, undo, flip the board, promote pawns and see legal moves | Original 2D board with Stockfish on PATH |
| Sherlock | Choose a folder, optionally include hidden files, search by name, comments, contents, folder or extension, open or reveal results and search the web | Up to 2,000 results. Contents search reads UTF-8 text files up to 8 MB. Search Web uses DuckDuckGo. |
| System Preferences | Desktop, Dock, clock, Finder, input, energy and login settings | Host controls depend on the session services described in the README. |

**Browser shortcuts** include Ctrl+L for the address, Ctrl+D to favorite a page, Ctrl+B for favorites, Ctrl+J for Download Manager, Ctrl+H for history, Ctrl+F to find text, Ctrl+S for a web archive and Alt+Left or Alt+Right for navigation.

## Documents and media

| Application | What works | Limits or dependencies |
| --- | --- | --- |
| TextEdit | UTF-8 files, undo and redo, find, replace all, printing, word wrap, clipboard, spelling, RTF import and export, font, size, color, bold, italic, strikethrough and underline on selected text | GtkSourceView 4, optional Gspell 1 with dictionaries, Pandoc for external RTF. Imported RTF defaults to Save As. PureX preserves its own text runs. External layout, graphics, fonts and spacing can be lost. |
| Preview | Open images, zoom, fit to window, drag a selection, copy, crop, resize, undo, redo, rotate, flip, print, export PNG, JPEG, TIFF or BMP | GdkPixbuf codecs. PDFs open in the reader. |
| Acrobat Reader | Page navigation, bookmark tree, internal and web links, highlighted text search, copy page text, fit width, zoom, printing, form filling and saving PDF copies | Poppler. Supports editable text, checkboxes, radio buttons and single choice fields. No signature or dynamic form workflows. |
| QuickTime Player | Play files and HTTP or HTTPS streams, pause, seek, skip, adjust volume, toggle full screen and save or load playlists | GStreamer playbin, ximagesink and codecs for the file format |
| DVD Player | Play files and discs, navigate menus with arrows and Return, request chapter, audio, subtitle and angle controls | Requires a drive, GStreamer DVD URI support and a navigation-capable backend. |
| iTunes | Import files and folders, import and export M3U playlists, save Internet Radio stations, read tags, search, manage playlists, reorder, shuffle, repeat, crossfade playback, prepare MP3 discs, adjust the ten-band equalizer, copy a playlist to a mounted player, import and burn audio CDs | Mutagen, GStreamer with equalizer, cdparanoia for import, FFmpeg and cdrskin for writing to /dev/cdrom. MP3 images use xorriso and either LAME or FFmpeg with libmp3lame. Burning is disabled in preview. Copies use M3U8 and original files. No proprietary iPod database sync. |
| iMovie | Import, drag clips into order, split at the playhead, trim, insert video over original audio, change clip speed and volume, add captions, effects, a title, soundtrack, voiceover, dissolves, wipes, slides or fades, render a preview, save or reopen projects, import stills, export MP4, H.264 QuickTime MOV, PAL DV or NTSC DV | FFmpeg and ffprobe with drawtext, xfade, libx264 and AAC. MP4 and MOV output from 640×480 through 1920×1080 at 30 fps. Microphone capture uses GStreamer autoaudiosrc and wavenc. FireWire capture requires GStreamer dv1394src and manual camera playback. Device capture is unverified. |
| Image Capture | Browse a mounted folder, preview and copy pictures, skip duplicates, create enhanced PNG copies, automatically import from newly mounted DCIM volumes, import from cameras, scan to PNG | Direct device access needs gphoto2 or SANE scanimage and compatible hardware. |

### Media workflows

The feature checklist draws on Apple's [10.1 announcement](https://www.apple.com/newsroom/2001/09/25First-Major-Upgrade-to-Mac-OS-X-Hits-Stores-This-Weekend/), [iMovie 2 description](https://www.apple.com/newsroom/2000/07/19Apple-Introduces-iMovie-2/) and [later iTunes 2 update](https://www.apple.com/newsroom/2001/10/23Apple-Announces-iTunes-2/).

- In iMovie select a clip and choose **Effects** for black and white, sepia, soft focus, mirror or ripple. A still defaults to five seconds. Use Trim to change the duration. The transition applies when entering that clip. Video inserts begin at a time relative to the edited clip. Use **Project → Voiceover** to record a WAV or choose an audio file. Set its start relative to the whole movie. Render Preview applies the edits. Ordinary playback shows the source. Saved recordings remain in the PureX data folder.
- In iTunes use **Library → Crossfade Playback** to overlap songs by up to 12 seconds, capped at half the outgoing song. Zero disables overlap.
- In Image Capture choose **Camera → Set Automatic Import Folder** to opt in. This also remembers the current Enhance setting. Full sessions watch for newly mounted local volumes with DCIM folders. Identical names with different contents are numbered. Enhanced copies need Pillow. Preview skips mount-triggered imports.

## AppleScript

Script Editor opens and saves plain text. Compile checks statements and Run executes them. Script Runner opens scripts read-only and waits for Run. The interpreter supports variables, arithmetic, comparisons, lists, if/else, handlers with parameters and return values, counted, collection, while and until loops, exit repeat, text indexing, type conversions, prompts, log, return, beep, display dialog, display alert, opening web locations, launching a bundled client by name, opening common Finder folders and creating TextEdit documents. It enforces a step limit and up to ten window requests. Compiled scripts and general Apple Events are unsupported.

```applescript
set summary to ""
repeat with i from 1 to 3
    set summary to summary & "Item " & i & return
end repeat
tell application "TextEdit"
    make new document with properties {text:summary}
end tell
return summary
```

## Connectivity and Utilities

| Application | What works | Limits or dependencies |
| --- | --- | --- |
| Internet Connect, AirPort Admin Utility, AirPort Setup Assistant | View interface status, saved profiles and cached wireless networks respectively. Use Connections to activate or disconnect a saved profile and Network Setup for editing. | NetworkManager with nmcli and nmtui. Setup is disabled in preview. No Apple base station firmware management. |
| Apple System Profiler | Search and export machine, OS, memory and runtime information | psutil |
| CPU Monitor | Live CPU graph, pause and clear | psutil |
| Process Viewer | Refresh, search and export process, user and memory listings. Confirm a quit request for an owned process. | psutil. Quit requests are disabled in preview. |
| Network Utility | Inspect local addresses, status and traffic totals | Local interfaces only, psutil |
| Console | Follow user journal or a local log and clear the display | journalctl or a readable file |
| Disk Utility | Inspect volumes, create ext4 images, check ext images and repair a copy. Mount, unmount, check, repair or erase eligible removable filesystems via UDisks. | Requires psutil, e2fsprogs and UDisks2. Volume changes are disabled in preview. Erase requires typing the device path and formats as ext4 or FAT. No partition editor or HFS repair. |
| Disk Copy | Create HFS+/ISO hybrid images from folders, optionally compressed as DMG. List an ISO root, inspect DMGs and convert supported DMGs to raw images. | xorriso and qemu-img. The [UDIF writer](diskcopy.py) uses [the documented block layout](https://docs.rs/udif/latest/udif/format/) and [field definitions](https://reverseengineering.wiki/index.php/Format%3AApple_Disk_Image_%28UDIF%29). Tested with QEMU and xorriso. Mounting on a vintage Mac remains unverified. |
| StuffIt Expander | Inspect and expand archives to a new folder | Python ZIP and tar support. SIT and SITX require lsar and unar. |
| Directory Setup, NetInfo Manager | Inspect UNIX name service lookup order, local users and groups | Read-only UNIX equivalents |
| ColorSync Utility | Convert RGB samples to Lab with sRGB or a chosen RGB ICC profile | Little CMS transicc |
| Display Calibrator | Preview RGB gamma ramps, save a matrix ICC profile, select an output and apply adjustments | Little CMS 2 and xrandr. Profiles assume D65, sRGB primaries and nominal gamma 2.2. Preview disables display changes. |
| DigitalColor Meter | Magnify the pointer area, sample a pixel or average a square up to 15×15, hold and copy hex or RGB values | X11, use Ctrl+H to hold and Ctrl+C to copy |
| Grab | Capture the screen, a dragged selection, a timed screen or the window under the pointer, save PNG | X11 |
| Key Caps | Browse keyboard and Unicode groups, toggle Shift or AltGr and compose and copy text | Uses standard Xorg letter and digit keycodes with GDK translation |
| Keychain Access | Save, load or remove named PureX entries in the default keyring | libsecret and a Secret Service provider. Limited to the PureX schema. |
| Installer | Inspect packages and hand off to host software management | dpkg-deb or rpm for details and gnome-software for installation. No Mac package installation. |
| Java Web Start | Inspect local JNLP text and confirm launch | Requires javaws |
| Print Center | Choose a printer and number of copies, view printer and queue status, hold, resume or cancel your jobs | CUPS lpstat, lp and cancel |
| Terminal | Interactive shell, scrollback search and export, clipboard, text zoom, persistent font, colors and history settings | VTE 2.91 |

## Data and testing

PureX keeps SQLite databases for mail, contacts, notes, music, Terminal settings and browser history under `$XDG_DATA_HOME/purex` (normally `~/.local/share/purex`). Scrapbook archives are stored under the Scrapbook subdirectory. The last iMovie sequence is stored there as JSON on normal close. Projects and playlists reference the original media files. Keep those files in place. Mail and browser history are ordinary local files. The nested preview uses your home directory unless you provide a separate environment.

Run `make test` from the checkout. For a single client on an existing graphical session with D-Bus, use `python3 -B applications.py Explorer` or substitute another key from [catalog.py](catalog.py). The shared menu bar requires the PureX shell.
