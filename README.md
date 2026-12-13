# T-Deck LXMF Messenger

A handheld messenger for the LilyGO T-Deck (**T-Deck v1 / Plus** and **T-Deck Pro** e-paper). It works with no phone signal, no
wifi and no internet — the devices talk to each other directly over long-range
radio, up to several kilometres. If wifi is available it can use that instead.
Everything you send is encrypted, and there is no account to sign up for.

It runs on the [Reticulum](https://reticulum.network/) network, so it can reach
anyone else on that network, not only other T-Decks.

**What you can do with it**

- Send and receive text messages (with optional microSD persistence)
- View photos you receive on screen (JPEG and WebP, dithered on e-paper)
- Record short voice messages and play the ones people send you
- Join multi-user RRC chat rooms
- Read NomadNet pages that others publish on the network
- Open a command line (`rnsh`) on a remote computer

Text displays in English as well as Bulgarian, Russian, Ukrainian and Belarusian.


<p>
<img src="images/pro-peer-list.jpeg" width="32%" alt="T-Deck Pro — e-paper LXMF peer list with icon tabs and pinned contacts"/>
<img src="images/pro-chat.jpeg" width="32%" alt="T-Deck Pro — private chat with text messages, voice clips and delivery receipts"/>
<img src="images/pro-setup.jpeg" width="32%" alt="T-Deck Pro — Setup screen with Radio, Device and ID tabs"/>
</p>
<p>
<img src="images/pro-image-viewer.jpeg" width="24%" alt="T-Deck Pro — dithered photo viewer on e-paper"/>
<img src="images/v1-peer-list.jpeg" width="24%" alt="T-Deck v1 — colour TFT peer list with MSG, NomadNet, RNSH and RRC tabs"/>
<img src="images/v1-lora-setup.jpeg" width="24%" alt="T-Deck v1 — LoRa radio settings screen"/>
<img src="images/tdeck-family.jpeg" width="24%" alt="T-Deck v1 and T-Deck Pro chatting over LoRa alongside a LilyGO T-Watch repeater"/>
</p>

## Installing via M5Launcher

T-Deck v1 / Plus releases ship for **[M5Launcher](https://github.com/bmorcelli/Launcher)**:
copy the `.bin` onto a microSD card and install it from the Launcher's menu on the device. No cable,
no drivers, no download-mode button combination. The Launcher stays on the T-Deck afterwards, so you
can keep other firmware alongside this one and switch between them.

Get M5Launcher: **[github.com/bmorcelli/Launcher](https://github.com/bmorcelli/Launcher)** ·
[downloads](https://github.com/bmorcelli/Launcher/releases)

Flashing over USB still works and is described below — you need it once to put the Launcher on a
T-Deck v1 / Plus that does not have it yet, and it is how the T-Deck Pro is flashed.

## Hardware

**LilyGO T-Deck v1 / Plus (ESP32-S3)**
- **Radio**: Semtech SX1262 LoRa transceiver (shared SPI bus with display)
- **Display**: ST7789 320×240 colour TFT (landscape)
- **Input**: QWERTY keyboard (I2C) + trackball with click button
- **Audio**: MAX98357A I2S amplifier + ES7210 ADC microphone — Codec2 voice messaging
- **Storage**: microSD card slot (M5Launcher + optional chat/media persistence)
- **Battery**: LiPo with ADC voltage monitoring

**LilyGO T-Deck Pro (ESP32-S3)**
- **Radio**: Semtech SX1262 LoRa transceiver (shared SPI bus with display)
- **Display**: GDEQ031T10 240×320 1-bit e-paper (portrait)
- **Input**: TCA8418 QWERTY keyboard (I2C) + CST328 capacitive touch + DRV2605 haptic motor
- **Audio**: PDM microphone + PCM5102A I2S DAC (or A7682E 4G modem module, auto-detected at boot)
- **Storage**: microSD card slot (optional chat/media persistence)
- **Battery**: LiPo with BQ27220 fuel gauge & BQ25896 PMU

## Setup

Four files are published with each release (two per board):

| File | Board | Use it when | Keeps identity & messages? |
|---|---|---|---|
| `tdeck_firmware.bin` (4 MB) | T-Deck v1 / Plus | First install, or when you want a clean device | No — sets up fresh storage |
| `tdeck_update.bin` (~1.9 MB) | T-Deck v1 / Plus | Updating an existing install (M5Launcher or USB `0x10000`) | **Yes** |
| `tdeck_pro_firmware.bin` (4 MB) | T-Deck Pro | First install, or when you want a clean device | No — sets up fresh storage |
| `tdeck_pro_update.bin` (~2.0 MB) | T-Deck Pro | Updating an existing install (USB `0x10000`) | **Yes** |

`tdeck_firmware.bin` is the complete image and works **both ways**: install it from an SD card
through M5Launcher (Option A) or flash it over USB with esptool (Option B). It is the same download
for both — there is no separate "Launcher build".

`tdeck_update.bin` is the app on its own with no storage area attached. M5Launcher installs a bare
app image through a different path that never touches data partitions, so your identity, settings and
message history survive the update. It needs the messenger already installed, so use the full image
first.

Option C is for people who want to modify the code.

### Option A: Install with M5Launcher (recommended)

1. If the T-Deck does not have [M5Launcher](https://github.com/bmorcelli/Launcher) on it yet, put it
   there once: download `Launcher-lilygo-t-deck.bin` from its
   [releases](https://github.com/bmorcelli/Launcher/releases) and flash it over USB (Option B covers
   how to flash).
2. Download `tdeck_firmware.bin` from this project's
   [latest release](https://github.com/varna9000/reticulum-tdeck/releases/latest) and copy it onto a
   microSD card.
3. Put the card in the T-Deck, start the Launcher, find the file on the card and choose **Install**.
4. It restarts into the messenger when it finishes.

Switching the T-Deck off and on again brings up the Launcher first, and the messenger starts by
itself a couple of seconds later. That is the Launcher doing its job — it stays on the device so you
can install other firmware later and choose between them.

Note that installing `tdeck_firmware.bin` replaces the app's storage area, so the device comes up
with a new identity and an empty message history, exactly as it would after flashing over USB. Use
`tdeck_update.bin` to update an existing device without losing anything.

> **Do not delete the app entry from your original full install.** M5Launcher keeps each installed
> firmware in its own slot, so updates sit alongside older versions rather than replacing them — that
> is by design, and the labels come from the filename. But the Launcher registers the storage area to
> whichever app *first created* it, so deleting that entry erases your identity and message history
> with it, even though a newer version is the one actually using them. Verified on hardware: the
> device then boots with no filesystem at all. Deleting old **update** slots is safe — an app-only
> install registers no storage of its own.

> **Slot size (T-Deck v1).** The app is ~1.9 MB (`1,969,408` bytes in v1.17.0). It fits the
> Launcher's 2 MB slots (`2,097,152` bytes) but not a smaller one; some layouts end with a 1856 KB
> slot. If an install fails or the Launcher refuses the update, install to a 2 MB slot.

#### Updating without taking the SD card out

M5Launcher offers three routes that avoid the card shuffle, in rough order of convenience:

- **Web interface** (`WUI` in the Launcher menu) — the Launcher serves a page over your wifi, or
  raises its own access point called `Launcher`; browse to `http://launcher.local` (default login
  `admin` / `launcher`) and use its OTA tab to upload a `.bin` straight into flash. **No SD card is
  involved at all.**
- **Install from a URL** — add a favourite with a direct link in the Launcher's `config.conf`, then
  OTA → Favorite List → Install pulls it over wifi into flash, again with no card:
  ```json
  "favorite": [
    { "name": "T-Deck Messenger", "fid": "",
      "link": "https://github.com/varna9000/reticulum-tdeck/releases/latest/download/tdeck_update.bin" }
  ]
  ```
- **USB card reader** (`USB` in the Launcher menu) — exposes the inserted microSD to your computer as
  a removable drive, so you can drop a new `.bin` on it over the cable and then install it from the
  Launcher's file browser. The card stays in the device.

### Option B: Flash over USB

One file contains everything — MicroPython, the display driver, the radio drivers and all app code.
One flash, no extra steps. You need this at least once, to put the Launcher (or the messenger) onto
a brand-new T-Deck.

**Requirements:** `esptool` (`pip install esptool` or `brew install esptool`)

**Flash:**
```bash
esptool --chip esp32s3 --port /dev/cu.usbmodem* erase-flash
esptool --chip esp32s3 --port /dev/cu.usbmodem* write-flash 0x0 tools/firmware_build/tdeck_firmware.bin
```

The T-Deck must be in **download mode** to flash: short GPIO0 to GND while pressing reset, then release. The device boots automatically after flashing.

**What's in the firmware:**

| Layer | Contents |
|---|---|
| **Frozen in ROM** | `main.py` (`tdeck_node.py`), `splash_logo.py`, `board*.py`, `ui.py` (plus `ui_pro.py`, `touch_*.py`, e-ink/touch/haptics/fuel-gauge drivers on Pro), `chat_store.py`, `sdcard.py`, `power.py`, `supervise.py`, `sound.py`, `es7210.py`, `dtmf.py`, `qr.py`, `micron.py`, `nomad_browser.py`, `rnsh_proto.py`, `rnsh_client.py`, `rrc_*.py`, `terminal.py`, display fonts (`spleen_8x16` + shell grids), the SX1262 driver (`lora/`, vendored in `lib/lora`), full `urns/` stack (Reticulum, Channel, LXMF, Reticulum 1.6 stamps, crypto, interfaces), and a fallback copy of the board config |
| **C drivers in ROM** | Russ Hughes `st7789_mpy` (DMA-accelerated ST7789 display) + `ed25519_fast`, `bz2_fast`, `codec2_fast`, `tjpgd_fast`, `webp_fast`, `lowpower`, and `pdm_mic` |
| **On filesystem** | `tdeck_config.py`, `logo.jpg` (v1); `tdeck_pro_config.py` (Pro) |

Frozen modules execute directly from flash ROM — zero RAM overhead, instant imports. Because `main.py` is frozen, app-only updates (`*_update.bin`) keep the entry point in lockstep with the frozen modules while leaving `/rns` untouched. The board config (`tdeck_config.py` or `tdeck_pro_config.py`) stays on the filesystem (shadowing the frozen fallback) so you can edit radio defaults or options without rebuilding firmware.

#### T-Deck Pro (e-ink)

Two hardware options in `tdeck_pro_config.py` default to `"auto"` and can be overridden before building or on the device:

- `BOARD_REV`: `"auto"` (default) detects the revision at boot over I2C the way LilyGO documents it (a DRV2605 at 0x5A is V1.1, an XL9555 at 0x20 is MAX); set `"1.0"`, `"1.1"` or `"max"` to override. The revisions differ in the panel reset line and the 1.8 V gate; a V1.1 on the V1.0 map can boot to a blank panel.
- `HAS_AUDIO`: `"auto"` (default) finds out on the first boot whether the module slot holds the PCM5102A audio DAC or the A7682E 4G modem, the way LilyGO's factory firmware does (power the slot, send AT for up to ~12 s; silence means the DAC), shows a notice on the panel meanwhile, and saves the answer together with the revision in `/tdeck_pro_hw.json` so no later boot probes again. `True` or `False` overrides it. Delete that file to detect again. The two modules share GPIO 7/8/9, which is why this is decided before the DAC is driven.

The Pro runs a dedicated 1-bit e-paper UI (`ui_pro.py` + `touch_ui.py` + Pro renderers in `nomad_browser.py` and `rrc_ui.py`): icon tabs, calm card-style lists with `PINNED` / `RECENT` sections, dark rounded pills for outgoing chat bubbles and active controls, inset `< Title` back headers, floating rounded bottom pill docks (`+ New · N heard` + `Menu`, chat composer with mic button, NomadNet `[ < Back ] [ ▲ Link ▼ / ▲ N/M ▼ ] [ ↻ Reload / Open ]`), bottom action sheets, a 3-tab Setup (`Radio | Device | ID`), and Floyd-Steinberg dithered image viewing. Full refreshes happen on screen changes; everything else is a quiet partial update.

The Pro has no trackball; its **alt** key (sticky, tap it then the letter within 1.5 s) carries the navigation the v1 does with the ball:

| Gesture | Pro keys |
|---|---|
| Up / down (cursor, scroll) | alt+E / alt+X (bare e / x also work on list screens) |
| Left / right (tabs, paging) | alt+S / alt+F (bare b cycles tabs) |
| Click (open, select) | alt+W, or Enter where the screen has no text field |
| Back | Backspace on an empty field |
| Keyboard backlight | alt+B |

The touch panel carries the same navigation by finger. A tap on a row selects it and acts (rows that drop a link or quit a shell take a second tap to confirm). A drag or flick moves lists and pages the way a phone does: finger up shows what is below, finger down what is above, and the highlight keeps its place on the screen while the rows move under it; at the top or bottom nothing moves. A swipe to the right is back on any screen with no other use for it; a sideways swipe on the selected Setup row steps its value, and on the node list it changes tab. A long press opens a row's action sheet. A tap on a tab in the tab bar switches to it, and Setup's `Radio | Device | ID` pills switch categories by tap.

The Pro gets its own image: `bash tools/build_firmware.sh --pro` writes
`tools/firmware_build/pro/tdeck_pro_firmware.bin` (full, 4 MB) and `tdeck_pro_update.bin` (app
only). It is a separate build variant — quad PSRAM instead of the v1's octal, the e-ink, TCA8418
keyboard, CST328 touch, DRV2605 haptics and BQ27220 fuel-gauge drivers frozen in, `board_id` preset
to `tdeck_pro`, and **no UART REPL**: UART0's RX pin is the Pro's GPS TX, and the GPS stream fills
the stdin buffer the USB port shares, which leaves USB deaf to Ctrl-C while the app runs. Flash a
fresh Pro with:

```bash
esptool --chip esp32s3 --port /dev/cu.usbmodem* erase-flash
esptool --chip esp32s3 --port /dev/cu.usbmodem* write-flash 0x0 tools/firmware_build/pro/tdeck_pro_firmware.bin
```

To update an already-flashed Pro without wiping `/rns` (identity, settings, favourites), flash only the app image at `0x10000` (no `erase-flash`):

```bash
esptool --chip esp32s3 --port /dev/cu.usbmodem* write-flash 0x10000 tools/firmware_build/pro/tdeck_pro_update.bin
```

Enter download mode by holding **BOOT** while pressing reset. Two quirks of the Pro's USB-serial-JTAG
loader: esptool syncs with it directly (no JTAG detour needed), but the chip tends to land back in
the loader after esptool closes the port, so **press reset once** after flashing. The filesystem
carries only `tdeck_pro_config.py`; the radio defaults there are US 915 MHz, so edit `freq_khz` to
match your mesh. Voice messages work on the Pro through its PDM microphone, and the touch panel is live (see the gestures above).

### Option C: Manual Setup (Development)

For development or if you prefer stock MicroPython without a custom firmware build.

#### 1. Install mpremote

```
brew install mpremote        # macOS
pip install mpremote         # any platform
```

#### 2. Flash MicroPython

Flash MicroPython v1.24+ for ESP32-S3 (with Octal-SPIRAM) to the T-Deck.

Download from: https://micropython.org/download/ESP32_GENERIC_S3/

#### 3. Install LoRa driver

```
mpremote mip install lora-sx126x
mpremote mip install lora-sync
```

Or, without network — the same packages are vendored in this repo at the exact
revision the custom firmware freezes (see `lib/lora/UPSTREAM.md`):

```
mpremote mkdir :/lib/lora
mpremote cp lib/lora/__init__.py lib/lora/modem.py lib/lora/sx126x.py lib/lora/sync_modem.py :/lib/lora/
```

#### 4. Upload files

The Reticulum stack is not vendored in this repo — it lives in the `vendor/uP-reticulum` git submodule. On stock MicroPython the native modules load from `/lib` as natmod `.mpy` files (xtensawin builds; `ed25519_fast` and `bz2_fast` are the submodule's, kept identical by `tests/test_frozen_urns.py`, and `ed25519_fast` also carries the Reticulum 1.6 stamp search). urns uploads as `.py` (optionally compile it with `mpy-cross -march=xtensawin` for faster imports).

```bash
# Upload native C modules (crypto + JPEG + WebP + Codec2)
mpremote cp lib/ed25519_fast_xtensawin.mpy lib/bz2_fast_xtensawin.mpy lib/tjpgd_fast_xtensawin.mpy lib/webp_fast_xtensawin.mpy lib/codec2_fast_xtensawin.mpy :/lib/

# Upload uP-reticulum library from the submodule
# (clone with --recursive, or run: git submodule update --init)
mpremote cp -r vendor/uP-reticulum/firmware/urns/ :/lib/urns/
mpremote cp vendor/uP-reticulum/firmware/lora_boards.py :
mpremote cp vendor/uP-reticulum/firmware/peripherals/adc_reader.py :

# Upload T-Deck v1 app files
mpremote cp tdeck_node.py board.py board_id.py board_tdeck_v1.py tdeck_config.py ui.py power.py supervise.py chat_store.py sound.py es7210.py dtmf.py qr.py micron.py nomad_browser.py rnsh_proto.py rnsh_client.py rrc_cbor.py rrc_proto.py rrc_client.py rrc_ui.py terminal.py :
mpremote cp lib/st7789py.mpy lib/sdcard.py :/lib/
mpremote cp lib/spleen_8x16.py lib/spleen_6x12.py lib/shell_6x10.py lib/shell_5x8.py lib/shell_4x6.py :/lib/

# Upload assets
mpremote cp logo.jpg :
```

> **Note**: Upload `.mpy` files instead of `.py` for faster boot, lower RAM usage, and ~65% less flash storage. The entry point `tdeck_node.py` can also be `.mpy`.

### Configure

Edit `tdeck_config.py` (on-device or before flashing):

- `NODE_NAME` — default display name broadcast in announces (default: `"T-Deck-<4-hex-MAC>"`, or `"TDeckPro-<4-hex-MAC>"` on Pro). Can be changed at runtime from Setup.
- `DEBUG` — `0` = silent, `1` = basic, `2` = verbose
- `LORA_CONFIG` — mesh radio parameters (frequency, SF, BW, TX power, syncword) and listen-before-talk settings. Board wiring (pins, TCXO, DC-DC, battery sense) comes from the `tdeck_v1_sx1262` preset in `lora_boards.py`.
- `TCP_CONFIG` — default TCP server address and port for WiFi mode
- `CONFIG` — Reticulum options: transport mode, network time sync (adopts mesh time once per boot, then re-announces), rnprobe responder

Default radio settings: **868.8 MHz, SF8, BW125, CR5, 22 dBm, syncword 0x1424**.
These are compatible with RNode firmware and reference Reticulum.

Default TCP settings: the host field is prefilled with `rns.varnatransport.com:4242` (`TCP_CONFIG` in the board config) until you connect somewhere else; your last host is remembered after that. The remote machine needs a Reticulum `TCPServerInterface` listening on that port.

### Run

The pre-built firmware starts automatically — `main.py` runs `tdeck_node` on boot.

For manual setup:
```
mpremote cp tdeck_node.py :/main.py
```

## Usage

### Node List Screen

The device starts on the node list screen with four icon tabs: **MSG** (LXMF chat peers), **NET** (browsable NomadNet nodes), **RNSH** (rnsh shell listeners) and **RRC** (chat-room hubs). Every tab lists only what you use: a conversation, a favourite, or something you opened. An announce from a stranger adds no row; it only counts toward Lookup — on the v1, the first row `+ New chat` (`+ New node`, `+ New shell`, `+ New hub`) reading `37 newly heard`, and on the Pro, the floating bottom dock button `+ New · 37 heard` beside `Menu` (`99+` from 100). That count is the addresses of the tab's kind heard since you last opened Lookup there. Click/tap it, or press Enter (v1 first row) or `m`, to open Lookup. Below come the favourites in the order you starred them, then everything else, most recent first. Unread chats carry a count pill. A message from someone with no row gives them one just under the favourites, named from an announce if you ever heard one, else `? c0ffee42`. An announce from something that has a row updates its name, hops and age in place without moving it. A NomadNet instance announces both aspects, so it can have a row in both MSG and NET — chattable in MSG, browsable in NET.

| Action | Input |
|---|---|
| Switch MSG/NET/RNSH/RRC tab | Space, `b`, `1`–`4`, or deliberate trackball left/right |
| Select peer/node | Trackball up/down (or `e`/`x`) |
| Open chat / node page / shell (on the first row: open Lookup) | Trackball click (or Enter) |
| Favorite/Unfavorite selected peer/node (nothing on the first row) | Press `f` |
| Lookup: search what was heard, or add by hash, a peer / node / hub / listener | Press `m` |
| Receive an address by sound (in Lookup, empty query) | Press `0` — see [Address by Sound](#address-by-sound-dtmf) |
| Send announce | Press `a` |
| Open setup | Press `s` |
| Ping selected peer (MSG, not shown in the footer; nothing on the first row) | Press `p` |
| Delete selected peer/node (not shown in the footer; nothing on the first row) | Press `d` |
| Lock the device | Hold trackball click (0.7 s), anywhere |
| Unlock the device | Any trackball click |

Favourites stay pinned at the top (starred on v1, under a `PINNED` heading on Pro). There is a maximum of 5 favourites for each type (`peer`, `nomad`, `rrc` and `rnsh`). Chats and messages stay in RAM and are never written to internal flash, so by default only favourites survive a reboot; insert a FAT32 microSD card and enable **Save chats to SD** in Setup to persist chats and media across reboots.

An empty tab shows the first row selected and three centred lines, for example `No chats yet.` / `Pick someone heard, or` / `wait for a message.`

Deleting a peer forgets its chat history and cached media locally; an announce no longer brings it back, but a message or a Lookup pick does. MSG, NET and RNSH hold up to 64 rows each (RRC 16). At the limit the oldest read entry is dropped; one with unread messages only if nothing else is left. A favourite and the chat you have open are never dropped. A change of link keeps your rows, chats and unread counts, and forgets only the routes and the heard counts.

**Lookup** (`m` on any tab, or the first row) searches every address of that tab's kind the node has heard — LXMF peers on MSG, NomadNet nodes on NET, hubs on RRC, listeners on RNSH — not just the rows in the list, but the whole announce cache (up to 768 identities; an address not heard from for 24 hours, with no route and never used, is forgotten, but favourites never are). Its title says what a pick adds: `New chat: name or hash`, `New node: ...`, `New shell: hash`, `New hub: ...`. Type part of a display name (`deej`) or the start of an address (`b90d`); matches list newest first with their hash prefix and age, so two with similar names can be told apart. Move with the trackball, and click or press Enter to pick. On MSG a pick opens the chat, since opening one sends nothing. On NET, RNSH and RRC it adds the row and selects it; opening it (page, shell, hub) is the usual click away, so nothing connects by surprise. Before the clock has synced, entries newly heard sort first and an age that cannot be right is left blank. Backspace on an empty query goes back to the list, and so does tapping another tab. To add something whose announce hasn't reached you — say an address posted as a QR code online — type all 32 hex characters: it is added as `?`, a path request goes out, and the name fills in when the answer arrives instead of hours later at its next announce. Messages typed to a `?` peer are queued and sent once a path is known. On RRC and RNSH the screen also shows your identity hash, for a hub operator or a listener's `-a`.

The footer's hint is `(A)nnc (S)etup (F)av (M)new`. Its right side shows the **selected entry**'s address and hop count when known (`aacf7098 3 hops`; the first 8 hex digits), and is blank on the first row. Pinging sends a probe to the peer's `urns.probe` destination and shows the round-trip time (`ping: 2.4s`); peers must run uP-reticulum with the probe responder enabled to answer.

The navbar shows a clock (`HH:MM`) once the node has adopted mesh time via network time sync.

### NomadNet Browser (NET tab)

Clicking a node on the NET tab opens its `/page/index.mu` over an encrypted Reticulum link and renders the micron markup — headings, colors, dividers and links. Pages larger than one packet arrive as a resource transfer (progress shows in the navbar); over LoRa a multi-KB page can take a while.

| Action | Input |
|---|---|
| Scroll / move cursor | Trackball up/down |
| Page down / up | Space / `b` |
| Jump to top / bottom | `g` / `G` |
| Next / previous link | `n` / `p` |
| Follow link on cursor row | Trackball click (or Enter) |
| Select link on multi-link row / page up & down | Trackball left/right |
| Back (exit at first page) | Backspace |
| Reload page (keeps scroll) | Press `r` |
| Exit to node list | Esc |

When the cursor is on a link the v1 footer shows its position (`link 3/14`). On the Pro e-paper screen, links are marked with dotted underlines, the focused link renders as a tight inverted pill (with no full-row highlight), and the bottom dock shows `[ < Back ] [ ▲ Link ▼ / ▲ N/M ▼ ] [ ↻ Reload / Open ]`. The last few rendered pages are cached, so **Back is instant** instead of re-fetching over LoRa.

v1 limitations: read-only (form fields render as placeholders), pages are capped at 16 KB, and nodes that require identification will time out.

### rnsh Shell (RNSH tab)

The RNSH tab lists [rnsh](https://github.com/acehoss/rnsh) listeners heard via announces; press `m` to look one up or add it by its 32-hex destination hash. Clicking one establishes an encrypted link, identifies your node, exchanges protocol versions, and starts the remote default shell on a pty. Output renders as a **scrolling text log** on a **53×16 grid** (see the font note below) — line-oriented commands (`ls -l`, `ps`, `git log`, `cat`) keep their column layout instead of wrapping; full-screen TUIs (`vim`, `htop`) won't render correctly (ANSI cursor addressing is stripped in this MVP). The listener must authorize your **identity hash** (shown at boot and on the RNSH Lookup screen) via its `-a` flag or `~/.config/rnsh/allowed_identities`, unless it runs `--no-auth`.

| Action | Input |
|---|---|
| Type input | Keyboard |
| Send line (line mode) | Enter |
| Arrow keys → remote | Trackball up/down/left/right |
| Ctrl-C / Ctrl-D / Ctrl-Z | Control-key menu (trackball click) — see below |
| Toggle line ⇄ char mode | Type `~l` + Enter |
| Control-key menu | Trackball click |
| Change font / grid size | Control-key menu → `Font` (click to cycle) |
| Scroll scrollback | Trackball up/down (left/right = page) |
| Disconnect | Type `~.` + Enter |
| Leave after exit | Any key |

**Font and grid.** The shell renders through its own row compositor rather than `tft.text()`, so it is not tied to the 8×16 system grid. Four sizes cycle from the control-key menu, which shows the live grid on the `Font` row and stays open as you click so you can see each one:

| Font | Grid | Notes |
|---|---|---|
| `spleen_6x12` | 53×16 | Default — matches the system font |
| `shell_6x10` | 53×19 | More rows, same width |
| `shell_5x8` | 64×24 | Fits most `ls -l` / `ps aux` output |
| `shell_4x6` | 80×32 | True 80-column; `i`/`l`/`1` get hard to tell apart |

Switching rewraps the local scrollback and sends a `WindowSizeMessage`, so the remote pty reformats to match.

**Line mode** (default) buffers a line locally with echo and sends it on Enter — usable over multi-hop LoRa, where the round-trip per keystroke of char mode would be painful. **Char-at-a-time mode** (`~l`) sends every keystroke raw for programs that need it (tab-completion, editors); it shines over WiFi/TCP. rnsh over LoRa is slow (one ≤417-byte packet per round trip); WiFi/TCP is snappy.

v1 limitations: text-log rendering only (no full-screen TUI — ANSI cursor addressing is stripped, so `bash` tab-completion and multi-line prompts can garble), and one session at a time.

The v1 keyboard cannot send Ctrl combinations, which is why the control-key menu exists rather than being a convenience. Its ESP32-C3 resolves the keyboard layer itself and hands the host one already-resolved ASCII byte, and [its firmware](https://github.com/Xinyuan-LilyGO/T-Deck/blob/master/examples/Keyboard_ESP32C3/Keyboard_ESP32C3.ino) reads the `Alt` key in exactly two hardcoded combinations — `Alt`+`B` (backlight) and `Alt`+`C` (`0x0C`). Every other `Alt` combination arrives as the plain letter. `Sym` does select a second layer, but that layer is the digits and punctuation, which have no other key on this board (`Sym`+`w` is the only way to type `1`), so it cannot carry a shortcut either.

### RRC Rooms (RRC tab)

The RRC tab lists chat-room hubs heard via announces. Clicking one links to it, identifies your node and opens the **hub console** — the hub's MOTD and its room list, rendered as the hub sent them.

Rooms are IRC-style multi-user chat over Reticulum. Sessions are **on-demand**: opening a hub links and identifies, backing out parts and closes, so a room costs airtime only while you are reading it. One room is joined at a time.

Both screens work the same way, and neither binds a letter key:

**click** (or **Enter**, the only way on the T-Deck Pro) opens the list that screen is about · **click again** or **Enter** acts on the highlighted row · **backspace** closes it

| Action | Input |
|---|---|
| Open the room picker (console) | Trackball click |
| Join the highlighted room | Click it in the picker |
| Join by name, or with a key | Picker → `+ join by name...` → type `#room` or `#room secret` |
| Leave the hub | Backspace |
| Open the member list (in a room) | Trackball click (or type `/who`) |
| Mention someone | Click them in the member list — inserts `@nick` |
| Scroll either list | Trackball up/down |
| Leave the room | Backspace on an empty composer |

Opening the picker re-asks the hub for its room list, at most once every 10 seconds, so it shows what the hub has now rather than a snapshot from connect time. That refresh updates the picker only; the list is printed in the console once, on connect. The list can legitimately be empty: `/list` returns only *registered public* rooms, and a hub whose rooms are all on-demand lists none. The picker says which case you are in — `asking hub...` until a reply lands, then `hub lists no public rooms` — and the `+ join by name...` row still reaches any room, listed or not.

The `#` is ours. rrcd has no `#` semantics, so names are shown IRC-style and stripped before they reach the wire; a room a hub genuinely named `#varna` is therefore unreachable from this device.

In a room, each person's `nick>` is drawn in a colour of its own (eight colours, handed out in the order people first speak), so you can see who said what; the message text stays cyan.

Typing a bare `/who` opens the member list rather than asking the hub. The list itself comes from the hub's join/part events, and on every join the T-Deck also asks the hub `/who <room>` once to learn the nicknames — the member list a hub sends with a join is identity hashes only. On a large room that reply can fail: the hub sends it as one unchunked envelope with no size guard, so past roughly thirteen members it overruns the link MDU and nothing arrives; members then show as `?` until they speak. Every other slash command (`/me`, `/topic`, `/whois`, `/list`, …) goes to the hub as usual.

On the **T-Deck Pro**, which has no trackball, `Alt`+`W` is the click.

### Chat Screen

| Action | Input |
|---|---|
| Type message | Keyboard |
| Send message | Enter |
| Navigate messages | Trackball up/down (moves highlight cursor); Pro: alt+E / alt+X |
| Page through history | Trackball left/right; Pro: alt+S / alt+F |
| View image | Click trackball on a highlighted `[image]` line; Pro: alt+W |
| Record voice | Press `0` (empty input); on the Pro `sym`+`0` |
| Open image / play voice on the cursor line | Trackball click, or Enter with an empty input |
| Back to node list | Backspace (empty input) or Escape |

The message input scrolls with a `<` marker so long messages stay visible as
you type, and the bottom bar shows a `[0=rec]` hint when the input is empty.
Only `0` (the Sym+0 mic key) starts a recording, so messages can begin with any
letter. Received `[image NNk]` / `[voice Ns]` markers include the size or
duration, and lead the text of the message rather than replacing it — an
attachment sent with a caption still announces itself. File attachments show
as `[file NAME NNk]`, and anything that arrived but cannot be decoded on board
still gets a marker naming what it is (`[image 40k png]`, `[audio 12k]`), so no
attachment ever arrives silently. An incoming message while you're scrolled up
reading history no longer yanks the view to the bottom.

Message delivery status is shown after each sent message:
- `..` — pending (send in progress)
- `~` — queued: no route yet, or waiting for the next attempt; sends by itself
- `>` — sent, not confirmed yet
- checkmark — delivered: the receiver's proof has arrived (for every message, text or voice)
- `!` — failed: no proof after the retries (about a minute on a fast link, several minutes on slow LoRa settings), or the peer refused it

An unconfirmed message is sent again and its route looked up again before it fails, so a checkmark always means the peer has it. When the outbox is full (8 queued messages) the send is refused with `(outbox full, try again)`. Peers on old µReticulum firmware may not confirm every copy, so a message to them can end on `!` although it arrived.

Highlighting a message with the trackball shows its timestamp in the bottom bar (once mesh time is synced).

### Image Viewing

When a peer sends an image — LXMF `FIELD_IMAGE` (MeshChat's image button, Sideband), or an image carried in `FIELD_FILE_ATTACHMENTS` (MeshChat's file attachment button), which is promoted to a viewable image — it appears as `[image NNk]` in magenta in the chat. Use the trackball to highlight the image line — the hint bar changes to `[click=view]`. Click to open a full-screen view, scaled to fit the panel with its aspect kept and never enlarged. When the photo's orientation differs from the panel's — a landscape photo on the Pro's portrait e-ink, a portrait one on the v1 — it is shown turned 90° so it uses the whole panel; turn the deck to look. `r` turns it back and forth; any other key returns to the chat. The bottom line of the viewer says so.

JPEG and WebP are decoded on-device using the native `tjpgd_fast` (TJpgDec) and `webp_fast` modules with nearest-neighbor scaling. The decoder is chosen from the payload's magic bytes, never from the type string the sender declared — senders label images by MIME subtype, so the same JPEG arrives as `"jpeg"` from MeshChat and `"jpg"` from Sideband. Formats with no decoder on board (PNG, GIF) still show a marker naming the format, and the viewer says so instead of failing blankly. Up to 3 recent images are cached in RAM; older images appear dimmed with a strikethrough once evicted (unless **Save chats to SD** is enabled, in which case they reload lazily from the SD card when opened).

On the T-Deck Pro the decoded image is Floyd-Steinberg dithered down to the e-ink panel's one bit per pixel, so photographs keep their tones as a grain of black and white dots rather than collapsing into silhouettes; the dither runs as a viper-compiled loop, so a full-screen image lands in well under a second before the panel's own refresh.

### Address by Sound (DTMF)

Getting a 32-hex address onto the T-Deck without typing it: play it from a computer as DTMF tones and let the T-Deck's microphone take it down. Works from macOS and Linux with the included script, or from any DTMF generator.

1. On the T-Deck, open **Lookup** (`m`) and press `0` (the Sym+0 mic key) on the empty query. The screen shows *Listening...*.
2. On a Mac, select the address in any app and choose **Services → Transfer via sound**. On Linux, select it and press the key you bound to `dtmf_send.py --selection`. Or anywhere: `python3 tools/dtmf_send.py <hash>`. Setup for each is below.
3. The T-Deck chimes and the address appears in the Lookup query — a heard contact is highlighted, an unheard one offers *Enter: add*. Nothing is added until you press Enter.

**Hold the T-Deck** about 30 cm from the speaker, at a normal volume (~60%). Lying on a desk in its case, the T-Deck's mic path loses 15–25 dB around 1.5–2 kHz — exactly where the A–D DTMF tone (1633 Hz) sits — so hex digits a–d go missing; held in the hand the notch disappears. Listening gives up after 30 s (`0` tries again); pressing any other key cancels, and the character goes into the query after the `0` — so a hash that starts with `0` can still be typed.

The format: the 16 hash bytes plus a CRC-16/CCITT-FALSE, as 36 hex digits, one standard DTMF tone pair per digit (`a`–`d` → `A`–`D`, `e` → `*`, `f` → `#`), 80 ms on / 40 ms off, high tone +3 dB (standard forward twist), played twice (~9 s). There are no start/end markers: `dtmf.py` keeps the last 36 digits and reports the hash the moment their CRC checks out, so it can join mid-way through the first copy. Decoding is eight viper Goertzel filters over 20 ms blocks on the voice-memo capture path — about 6% of a core.

#### Sending from a Mac

`tools/dtmf_send.py` does the work and needs nothing beyond the Python 3 that comes with macOS or Homebrew: `python3 tools/dtmf_send.py <hash>` plays it; with no argument it takes the first 32-hex run from the clipboard. The *Transfer via sound* menu entry is a Shortcuts Quick Action wrapped around it.

**Automatic setup:** `python3 tools/mac/make_shortcut.py` builds and signs the shortcut and opens it — click **Add Shortcut**. It points at `dtmf_send.py` in this checkout, so run it again if you move the repo.

**Manual setup** (same result, if you'd rather build it yourself):

1. Open **Shortcuts** → File → New Shortcut, and name it `Transfer via sound`.
2. Open the details panel (ⓘ): tick **Use as Quick Action** and **Services Menu**; set *Receive* to **Text** from **Quick Actions**.
3. Add the action **Run Shell Script**: Shell `zsh`, Input **Shortcut Input**, Pass Input **to stdin**, and the script
   ```sh
   PY=/opt/homebrew/bin/python3; [ -x "$PY" ] || PY=/usr/bin/python3
   exec "$PY" "/path/to/reticulum-tdeck/tools/dtmf_send.py" --once
   ```
4. Shortcuts → Settings → Advanced → turn on **Allow Running Scripts** (needed either way).

The shortcut plays the address once (~4.5 s); if the T-Deck misses it, just pick the menu entry again. (`dtmf_send.py` on its own plays it twice.)

**Using it:** select a hash anywhere (a chat, a web page, a terminal) → right-click → **Services → Transfer via sound**. Surrounding text is fine — `<a1b2…>` or a whole line — the first 32-hex run is used. For a key instead of the menu: System Settings → Keyboard → Keyboard Shortcuts → Services → Text → *Transfer via sound*.

#### Sending from Linux

The same script runs on Linux. It plays with the first of `pw-play` (PipeWire), `paplay` (PulseAudio), `aplay` (ALSA) or `ffplay` it finds, and reads the clipboard with `wl-paste` (Wayland), `xclip` or `xsel` — install one of each if you have none (e.g. `sudo apt install pulseaudio-utils wl-clipboard` or `alsa-utils xclip`).

```sh
python3 tools/dtmf_send.py a1b2c3d4e5f60718293a4b5c6d7e8f90   # a hash
python3 tools/dtmf_send.py                                     # the clipboard
python3 tools/dtmf_send.py --selection                         # the selected text
python3 tools/dtmf_send.py <hash> --wav hash.wav               # a file to play anywhere
```

**Select-and-press, like the Mac menu:** bind `python3 /path/to/reticulum-tdeck/tools/dtmf_send.py --selection` to a key — GNOME: Settings → Keyboard → View and Customize Shortcuts → Custom Shortcuts → **+**; KDE: System Settings → Shortcuts → Custom Shortcuts → Edit → New → Global Shortcut → Command/URL. Then select a hash anywhere and press the key. (`--selection` reads the X11/Wayland primary selection, i.e. whatever is highlighted; drop it to use the clipboard instead.) Errors show up as a desktop notification via `notify-send` when it is installed.

#### Sending from any other DTMF generator

Any tone generator works — a phone app, a web page, a radio — as long as it plays the right keys at a sensible pace:

- **The keys, not the hash.** The T-Deck expects the hash plus a 4-digit checksum, 36 keys, with `a`–`d` as `A`–`D`, `e` as `*` and `f` as `#`. Get the string with `python3 tools/dtmf_send.py <hash> --digits` (e.g. `3#A1C9*07D2B48AA91*5C07#6B2D1*449A9C`). Enter it twice in a row if you can — the decoder slides along, so the second copy covers anything the first missed.
- **Timing:** tones of 80–100 ms with 40–50 ms gaps. Keys must start at least 100 ms apart (faster is taken for one long tone), and the gap is what separates repeated keys like `AA`. Many generators default to 50/50 ms — right at the limit; slow them down.
- **Level:** loud but not clipping; clipping adds harmonics that confuse `B` and `C`. Our sender plays the high tone 3 dB above the low one; most generators play them equal, which works but makes `A`–`D` the keys most likely to be missed — hold the T-Deck closer.
- **Literal keys:** make sure the tool plays one tone per key. Some "text to DTMF" converters send each character's ASCII code instead (`1` → `049`); test with a single key first.
- Phone keypads have no `A`–`D`, so a dialer can't send hashes containing `a`–`d`; use a generator app that has them.

### Voice Messages

Press `0` (the Sym+0 mic key) with an empty input field to start recording a voice message. Capture starts almost immediately — the ES7210 ADC is primed once at boot and kept clocked, so there is no per-recording warm-up (a "Warming mic..." screen appears only in the rare case the ADC needs re-priming). Start speaking when the screen shows `* Recording *`. The recording screen is deliberately **static** — any display update steals GIL cycles from the capture thread and degrades the audio, so there is no live meter or counter. Press any key to stop and send, Escape/Backspace to cancel; recording stops and sends automatically at the 15 s buffer cap. Voice messages are encoded with **Codec2 3200 bps** and sent via LXMF `FIELD_AUDIO` using link-based (DIRECT) delivery. They are compatible with [meshchat](https://github.com/liamcottle/reticulum-meshchat) and other LXMF clients that support Codec2.

Received voice messages appear as `[voice Ns]` in green in the chat. Highlight with the trackball and click to play. Sent voice messages are marked and playable the same way — the codec2 bytes stay cached locally, so you can hear what actually went out. Codec2 2400 and 3200 bps both decode; Opus and the low-bitrate codec2 modes have no decoder on board, and arrive marked `[audio NNk]` rather than silently vanishing.

#### ES7210 Microphone — Technical Details

Getting usable audio from the T-Deck's ES7210 ADC for Codec2 encoding required solving several hardware and software challenges:

**MicroPython I2S limitations:**
- MicroPython's `machine.I2S` has no MCLK output support — the ESP-IDF I2S peripheral can generate a phase-locked MCLK, but MicroPython hardcodes `mclk = I2S_GPIO_UNUSED`. MCLK is generated via PWM at 4.096 MHz on GPIO 48 as a workaround. This is asynchronous to BCLK/LRCK, causing periodic frame misalignment.
- MicroPython forces stereo mode for I2S RX internally, even when `format=I2S.MONO` is specified. In MONO mode it extracts the **right** channel, but the T-Deck mic is on ADC1 (left channel). The driver uses `format=I2S.STEREO` and extracts the left channel manually.
- The async MCLK causes a `[L, R, 0, 0]` repeating pattern — only every other stereo pair contains valid data. The driver reads at 16 kHz stereo and extracts valid left-channel samples with stride-8 byte offset, yielding 8 kHz mono for Codec2.

**ES7210 register configuration:**
- Register `0x08` must be `0x20` (slave mode). The default `0x00` is master mode — both ESP32 and ES7210 driving BCLK/LRCK causes bus contention and 88% zero samples.
  - **Correction (measured 2026-09-27, not yet applied):** bit 0 of `0x08` is the master/slave bit, so both `0x00` and `0x20` are slave; bits 7:4 are `LRCK_RATE_MODE`. `0x20` (rate mode 2) makes the ADC convert at half the LRCK rate — that, not the async MCLK, is the `[L, R, 0, 0]` pattern below, and the stride-8 extraction then decimates without anti-aliasing (a 6 kHz harmonic measured folding into 2 kHz at −2 dB). `0x10` (rate mode 1, the chip default) gives valid samples in every frame (`[L, ·, L, ·]` at a true 16 kHz) and removes the aliasing; the ES7210's EQ bit made no difference. Adopting it needs `read_mic_chunk` to low-pass before decimating and a boot test of the priming sequence.
- LRCK divider = 256 (registers `0x04`/`0x05`) with 4.096 MHz MCLK gives 16 kHz sample rate.
- PGA gain at maximum (37.5 dB, register value `0x1E`) for the MEMS microphone.
- DLL power down (`0x06 = 0x04`) works better with async PWM MCLK than DLL enabled.

**ADC prime-at-boot / free-run design (measured on hardware):**
- From cold, the ADC outputs pure zeros until it has had ~3 s of *active I2S reads* followed by a clock stop→start "kick" (idle clock runtime alone never wakes it). After a kick, resync time is **nondeterministic** — 0.1 s to 10+ s under identical conditions — which is why the original start-clock-per-recording driver randomly produced silent first recordings.
- Once producing, the ADC stays live indefinitely **as long as its clock keeps running**; stopping the clock resets it within ~5 s.
- Therefore `sound.prime_mic()` runs once at boot (retrying the warm-up+kick until the ADC verifiably produces — a live ADC always shows a noise floor, a dead one reads an exact constant), and the clock is never stopped again. `start_recording` only flushes the stale DMA ring (~0.5 s) — no per-recording warm-up, and one stable sync state keeps recordings consistent with each other. A full re-warm fallback engages automatically (with a "Warming mic..." screen) if the ADC ever wedges.

**Codec2 encoding on ESP32 single-precision float:**
- The ESP32-S3 has no double-precision FPU — all `double` operations are software-emulated (~5x slower).
- Codec2's LPC-to-LSP conversion (`lpc_to_lsp()`) uses Chebyshev polynomial root-finding that fails systematically on single-precision float. The upstream codec2 was designed for x86 `double` precision. Meshtastic's ESP32 port only decodes — encoding was never shipped on ESP32.
- **Fix**: The entire autocorrelation → Levinson-Durbin → bandwidth expansion → LSP root-finding pipeline runs in `double` precision. The Chebyshev polynomial evaluation uses the Clenshaw algorithm in double. The P/Q polynomial arrays and root search variables are all double. An adaptive step size (from Speex) narrows the search grid near interval edges where roots cluster.
- Without this fix: 0/10 LSP roots found → codec2 output is silence or screeching. With the fix: 10/10 roots, 0% failure rate.
- Post-filter is disabled (`lpc_pf = 0`) as it amplifies numerical errors from the remaining single-precision arithmetic in the synthesis path.

**Recording architecture:**
- Mic capture runs on a **separate thread** (`_thread`) on ESP32-S3's second core. The I2S `readinto()` call releases the GIL while waiting for DMA data, so the main async event loop (LoRa polling, keyboard, UI) runs freely on the first core.
- The 240 KB recording buffer (15 seconds at 8 kHz 16-bit) is **pre-allocated at boot** and never freed, preventing heap fragmentation that would block the 39 KB codec2 native module from loading.
- IIR DC offset removal is applied per-sample during capture: `dc = (dc * 31 + sample) >> 5`.

### Setup

Press `s` from the node list (or open `Menu → Setup` on the Pro) to open setup. Navigate with the trackball (or touch/alt-keys on Pro), select with click/tap/Enter, and go back with Backspace. On trackball devices, scrolling never changes values by accident: click (or press Enter) on an adjustable option (Volume, Sleep, Wake, Time zone, or LoRa BW/SF/CR/TX) to enter edit mode (`<value>`), roll to pick a value, and click/Enter to accept or Backspace to cancel.

On the v1 the rows appear in one scrollable list: WiFi, Backbone, LoRa, LoRa cfg, Radio stats, Volume, Keyboard light, Announce, Sleep, Wake, Time zone, Save chats to SD (when a microSD card is inserted), Name, Addr, Id. On the Pro the same rows are grouped under three top category pills — **Radio** (WiFi, Backbone, LoRa, LoRa cfg, Radio stats), **Device** (Volume, Keyboard light, Touch feedback, Announce, Sleep, Wake, Time zone, Save chats to SD), and **ID** (Name, Addr, Id).

**WiFi** — The backbone switch: WiFi on means the TCP backbone link is on. Off: click to scan for networks, select one, enter the password; the deck associates and dials the backbone (the saved host, else the built-in default) by itself, no form in between. The row then says how that goes: the network name alone when the link is up, `name, no server` when the station is up but the link is down (retried every minute while the screen is lit), `name, no network` when the access point has been lost, `connecting...` in between, `off` when the station is down. On (any state but off): click to switch the backbone off — link, station and LoRa back. Because that drops the active backbone link and forgets its routes, it takes a second click (the row says `Enter again to disconnect`); any other key cancels. On the Pro the confirming tap does the same. Only one interface (LoRa or TCP) carries traffic at a time; your rows, chats, unread counts and cached media are kept across the switch (see [Status Bar](#status-bar) for the header icons).

**Backbone** — The server host and access code, as a page: a **Server** group with the **Host** and **Port** rows (pre-filled with the saved link or the default from `tdeck_config.py`), an optional **Access code** group for a server that requires one (see [Interface access codes](#interface-access-codes-ifac)), and **Apply**. Click a text row to type its value; Enter on an empty line clears a code field and keeps the host and the port (a port that is not a number is kept too). Apply saves what was typed; with the backbone up it re-dials the link with the new values, otherwise the values are used at the next WiFi connect.

**LoRa** — The mesh radio: `Online`, or `OFFLINE` with a click to reset it. While online a click only selects the row.

**LoRa cfg** — The radio parameters (frequency, bandwidth, spreading factor, coding rate, TX power), which must match every peer on the mesh, plus the mesh's optional **Access code** (network name and passphrase). *Apply & Save* retunes and re-keys the live radio without a restart; the row itself reports *Applied & saved* or *Apply FAILED*.

**Radio stats** — Live radio and mesh diagnostics: RSSI/SNR, TX/RX counters, CRC errors, listen-before-talk stats, sleep wake counters, uptime, announces sent, battery percentage, and path/identity table sizes.

**Volume** — Adjusts the speaker level (with a confirmation blip); Enter cycles it.

**Keyboard light** — Toggle the keyboard backlight (persisted across boots). On T-Deck v1 this requires keyboard MCU firmware from 2024-12-25 or newer — older shipped keyboards ignore the I2C command (flash [`T-Keyboard_Keyboard_ESP32C3_250620.bin`](https://github.com/Xinyuan-LilyGO/T-Deck/tree/master/firmware) via the internal 6-pin header to enable it); the keyboard-local `Alt+B` shortcut works regardless.

**Touch feedback** (Pro) — Toggle haptic vibration on accepted touches (uses the DRV2605 motor, or blinks the keyboard light if absent).

**Announce** — Toggle periodic auto-announce (every 90 s) on/off. Default is manual (`a`) to conserve airtime.

**Sleep** — Cycle the screen inactivity timeout (10 s / 30 s / 60 s / never). The screen never sleeps mid-transfer, mid-audio, mid-recording or while listening for an address.

**Wake** — What wakes the screen automatically: `msgs` (incoming messages only, the default), `all` (messages and peer announces — the pre-1.4 behaviour, keeps the screen lit on a busy mesh), or `never` (input only).

**Save chats to SD** — Shown when a FAT32 microSD card is inserted (supports both MBR and macOS GPT partition tables). Persists chat histories, delivery status updates, and received/sent images and voice clips to `/sd/tdeck_chats/` with debounced atomic writes, crash recovery, and lazy media reload across reboots.

**Name** — Change the node's display name. Saved to flash and persisted across reboots.

On the v1 the labels of the Setup rows are dim and the values bright (the value is what changes between visits); on the selected row the label is white and the value yellow. The page titles sit two columns in, like the rows.

**Addr** — Your LXMF address, the last-but-one row. Click it to show the address as a **QR code** holding `lxma://<address>:<public key>`, the contact format [Columba](https://github.com/torlando-tech/columba) and [MeshChatX](https://github.com/Quad4-Software/MeshChatX) scan, so a phone can add the T-Deck without anyone typing 32 hex characters. The screen stays on while the code shows (for up to two minutes); backspace goes back. Apps that read only their own format (Ratspeak) or a bare hash (Skywave) will not scan it — type the address there.

**Id** — Your identity hash, the last row. This is what an `rnsh` listener's `-a` list or an RRC hub operator asks for. Not clickable.

Connecting to WiFi or a TCP server no longer freezes the UI — the screen shows `Connecting...` while the work runs in the background, then reports the result.

All settings (WiFi credentials, backbone host/port and access code, LoRa radio parameters and access code, node name, volume, keyboard backlight, touch haptics, auto-announce, sleep timeout, wake policy, time zone, and SD chat persistence) are saved to `/rns/settings.json` and restored on boot. If WiFi was on when the device was last used, it reconnects on startup and dials the backbone.

### Power

Everything the firmware does to make a charge last:

- **Screen timeout.** The display turns off after 10 s of inactivity (30 s / 60 s / never under Setup → Sleep). It never sleeps while a page transfer, audio playback, a voice recording or a DTMF listen is in progress. On both boards the keyboard backlight follows the screen in and out of sleep; on the T-Deck v1 that cuts the display backlight too, while on the Pro the e-ink keeps its last frame for free, so a "sleeping" screen is painted instead.
- **Wake policy.** Any keypress or trackball event wakes the screen. Whether an incoming message or a peer announce also wakes it follows Setup → Wake (messages only by default, or all, or never).
- **Safe first key.** The key that wakes the screen is consumed, not acted on, so waking a deck with Enter never sends the draft in the composer.
- **CPU light sleep.** While the screen is off, on battery and with the WiFi station down, the ESP32 itself sleeps between events. A received LoRa packet wakes it in about a millisecond, so nothing is missed and announces still go out on schedule. A keypress wakes the Pro; the trackball click wakes the v1, whose keyboard cannot raise an interrupt, so the v1 also wakes every 300 ms to poll it. Idle draw on the Pro falls from about 84 mA to the mid-30s, roughly 2.4× the standby time.
- **WiFi only with a job.** A WiFi association cannot survive the chip's sleep, so the station is kept up only while it has something to do: TCP is on (the link is real-time, and the deck stays awake at roughly 55 mA on the Pro, about a day), or the screen is lit. WiFi on means the backbone link, so a station without a link (the server down, the host wrong) is switched off 30 s after the screen goes dark; a lit screen retries the association once a minute and re-dials the link once a minute. The saved WiFi wish and backbone settings are never changed by any of this.
- **What keeps it awake.** TCP on, a USB host on the cable (so the console keeps working; a plain charger only pauses sleep for a few seconds), and anything the screen timeout also waits for. Sleep never interrupts a transfer, playback, recording or DTMF listen.
- **Waiting on the network.** While a stamp search runs (a path request or a link to a peer that asks for one, see [Network stamps](#network-stamps-reticulum-16)) or messages are still waiting for their delivery proof, the deck keeps its full clock and does not light-sleep, so retries and proofs are not delayed. The screen still turns off. Both are bounded: a search times out, and an unconfirmed message fails after its retries.
- **Sleep diagnostics.** Setup → Radio shows a `sleep` row: `l12 k2 t5` counts wakes by cause (LoRa packet, key, timer); `off usb`, `off wifi` and so on name what is currently preventing sleep. `SLEEP_ON_USB = True` in the config file allows sleeping with a cable in, for bench work only, since the USB console drops during every sleep.
- **Idle clock.** Both decks drop the CPU to 80 MHz while the screen is dark and nothing is transferring or waiting on the network, and back to 240 MHz the moment it lights or a transfer starts.
- **Unused hardware off.** The Pro's GPS receiver, which the firmware does not read, is held powered down from boot; its enable line idles on by itself on V1.1 boards.
- **Display bus.** All SPI display writes are skipped while the screen is off, freeing the shared bus for the radio.

### Screen Lock

Holding the trackball click for 0.7 s locks the device from any screen: the screen blanks and every keypress and trackball event is dropped, including the wakes an incoming message or peer announce would normally trigger. The keyboard is still drained in the background so nothing queues up behind the lock. Notification sounds and unread counters keep working, and the radio keeps receiving — only the display and input are shut out. A single click unlocks and repaints — the ball is recessed enough that an accidental press is unlikely, and needing a 0.7 s hold just to see the screen reads as a stuck device. Locking is refused while a voice message is recording.

### Status Bar

The top bar has the battery voltage on the left (or `USB` on external power: the v1 senses its supply rail above 4.3 V, the Pro reads the charger's power-present bit, since its fuel gauge reports the cell, which stops near 4.2 V while charging) and the clock on the right (`--:--` until the time has synced). Next to the clock sit the WiFi icon and the LoRa antenna, WiFi nearest when both show. A plain WiFi icon means the backbone link is carrying traffic, and the antenna steps aside. With a `!` on it the backbone is wanted but not carrying: it is still connecting or out of reach while LoRa carries on beside it, or, with no antenna, a live link lost its server and nothing carries traffic until it reconnects. The antenna adds `snr N` once a packet has been received. A `>>>` shows for 2 s after an announce. While sending, encoding, decoding or playing audio, or receiving a large message (`RX 3/12`), that status is centred on the bar, and so is `FAIL` when the radio is offline with nothing carrying traffic; the `snr` number gives way to either, and `>>>` to a status. The node name is not shown here: it is in Setup and on the splash screen. On the v1 a neon frame borders the body on every screen; on the Pro the layout is borderless e-paper.

The **Radio / Mesh** stats page (Setup → Radio stats) additionally reports uptime, total announces sent this session, and battery percentage, and scrolls when the stats exceed one screen.

## Networking

### LoRa (default)

LoRa is the default interface, active on boot. All Reticulum peers within radio range are discovered automatically via announces.

### TCP over WiFi

The T-Deck can connect to a remote Reticulum node over WiFi using a TCP client interface with HDLC framing. This is useful for bridging to the wider Reticulum network.

The remote node needs a `TCPServerInterface` in its Reticulum config:

```
[[TCP Server Interface]]
  type = TCPServerInterface
  interface_enabled = True
  listen_ip = 0.0.0.0
  listen_port = 4242
```

When WiFi connects the deck dials the backbone and LoRa is stopped (only one interface at a time). Switching WiFi off drops the link and restarts LoRa. A link that loses its server is given 30 s to come back, screen lit or dark; then it is dropped and LoRa carries again, while the station stays (lit) and re-dials once a minute, or is given up too (dark).

### Network stamps (Reticulum 1.6)

Reticulum 1.6 hubs ask for **stamps**, a small proof of work: a 1.6.1 hub checks them and 1.6.2 is expected to enforce them, so an unstamped deck stops being heard through those hubs. The stack handles them by itself:

- **Your announces** carry a stamp. The deck makes one per address the first time, in the background (a few minutes), keeps it in `/rns/stamps` and reuses it from then on; until it exists, announces go out unstamped and one is re-sent when it is ready. It is made on battery too, since without it a deck that is never plugged in stays unfindable through enforcing hubs; `STAMP_ON_BATTERY = False` in `tdeck_config.py` (v1) or `tdeck_pro_config.py` (Pro) makes it only on USB power (read at boot).
- **Path requests** are stamped, and a **link** to a peer that asks for a stamp (MeshChat, for example) gets one before it opens; both take well under a second.
- The ESP32-S3's SHA hardware does the hashing, about 4x faster than software, whenever WiFi is off or connected (not while it is joining).

### Interface access codes (IFAC)

A Reticulum interface can require an access code: with `network_name` and/or `passphrase` set on an interface, every packet on it carries a truncated signature derived from them and is masked, and the other end drops anything that does not verify. It is an access filter, not encryption — Reticulum's end-to-end encryption is unchanged.

The T-Deck can join such a network on either interface (Setup → Backbone, or Setup → LoRa cfg). Both ends must use the same name, passphrase and code size:

| | T-Deck | Reference config |
|---|---|---|
| Network name | `Net` row | `network_name = …` |
| Passphrase | `Pass` row | `passphrase = …` |
| Code size, TCP | `IFAC` row: 64 or 128 bit (default 128) | `ifac_size = 64` / `128` (default 128 for TCP) |
| Code size, LoRa | always 64 bit, no row | `ifac_size = 64` (the RNode default) |

Either the name or the passphrase alone is enough to turn the code on; with both empty the link is plain. A code written into `tdeck_config.py` (`TCP_CONFIG` or `LORA_CONFIG`) is the starting value; once the Setup page has saved one, even a cleared one, the saved value is what the deck uses. A mismatch in any of the three looks like a link that is up but carries nothing — the deck logs the dropped packets at debug level only.

LoRa has no size choice because a full 500 B packet plus a 16 B code does not fit the two-frame RNode split (508 B): short packets would still go through, every resource segment (photos, voice, long messages) would be lost. 8 B is the reference RNode default and the most the frame can carry, so the deck pins it and the urns LoRa interface clamps any larger value.

Each packet in and out costs one Ed25519 signature plus an HKDF mask, roughly 15–20 ms on the ESP32-S3: fine for a private node, noticeable on a busy backbone. The passphrase is stored in `/rns/settings.json` in the clear, as the WiFi password is.

**Why TCP instead of UDP?** The ESP32 cannot reliably receive UDP broadcast packets, even with power saving disabled. TCP provides reliable bidirectional communication.

### Internal RAM budget (and the "no RAM for WiFi" failure that forced the rebuild)

WiFi, the native `.mpy` codecs, and I2S audio all compete for the ESP32-S3's
**internal** DRAM heap (~187 KB usable after IDF/VM overhead) — the 8 MB PSRAM
does not help, because these allocations must be internal (executable IRAM for
native code, DMA-capable for I2S, WiFi driver buffers). Measured costs:

| Consumer | Internal RAM |
|---|---|
| `WLAN(STA_IF)` driver init | ~118 KB |
| `ed25519_fast` .mpy | 45 KB |
| `codec2_fast` .mpy | 40 KB |
| `webp_fast` .mpy | 20 KB |
| `tjpgd_fast` + `bz2_fast` .mpy | 10 KB |
| mic I2S (ibuf 64 KB) | 54 KB |
| speaker I2S (ibuf 16 KB) | 17 KB |

**Fixed 2026-07-23 by the firmware rebuild** — two levers, both required:
1. The five natmods are now **user C modules** (`tools/c_modules/`), compiled
   into the firmware and executing from flash XIP: −114 KB internal. (Freezing
   the `.mpy` files instead is impossible — mpy_ld natmods always carry
   `VIPERRELOC` and `mpy-tool.py --freeze` rejects them.)
2. `CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP=y` + pinned-small buffer counts
   (`tools/board_tdeck/sdkconfig.board`) move WiFi/LWIP buffers to PSRAM.

Before the rebuild the fully-booted app left **~8 KB** internal free and
`network.WLAN()` raised `RuntimeError: Wifi Unknown Error 0x0101`
(`ESP_ERR_NO_MEM`), surfaced in Setup as "no RAM for WiFi". After the
rebuild, with the app running **and WiFi connected**, ~115 KB internal
remains free (135 KB measured at the REPL with the app stopped).

The app partition grew for the built-in modules: factory is now 3 MiB, and
vfs is 1 MiB (`tools/board_tdeck/partitions-tdeck-8MiB.csv`) — flashing this
layout over an older one moves the filesystem (full reflash + restore;
back up `/rns/identity` first).

## Pin Map (T-Deck v1)

| Function | Pin(s) |
|---|---|
| SPI SCK/MOSI | 40, 41 |
| Display CS/DC/BL | 12, 11, 42 |
| LoRa CS/RST/BUSY/DIO1/MISO | 9, 17, 13, 45, 38 |
| MicroSD CS | 39 |
| Keyboard SCL/SDA/PWR | 8, 18, 10 |
| Trackball U/D/L/R/Click | 3, 15, 1, 2, 0 |
| Speaker BCK/WS/DOUT | 7, 5, 6 |
| Mic SCK/LRCK/DIN/MCLK | 47, 21, 14, 48 |
| Battery ADC | 4 |

T-Deck Pro pins (and V1.0 / V1.1 / MAX revision differences) are defined in `tdeck_pro_config.py` and `tdeck_pro_rev.py`.

## Architecture

```
main.py             App entry (tdeck_node.py frozen as main.py)          [frozen in ROM]
tdeck_config.py     v1 pin definitions & radio params (Pro: tdeck_pro_config.py) — on filesystem, user-editable
board.py            Board abstraction (board_tdeck_v1.py / board_tdeck_pro.py)   [frozen in ROM]
ui.py               Async GUI: tabbed node list, chat, browser, settings [frozen in ROM]
ui_pro.py           T-Deck Pro native 1-bit e-paper renderer + touch_ui  [frozen in ROM, Pro]
chat_store.py       Optional microSD chat & media persistence            [frozen in ROM]
power.py            CPU light sleep, idle clock scaling, USB host check  [frozen in ROM]
micron.py           Micron (.mu) markup renderer -> styled span rows     [frozen in ROM]
nomad_browser.py    NomadNet browser: node discovery, page fetch, links  [frozen in ROM]
rnsh_client.py      rnsh remote shell client + rnsh_proto.py, terminal.py[frozen in ROM]
rrc_client.py       RRC multi-user chat + rrc_proto.py, rrc_cbor.py, rrc_ui.py [frozen in ROM]
sound.py            I2S/PDM audio: tones, mic capture, Codec2 playback   [frozen in ROM]
es7210.py           ES7210 ADC microphone driver (v1 I2C config)         [frozen in ROM]
dtmf.py / qr.py     Address transfer by DTMF sound / lxma:// QR code     [frozen in ROM]
lib/spleen_8x16.py  8x16 system font, CP437 + Cyrillic (CP866 slots)     [frozen in ROM]
lib/spleen_6x12.py  6x12 shell font (53x16) + shell_6x10/5x8/4x6 grids   [frozen in ROM]
vendor/uP-reticulum µReticulum stack submodule (urns/, boards, tests)    [frozen in ROM]
st7789 + codecs     Russ Hughes display driver + crypto/audio/image C modules [compiled in firmware]
```

### NomadNet Browser Data Flow

`nomad_browser.py` registers its own transport-level announce observer and
classifies announces by recomputing the destination hash for the
`nomadnetwork.node` aspect from the announced identity — the LXMF peer path is
untouched. A page fetch runs: path request (if needed) → `OutgoingLink` →
`link.request("/page/x.mu")` → response as a single packet or a bz2 resource
transfer → `micron.render()` → styled rows handed to the UI. The link stays
open while browsing the same node and re-establishes transparently after the
remote stale-closes it (~12 min idle). Pages are capped at 16 KB by the
resource receiver.

### Native C Modules — built into the firmware

The firmware image carries these as built-in user C modules (`tools/c_modules/`), not as files, so an M5Launcher install with no filesystem still has them:

| Module | Purpose |
|---|---|
| `ed25519_fast_xtensawin` | Ed25519 / X25519 (~160× pure Python), and the Reticulum 1.6 stamp search (`hashcash`, `x25519_stamp2`, the ESP32-S3 SHA accelerator) |
| `bz2_fast_xtensawin` | BZ2 compression/decompression for message payloads |
| `tjpgd_fast_xtensawin` | JPEG decoder (TJpgDec) to RGB565, with nearest-neighbour scaling |
| `webp_fast_xtensawin` | WebP decoder to RGB565 |
| `codec2_fast_xtensawin` | Codec2 3200/2400 bps voice codec |
| `lowpower` | ESP32 light sleep with GPIO wake and the USB-host check (`power.py`) |
| `pdm_mic` | The Pro's PDM microphone |

The st7789 display driver is built in the same way. A built-in C module normally executes from flash, which measured ~80× slower for Monocypher than a natmod in IRAM; an ldgen fragment (`tools/c_modules/ed25519_fast/linker.lf`) links Monocypher into IRAM instead, so the built-in runs at natmod speed. The algorithm sources come unmodified from the submodule (`vendor/uP-reticulum/tools/natmod/ed25519_fast/`) and from `tools/natmod/` (codec2, tjpgd, webp); `bz2_fast` is one self-contained file in `tools/c_modules/`; `tests/test_frozen_urns.py` checks that the built-in exports every function the urns natmod does. A built-in wins the import search, so a same-named `.mpy` left in `/lib` is never loaded. The natmod `.mpy` builds in `lib/` are only for the manual stock-MicroPython setup (Option C).

### SPI Bus Sharing

Display and LoRa share SPI1 (SCK=40, MOSI=41). Bus arbitration is CS-based only — display CS is deasserted during LoRa operations and vice versa. No SPI reinit at runtime.

### ST7789 C Display Driver

The custom firmware embeds the [Russ Hughes st7789_mpy](https://github.com/russhughes/st7789_mpy) C driver as a `USER_C_MODULE`. This provides DMA-accelerated SPI writes — `fill_rect`, `text`, and `blit_buffer` are 10-50x faster than the pure Python `st7789py` driver.

**Key integration details:**

- **Explicit `init()` required.** Unlike the pure Python driver which initializes in `__init__`, the C driver's constructor does not send the ST7789 init sequence. `tft.init()` must be called after constructing the `ST7789` object. Without this, the display stays blank (backlight on, no pixel data).
- **Fallback mechanism.** `tdeck_node.py` tries `import st7789` (C driver) first, falling back to `import st7789py as st7789` (pure Python). A `_st7789_c` flag tracks which driver loaded so `init()` is only called for the C driver.
- **API compatibility.** The C driver's `text()`, `fill()`, `fill_rect()`, and `blit_buffer()` have identical signatures to the pure Python driver. The `spleen_8x16` (and legacy `vga2_8x16_cp866`) bitmap fonts work with both.
- **GIL behavior.** The C driver holds the Python GIL during SPI transfers (all SPI operations happen in C code). The pure Python driver released the GIL on each `spi.write()` call. This affects concurrent I2S mic recording — see below.

### I2S Mic Buffer and GIL Contention

The C display driver creates a GIL contention issue with mic recording. During display updates, the C driver holds the GIL for 10-30ms while pushing pixel data over SPI. The mic capture thread (running on core 1) cannot acquire the GIL during this time, so it cannot read from the I2S DMA buffer. If the DMA buffer fills up and wraps, captured audio has gaps and pitch artifacts.

**Fix:** The I2S mic DMA buffer (`ibuf`) is set to 65536 bytes (~1 second at 16kHz stereo 16-bit) instead of the original 16384 bytes (256ms). This provides sufficient headroom for the mic DMA to buffer audio during any C driver SPI operation without overflow. The pure Python driver never needed this because each `spi.write()` released the GIL, giving the mic thread regular windows to read.

### Display Optimization

The GUI uses diff-based drawing: a 15-slot cache tracks what's currently on screen. Only changed rows trigger SPI writes, reducing traffic by ~80% on typical redraws. The navbar, footer hints, separator line, and scroll indicator are all cached — scrolling the trackball redraws only the 2 affected rows (old + new cursor position). The trackball uses edge detection (HIGH-to-LOW transitions) to prevent noisy pins from flooding scroll events.

**Row compositor (shell screen).** `tft.text()` and `tft.write()` both issue one `set_window` + SPI transaction **per glyph** — 6 ESP-IDF transactions each, measured at **~210 µs per glyph** on this board. That is what caps the shell at 40 columns via `text()` (which needs a font width that is a multiple of 8) and makes `write()` unusable at 80 columns (565 ms/repaint). `ui._ShellFont` instead composites a whole row into a `framebuf` — 1-bit `MONO_HLSB` glyph views blitted through a 2-entry palette — and pushes it with one `blit_buffer`, collapsing per-glyph window ops into one per row:

| Grid | Path | Full body repaint |
|---|---|---|
| 40×12 (8×16) | `tft.text()` | 137 ms |
| 40×12 (8×16) | compositor | 77 ms |
| 53×16 | compositor | 83 ms |
| 80×32 | compositor | 102 ms |

The same 40×12 screen is **1.8× faster** through the compositor, so the rest of the UI could move onto it too — the win is the rendering path, not the font. Costs ~19 KB (glyph cache + row buffer) while a shell session is open, released on exit. Rows are marked dirty per line index, so a scroll invalidates the screen while static output repaints nothing; the shell also throttles redraws to 120 ms so a burst of LoRa chunks coalesces into one repaint.

### Interface Switching

Only one network interface is active at a time. Switching from LoRa to TCP stops the LoRa radio and deregisters it from Transport. Switching back closes the TCP socket, disconnects WiFi, and re-initializes LoRa. Routes and heard counts are forgotten on each switch, while your peer/node rows, chat history, unread counts, and cached media are kept.

### Settings Persistence

Settings are stored as JSON in `/rns/settings.json` on the device flash. Saved fields: `wifi_ssid`, `wifi_pass`, `wifi_enabled` (the one switch: WiFi on = backbone on), `tcp_host`, `tcp_port`, `tcp_netname`, `tcp_passphrase`, `tcp_ifac_size` (bytes), `node_name`, `lora` (the radio parameters plus `networkname` / `passphrase` when a mesh access code is set), `volume`, `kbd_backlight`, `haptics` (Pro), `auto_announce`, `screen_timeout_ms`, `wake_mode`, `tz_min`, and `save_chats_sd`. On boot, WiFi is restored if it was on in the previous session, and the backbone is dialed with it.

Additionally, the favorites are stored in similar way, just in separate and individual files(`/rns/peers.json`, `/rns/nodes.json`, `/rns/hubs.json` and `/rns/shells.json`). On boot, the favorites are automatically loaded from files.

### SX1262 Notes

- **DC-DC regulator mode** is required for TX (`use_dcdc: True`). The driver defaults to LDO which produces no RF output on the T-Deck.
- **TCXO supply** must be set to 3.3V (`dio3_tcxo_millivolts: 3300`). Without it, modem init fails.
- **Cold-boot init is flaky on the shared SPI bus** — `BUSY timeout` / `OpError 0xf100` errors on the first attempts are normal. The stack hardware-resets the radio and retries (3 attempts at init, then 5 more with backoff from the poll loop); a boot log ending in `LoRa ... recovered on retry N` is a healthy boot.
- **The device re-announces after a recovery** — if the boot announce went out while the radio was still down, the mesh learns the node as soon as the radio comes up (and again after network time sync).

## Firmware Integration Fixes

Issues discovered and fixed when integrating the st7789 C driver into the custom firmware build:

### 1. ST7789 C Driver: Missing `init()` Call

**Symptom:** Display blank after boot — backlight on, no pixels.

**Root cause:** The Russ Hughes C driver's `ST7789()` constructor does not auto-call `init()`. The pure Python `st7789py` driver sends the full ST7789 initialization sequence (SLPOUT, COLMOD, porch control, gamma, INVON, DISPON) inside `__init__`. The C driver defers this to an explicit `init()` method.

**Fix:** Added `tft.init()` after `ST7789()` construction in `tdeck_node.py`, guarded by a `_st7789_c` flag so it's only called for the C driver.

### 2. Frozen String/Bytes Concatenation in Link Handler

**Symptom:** Incoming link requests fail with `TypeError: unsupported types for __add__: 'str', 'bytes'`. Outgoing links and opportunistic messages work fine.

**Root cause:** A multi-line log statement in `link.py` line 91-94 used `+` concatenation to build a debug string. When compiled as frozen bytecode, MicroPython's optimizer evaluates multi-line `+` expressions differently, and one intermediate result triggered a `str + bytes` type error that doesn't occur when the same code runs from `.mpy` bytecode files.

**Fix:** Replaced the `+` concatenation chain with `%` format string interpolation, which handles all types safely:
```python
# Before (fails when frozen):
log("Link request on " + destination.hexhash[:8] + " link_id=" + self.link_id.hex()[:8] + ...)

# After:
_dbg = "Link request on %s link_id=%s mtu=%d ..." % (destination.hexhash[:8], self.link_id.hex()[:8], ...)
log(_dbg, LOG_VERBOSE)
```

### 3. I2S Mic DMA Buffer Overflow During Recording

**Symptom:** Voice recordings have gaps and high-pitched artifacts — patches of voice with stretches of silence.

**Root cause:** The C display driver holds the Python GIL during all SPI operations (10-30ms per draw call). The mic capture thread on core 1 cannot acquire the GIL to read from the I2S DMA buffer during this time. With the original 16 KB I2S buffer (256ms at 16kHz stereo), the buffer overflows during display updates, causing the DMA to wrap and corrupt captured audio.

The pure Python driver never had this issue because each `spi.write()` call released the GIL, giving the mic thread regular windows to read.

**Fix:** Increased the I2S mic DMA buffer from 16 KB to 65 KB (~1 second of buffering). This provides sufficient headroom for the DMA to accumulate audio during any C driver GIL hold without overflow.

```python
# sound.py — I2S mic init
ibuf=65536,  # 1s buffer — C display driver holds GIL during SPI
```

### 4. C Driver UTF-8 Font Rendering for Chars > 0x7F

**Symptom:** The `√` delivery checkmark (`\xfb` in the vga2_8x16 bitmap font) renders as two wrong characters.

**Root cause:** The C driver's `text()` method receives Python strings via `mp_obj_str_get_str()`, which returns UTF-8 encoded C strings. Characters above 0x7F (like `\xfb` = U+00FB) become multi-byte UTF-8 sequences (`0xC3 0xBB`). The rendering loop then treats each UTF-8 byte as a separate character index into the font bitmap, producing two wrong glyphs.

The pure Python driver doesn't have this issue because Python's `ord()` correctly returns the single integer 0xFB for indexing.

**Fix:** Added a `_tb()` helper in `ui.py` that converts strings to raw bytes via `ord()` before passing to `tft.text()`. The C driver has a separate code path for `bytes` arguments that reads raw byte values without UTF-8 interpretation. MicroPython lacks a `latin-1` codec (`str.encode('latin-1')` silently falls back to UTF-8), so the conversion must be done manually.

```python
@staticmethod
def _tb(text):
    """Convert text to bytes for C display driver."""
    return bytes([ord(c) for c in text]) if isinstance(text, str) else text
```

Applied to all `tft.text()` calls that may contain chars > 0x7F (the full chat row draw and the colored status suffix overlay).

*Since extended:* `_tb()` now also transcodes Cyrillic codepoints into the `vga2_8x16_cp866` font's glyph slots (unmapped codepoints render as `?`) — see the Cyrillic display support note at the top.

## Building the Firmware

The pre-built `tdeck_firmware.bin` bundles everything into a single flashable image. To rebuild it from source:

### Prerequisites

```bash
brew install cmake ninja dfu-util    # macOS
pip install esptool littlefs-python
```

`littlefs-python` is only needed for the single-flash `tdeck_firmware.bin`; without it the build still emits the three-part flash set and just skips the merge.

The following prerequisites may also be needed(example for Debian):
```bash
sudo apt install libreadline-dev liblzma-dev libbz2-dev libsqlite3-dev python3-tk tk-dev
```

### Build

```bash
cd tools && bash build_firmware.sh
```

First build takes ~20 minutes (clones ESP-IDF v5.2.3 + MicroPython v1.24.1 + st7789_mpy, installs Xtensa toolchain). Subsequent builds take ~30 seconds.

The script:
1. Clones and installs ESP-IDF v5.2.3 with ESP32-S3 toolchain
2. Clones MicroPython v1.24.1 and builds `mpy-cross` (with `-Wno-error=gnu-folding-constant` for Apple Clang compatibility)
3. Clones [Russ Hughes st7789_mpy](https://github.com/russhughes/st7789_mpy) C display driver
4. Fetches all required submodules (berkeley-db, micropython-lib, tinyusb, micro-ecc, bt/lib_esp32c3_family)
5. Builds MicroPython for `ESP32_GENERIC_S3` with `SPIRAM_OCT` variant and st7789 as `USER_C_MODULE`
6. Freezes Python modules via `tdeck_manifest.py`
7. Builds the VFS image (`vfs.bin`) via `tools/build_vfs.py` — `tdeck_config.py` and `logo.jpg` on v1, or `tdeck_pro_config.py` on Pro (`main.py` is frozen in ROM)
8. Merges bootloader + partition table + app + VFS into a single `tdeck_firmware.bin` (or `tdeck_pro_firmware.bin`) using `esptool merge_bin`

The filesystem is **littlefs2**, not FAT, despite the partition table's `fat` subtype column: MicroPython's `inisetup.setup()` formats a partition labelled `vfs` as littlefs2 and only reaches for `VfsFat` on the label `ffat`. Shipping littlefs2 means a flashed device and one that formatted its own filesystem are identical; `_boot.py` autodetects on mount either way. `build_vfs.py` reads its geometry straight from the partition table, since that table has already moved once.

### Firmware Image Layout

| Offset | Contents | Size |
|---|---|---|
| `0x000000` | Bootloader | 19 KB |
| `0x008000` | Partition table | 3 KB |
| `0x010000` | MicroPython app (frozen modules + st7789 and codec/crypto/power C modules) | ~1.9–2.0 MB (3 MB partition) |
| `0x300000` | littlefs2 VFS (`tdeck_config.py` + `logo.jpg` on v1; `tdeck_pro_config.py` on Pro) | 1 MB |

Total image: 4 MB (matches the partition layout; the flash chip is physically 16 MB).

The factory partition grew 2 MB → 3 MB when the five natmods became built-in C modules. The VFS went the other way, 5 MB → 1 MB: nothing is persisted on internal flash except the board config (plus `logo.jpg` on v1) and `/rns`, whose only growing member is `known_destinations.json` (~210 KB at the 768-entry cap) — a running device measures ~128 KB used. Chats and received media are never written to internal flash (when **Save chats to SD** is enabled, they are stored on `/sd/tdeck_chats/` instead). The smaller table leaves 4 MB more for the other firmware an M5Launcher user has installed, and halves the download. Moving that table again relocates the filesystem: a full reflash and FS repopulation, so back up `/rns/identity` first.

### Frozen Module Manifest (`tdeck_manifest.py`)

Modules frozen into the firmware ROM (not editable without rebuild):

| Module | Purpose |
|---|---|
| `main.py` (`tdeck_node.py`) | App entry point — hardware init, Reticulum/LXMF setup, async event loop |
| `splash_logo.py` | Generated 1-bit boot splash bitmap from `splash_logo.pbm` |
| `board.py`, `board_id.py`, `board_tdeck_v1.py` / `board_tdeck_pro.py` | Board abstraction & hardware init (`tdeck_pro_rev.py`, `board_geometry.py`, e-ink/touch/keyboard/haptics/fuel-gauge drivers on Pro) |
| `ui.py` (+ `ui_pro.py`, `touch_ui.py`, `touch_gestures.py` on Pro) | GUI state machine, cached drawing, browser page view, image viewer, Pro e-paper UI & touch |
| `chat_store.py`, `sdcard.py` | Optional microSD chat/media persistence and FAT32 SD card driver |
| `power.py`, `supervise.py` | ESP32 light sleep, idle clock scaling, task watchdog |
| `micron.py`, `nomad_browser.py` | Micron markup renderer and NomadNet browser controller |
| `rnsh_proto.py`, `rnsh_client.py`, `terminal.py` | Remote shell wire protocol, session controller, scrolling terminal |
| `rrc_cbor.py`, `rrc_proto.py`, `rrc_client.py`, `rrc_ui.py` | RRC multi-user chat room stack and UI |
| `sound.py`, `es7210.py`, `dtmf.py`, `qr.py` | I2S/PDM audio, ES7210 mic driver, DTMF address transfer, QR encoder |
| `lora_boards.py`, `adc_reader.py` | LoRa board pinout presets & battery ADC reader (from submodule) |
| `spleen_8x16.py`, `vga2_8x16_cp866.py` | 8×16 system font (Spleen CP437+CP866) + legacy VGA fallback |
| `spleen_6x12.py`, `shell_6x10.py`, `shell_5x8.py`, `shell_4x6.py` | Shell terminal grids — 53×16 / 53×19 / 64×24 / 80×32 |
| `lora/` | Vendored micropython-lib SX1262 LoRa radio driver |
| `urns/` | Full µReticulum stack — transport, LXMF, Reticulum 1.6 stamps, crypto, interfaces |

Frozen as a **fallback** and also shipped on the filesystem (filesystem copy shadows ROM, so it stays user-editable):

| File | Purpose |
|---|---|
| `tdeck_config.py` (v1) / `tdeck_pro_config.py` (Pro) | Pin definitions, radio defaults, TCP config, node name, Pro hardware flags |

### VFS Filesystem Contents

Files on the littlefs2 filesystem partition (editable via `mpremote`):

| File | Board | Purpose |
|---|---|---|
| `tdeck_config.py` | T-Deck v1 / Plus | User-editable hardware and radio config |
| `logo.jpg` | T-Deck v1 / Plus | Colour splash screen image |
| `tdeck_pro_config.py` | T-Deck Pro | User-editable Pro hardware and radio config |

That is the whole filesystem. Everything else is in the app image: `main.py` is frozen in ROM so app-only updates stay in sync with frozen modules, the codec/crypto/power/PDM modules are built-in C modules, and every pure-Python import — including the third-party SX1262 driver — is frozen in ROM.

**Adding an import means editing `tools/tdeck_manifest.py`.** Nothing on the VFS shadows a missing module any more, so a module that is neither frozen nor built in gives a device that boots and then fails at first use — which is exactly how the LoRa driver went missing once. The `lora` / `lora-sx126x` / `lora-sync` packages used to arrive via `mip install` and live in `/lib/lora`; they are now vendored in `lib/lora` and frozen with the rest (see `lib/lora/UPSTREAM.md`).

### Build Options

```bash
bash build_firmware.sh              # T-Deck v1 / Plus full build (frozen modules + VFS)
bash build_firmware.sh --pro        # T-Deck Pro full build (quad PSRAM, e-ink, touch + VFS)
bash build_firmware.sh --no-freeze  # st7789 C driver only, no frozen modules
```

### Why Not Freeze Natmods?

MicroPython's freeze system compiles `.py` files to bytecode and embeds them in ROM. Natmod `.mpy` files contain **native Xtensa machine code** (compiled C), not bytecode — they are loaded by the dynamic linker at runtime and cannot be frozen. That is why the custom firmware compiles them as **built-in user C modules** (`tools/c_modules/`), leaving the `.mpy` natmods in `lib/` only for Option C (manual setup on stock MicroPython).

### Natmod IRAM and Soft Reboots (Option C / stock MicroPython)

When loading `.mpy` natmods on stock MicroPython (not applicable to the pre-built firmware, which compiles them as built-in C modules), natmod machine code is loaded into **IRAM** (`heap_caps` EXEC allocations) — a small executable pool separate from the 8 MB PSRAM heap. A **soft reboot** (Ctrl-D, Thonny Stop/Restart) resets the Python heap but never frees those IRAM blocks, so each soft-rebooted session leaks ~100 KB of the pool.

`main.py` handles this two ways:

1. **Codec2 loads first.** The largest natmod (~40 KB, needs one contiguous block) is imported at the very top of `main.py`, before the splash-screen JPEG decoder and the crypto modules fragment the pool. One leaked session's leftovers still fit the full natmod set this way — a single soft reboot costs nothing.
2. **Self-heal backstop.** After enough consecutive soft reboots the pool genuinely runs out; the codec2 import then fails with `MemoryError` and the device **hard-resets itself once** (within a second of boot, before display/radio bring-up) to reclaim all leaked IRAM. An RTC-memory flag prevents a reset loop. In an IDE this appears as a brief early disconnect labeled `Codec2 IRAM exhausted (soft-reboot natmod leak) — hard resetting` — reconnect and the session is clean.

A power cycle or reset button always starts with a full pool.

## Files

### App Files

| File | Location | Description |
|---|---|---|
| `tdeck_node.py` | Frozen in ROM (as `main.py`) | Main app — hardware init, Reticulum/LXMF setup, async event loop |
| `tdeck_config.py` | Filesystem (+ frozen fallback) | T-Deck v1 pin definitions, radio config, and TCP config |
| `tdeck_pro_config.py` | Filesystem (+ frozen fallback, Pro) | T-Deck Pro pin definitions, revision/audio auto-detect flags, radio & TCP config |
| `board.py`, `board_id.py`, `board_tdeck_v1.py`, `board_tdeck_pro.py`, `tdeck_pro_rev.py`, `board_geometry_tdeck_pro.py` | Frozen in ROM | Board abstraction layer, Pro revision detection, and panel geometry |
| `ui.py` | Frozen in ROM | GUI state machine with cached drawing, tabbed node list, chat, browser, image viewer |
| `ui_pro.py`, `touch_ui.py`, `touch_gestures.py` | Frozen in ROM (Pro) | Dedicated 1-bit e-paper renderer, touch hit-testing, sheets, and drag/swipe gestures |
| `chat_store.py`, `lib/sdcard.py` | Frozen in ROM | Optional microSD chat/media persistence and FAT32 SD card driver |
| `power.py`, `supervise.py` | Frozen in ROM | CPU light sleep, idle clock scaling, USB host detection, and task watchdog |
| `micron.py` | Frozen in ROM | Micron (`.mu`) renderer — headings, colors, links, wrap to styled rows |
| `nomad_browser.py` | Frozen in ROM | NomadNet browser controller — announce capture, link/fetch state machine, history |
| `rnsh_client.py` | Frozen in ROM | rnsh session controller — listener discovery, handshake state machine, stdin/stdout pump |
| `rnsh_proto.py` | Frozen in ROM | rnsh wire messages (7 Channel message classes, protocol v1) |
| `rrc_client.py`, `rrc_proto.py`, `rrc_cbor.py`, `rrc_ui.py` | Frozen in ROM | RRC multi-user chat room client, CBOR wire protocol, and hub/room UI |
| `terminal.py` | Frozen in ROM | Scrolling text-log terminal — CR/LF/BS/TAB, ANSI-strip, incremental UTF-8, scrollback |
| `sound.py` | Frozen in ROM | I2S/PDM audio: tones, mic capture (ES7210 / PDM), Codec2 playback |
| `es7210.py` | Frozen in ROM | ES7210 ADC mic driver — I2C register config, gain, slave mode (v1) |
| `qr.py` | Frozen in ROM | QR encoder for the Setup → Addr contact code — one symbol only (version 8, level L, byte mode), pure Python |
| `dtmf.py` | Frozen in ROM | DTMF receiver for addresses played by `tools/dtmf_send.py` — viper Goertzel, digit voting, CRC-16 |
| `splash_logo.pbm` | Frozen in ROM (as `splash_logo.py`) | 1-bit boot splash logo embedded into both v1 and Pro firmware |
| `lib/eink_gdeq031t10.py`, `eink_shim.py`, `tca8418.py`, `cst328.py`, `drv2605.py`, `bq27220.py` | Frozen in ROM (Pro) | T-Deck Pro e-ink panel, 1-bit shim, keyboard, capacitive touch, haptics, and fuel-gauge drivers |
| `lib/st7789py.py` | Option C only (`/lib`, as `.mpy`) | Pure Python ST7789 driver (fallback if C driver unavailable) |
| `lib/spleen_8x16.py` | Frozen in ROM | **System font** (8x16, 40 columns) — Spleen, BSD-2, in the CP437+CP866 slot layout; generated by `tools/gen_shell_font.py` |
| `lib/spleen_6x12.py` | Frozen in ROM | Shell font (6x12 → 53×16), default for the rnsh screen |
| `lib/shell_6x10.py`, `shell_5x8.py`, `shell_4x6.py` | Frozen in ROM | Denser shell grids (53×19 / 64×24 / 80×32) — X11 misc-fixed, public domain |
| `lib/shell_6x12.py` | Repo only | misc-fixed 6x12 — the `--fallback` source when regenerating `spleen_6x12` |
| `lib/vga2_8x16_cp866.py` | Frozen in ROM | Previous system font (VGA ROM + Cyrillic) — kept as the one-line revert and as `gen_shell_font.py`'s fallback source |
| `lib/vga2_8x16.py` | Repo only | Original CP437 font — kept as `gen_cp866_font.py`'s base input |
| `tests/` | Repo only | Host-side (CPython) test suite covering UI (v1 & Pro), touch, NomadNet, RNSH, RRC, SD chat store, power, IFAC, stamps, DTMF, QR, image viewer, and drivers |
| `vendor/uP-reticulum/` | Git submodule | The full µReticulum stack (urns/), board presets, adc_reader, and host test suite — [uP-reticulum](https://github.com/varna9000/micropython-reticulum). All former T-Deck patches are upstreamed; see `TDECK-PATCHES.md` for the update procedure |
| `lora_boards.py` (submodule) | Frozen in ROM | Board pinout presets (`tdeck_v1_sx1262`, `tdeck_pro_sx1262`) |
| `adc_reader.py` (submodule) | Frozen in ROM | Battery voltage via board-declared ADC pin + divider |

### Native Modules

Built into the app image as user C modules (`tools/c_modules/`). The `.mpy`
files below are the natmod builds of the same code, kept for the manual-setup
path on stock MicroPython.

| File | Description |
|---|---|
| `lib/ed25519_fast_xtensawin.mpy` | Native Ed25519 crypto module |
| `lib/bz2_fast_xtensawin.mpy` | Native BZ2 compression module |
| `lib/tjpgd_fast_xtensawin.mpy` | Native JPEG decoder (TJpgDec) |
| `lib/codec2_fast_xtensawin.mpy` | Native Codec2 voice codec |
| `lib/webp_fast_xtensawin.mpy` | Native WebP image decoder |

### Radio Driver

| File | Description |
|---|---|
| `lib/lora/` | SX1262 driver — micropython-lib `lora` + `lora-sx126x` + `lora-sync`, vendored verbatim and frozen in ROM; provenance and update steps in `lib/lora/UPSTREAM.md` |

### Build Tools

| File | Description |
|---|---|
| `tools/build_firmware.sh` | Builds custom MicroPython firmware with st7789 C driver + frozen modules |
| `tools/flash_tdeck.sh` | Flashes firmware + uploads natmod files via mpremote |
| `tools/tdeck_manifest.py` | MicroPython frozen module manifest |
| `tools/render_v1.py`, `tools/render_pro.py` | Render the Setup pages on the host with the real `ui.py` and fonts (colour LCD / 1-bit e-ink), to look at a layout before flashing |
| `tools/dtmf_send.py` | Plays a 32-hex address as DTMF for the T-Deck's Lookup → `0` — macOS and Linux, stdlib only; `--wav` writes a file, `--digits` prints the keys for another generator |
| `tools/mac/make_shortcut.py` | Builds, signs and imports the macOS *Transfer via sound* Quick Action |
| `tools/gen_cp866_font.py` | Regenerates the legacy VGA Cyrillic font from the CP437 base + a BDF source |
| `tools/gen_shell_font.py` | Converts any ≤8px-wide BDF into a font module in the CP437+CP866 slot layout (system or shell); `--fallback` fills slots the BDF lacks from another font |
| `tools/natmod/tjpgd_fast/` | TJpgDec native module source + Makefile |
| `tools/natmod/codec2_fast/` | Codec2 native module source + Makefile |
| `tools/natmod/webp_fast/` | WebP native module source + Makefile |
