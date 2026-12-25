# U2C Firmware Toolkit

<p align="center">
  <a href="https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit/releases/latest"><img src="https://img.shields.io/github/v/release/arithon-f/8bitdo-ultimate-2c-toolkit" alt="Latest release"></a>
  <a href="https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit/releases"><img src="https://img.shields.io/github/downloads/arithon-f/8bitdo-ultimate-2c-toolkit/total" alt="Downloads"></a>
  <img src="https://img.shields.io/badge/platform-macOS%2014%2B%20%7C%20Linux-blue" alt="macOS 14 or later">
  <img src="https://img.shields.io/github/license/arithon-f/8bitdo-ultimate-2c-toolkit" alt="GPL-3.0 license">
</p>

<p align="center">
  <img src="docs/images/firmware.png" alt="The Firmware tab, showing firmware 1.09 with its tweaks and their names next to the backup and restore steps" width="420">
  <img src="docs/images/diagnostics.png" alt="The Diagnostics tab, testing a controller over Bluetooth and showing its battery level" width="420">
</p>

Make your **8BitDo Ultimate 2C Wireless** controller work on a Mac the way an Xbox controller does.

Out of the box, macOS and most Mac games don't recognize the Ultimate 2C as a game controller. This app fixes that by cable, over Bluetooth and through the controller's **2.4 GHz dongle**. It also adds vibration over Bluetooth, lets you adjust the sticks, buttons and light, and can put everything back the way it was.

It does this by updating the firmware, the software that runs inside the controller and the dongle. The changes stay in them, so your Mac needs no drivers and the app doesn't have to be open while you play.

> **This is a vibe-coded project, written with an AI assistant (Opus 5.5). There's no warranty, and you use it at your own risk.** Installing modified firmware probably voids the controller's and the dongle's warranty. Please read the [full disclaimer](DISCLAIMER.md) and the [safeguards](SAFEGUARDS.md) before using it. Not affiliated with or endorsed by 8BitDo.

## What you need

- An **8BitDo Ultimate 2C Wireless** on **firmware 1.09**. Its dongle, if you use it, needs **firmware 1.03**. A new dongle can come with 1.00, so update it with 8BitDo's own updater first.
- A Mac with **macOS 14 or later**, Apple silicon or Intel, or a computer with **Linux**.
- A USB cable that carries data.

Other models, including the Ultimate 2C Wired, aren't supported. The app checks the model and the firmware, and won't install on anything else.

## What it does

The app starts from 8BitDo's own firmware and adds the changes you choose, called *tweaks*.

**Playing**

- **Works like an Xbox controller**, by cable, over Bluetooth and through the dongle. Over Bluetooth, that includes the iPhone.
- **Vibrates over Bluetooth**, which the original firmware doesn't allow.
- **Smoother sticks.** Slow movements follow your thumb instead of advancing in small jumps, which helps you aim.
- **Fewer interruptions.** The controller no longer turns itself off while you play with only the sticks, and it goes back to Bluetooth as soon as you unplug the cable.
- **Up to four Bluetooth devices** (optional). Keep it paired with your Mac and your phone, for example, and choose one by holding Home and a direction on the D-pad as you turn it on.

**Making it yours**

- **Sticks, triggers and buttons.** Adjust the dead zones and ranges, change what each button does, and give the extra L4 and R4 buttons a job.
- **Vibration, light and power.** Set how strong the vibration is, how bright the ring around the Home button is, and how long the controller waits before turning off.
- **Names.** Choose the name your devices show for the controller and the dongle.

**Battery**

- **A more accurate percentage**, based on how long a real controller took to run down.
- **Low battery alerts.** The ring breathes when about 2 hours are left, and the controller vibrates at about 30 minutes.
- **The level on your Mac**, in the app and, if you like, in the menu bar while the app is open.

**Looking after it**

- **Back up and restore.** Save a full copy of the controller or the dongle, and go back to it or to 8BitDo's original firmware whenever you want.
- **Test the controller**: every button, stick and trigger, and the vibration.

There are also optional tweaks for faster input, sticks without any filter, a longer or shorter press of Home to turn the controller off, and long vibrations and a gamepad mode for Android. Some have drawbacks, which the app shows next to them. [What the tweaks do](docs/tweaks.md) covers every one in detail.

## Install on a Mac

1. **Download** the app from the [latest release](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit/releases/latest) and unzip it. Choose the file ending in `arm64` for a Mac with Apple silicon (M1 or later), or `x86_64` for an Intel Mac. The Intel version hasn't been tried on a real Intel Mac yet.
2. **Open it.** The app isn't signed, so macOS blocks it the first time. Go to **System Settings → Privacy & Security**, scroll to the message about the app and click **Open Anyway**.
3. **Allow Input Monitoring** when macOS asks. The app needs it to talk to the controller and the dongle.

If macOS still won't open it, see the [FAQ](docs/faq.md#macos-wont-open-the-app).

<details>
<summary>Install with Homebrew, or run it from source</summary>

[Homebrew](https://github.com/arithon-f/homebrew-tap) replaces step 1:

```sh
# the app
brew trust --cask arithon-f/tap/firmware-toolkit
brew install --cask arithon-f/tap/firmware-toolkit
# the command line only
brew install arithon-f/tap/firmware-toolkit
```

From source, with Python 3.12 or later:

```sh
# the app, in your browser
python3 -m u2c_customfw.web
# the command line
python3 -m u2c_customfw --help
```

The command-line tool and the Python package keep the project's first name, `u2c-customfw`.

</details>

## Install on Linux

Download the source code, run `./install-linux.sh` in its folder and reconnect the controller or the dongle. Then start the app, which opens in your browser:

```sh
.venv/bin/python -m u2c_customfw.web
```

Linux support is tested by the community, and some connection modes need an extra driver. The [Linux guide](docs/linux.md) explains both.

## Windows, Steam Deck, ChromeOS and Android

This app doesn't run on them, but [8bit-modkit](https://padok.github.io/8bit-modkit/) does. It's a version of this toolkit that works in Chrome, Edge and other Chromium browsers, with nothing to install. [padok](https://github.com/padok) maintains it independently ([source code](https://github.com/padok/8bit-modkit)).

## Use

Connect the controller by cable and open the app.

1. **Back up.** The app needs a backup before it changes anything. Keep the file private, because it includes your controller's Bluetooth pairing keys.
2. **Install tweaks.** Choose the ones you want, click *Check First*, then *Install Tweaks…*. Leave the cable connected until it finishes and the controller restarts.
3. **Pair it again.** If you changed a Bluetooth tweak or the Bluetooth name, remove the controller from your Mac's Bluetooth settings and pair it again.
4. **Adjust it** in the Settings tab. You'll feel each change at once, and *Save to Controller* keeps them.

To go back, use **Restore** with your backup or the original firmware.

**For the dongle**, turn the controller off and plug in the dongle on its own. Then back up, install and restore the same way.

The **Help** button in the app explains each step and each tweak, and the [FAQ](docs/faq.md) covers the usual problems.

## Documentation

**Using the app**

- [FAQ](docs/faq.md): installing, pairing, vibration, battery and compatibility.
- [Tweaks](docs/tweaks.md): what each one changes.
- [Settings](docs/settings.md): everything you can adjust without reinstalling.
- [Diagnostics](docs/diagnostics.md): the controller test, the battery log and problem reports.
- [Linux](docs/linux.md): installing and using the app on Linux.
- [Safeguards](SAFEGUARDS.md): what the app checks before and while it writes.

**How it works, and contributing**

- [Contributing](CONTRIBUTING.md): how to report a problem or send a change.
- [Firmware notes](docs/firmware-notes.md): how the firmware is laid out and updated.
- [Bluetooth and rumble](docs/bluetooth-and-rumble.md): how the Xbox identity and the vibration work.
- [Firmware source](firmware-src/README.md): the code the tweaks add, and how to rebuild it.
- [Validation](docs/validation.md): what was checked on real controllers and dongles, version by version.
- [Porting](docs/porting.md): supporting other operating systems.
- [Releasing](docs/releasing.md): publishing a new version.

## Other projects

Other projects build on this toolkit or reached the same goal on their own, and these are worth a look:

- **[JehuAlv/Pad8Lab](https://github.com/JehuAlv/Pad8Lab)** is a Windows 11 app based on this toolkit, with the Xbox identity, Bluetooth rumble and finer stick movement.
- **[vomba/8bitdo-ultimate-2c-apple](https://github.com/vomba/8bitdo-ultimate-2c-apple)** makes Apple devices recognize the controller with a much smaller change, just six bytes, and without rumble. Its owner reports that it also works on Apple TV.
- **[Crazyawk/8bitdo-ultimate2c-macos-rumble](https://github.com/Crazyawk/8bitdo-ultimate2c-macos-rumble)** brings Bluetooth rumble to Windows games running in CrossOver.
- **[lodo4nik/8bitdo-sdl-macos-fix](https://github.com/lodo4nik/8bitdo-sdl-macos-fix)** helps CrossOver and some Mac games (those that use SDL) recognize the controller without touching its firmware.
- **[amirreza225/8bitdo-ultimate-2c-mac](https://github.com/amirreza225/8bitdo-ultimate-2c-mac)** makes the Ultimate 2C **Wired** work in Chrome and Amazon Luna, with a browser extension. This app doesn't support that model.

## Credits

This project builds on the reverse engineering of [jgus-org/8bitdo-2c-re-flake](https://github.com/jgus-org/8bitdo-2c-re-flake), the Xbox Series X|S descriptor captured by [xpadneo](https://github.com/atar-axis/xpadneo), the Home ring method of [supercypok/ultimate2c-ring](https://github.com/supercypok/ultimate2c-ring), and notes from [Crazyawk](https://github.com/Crazyawk/8bitdo-ultimate2c-macos-rumble), [vomba](https://github.com/vomba/8bitdo-ultimate-2c-apple) and [MoridaDE](https://github.com/MoridaDE/8bitdo-2c-battery-tray). No code was copied. [CREDITS.md](CREDITS.md) says what came from each.

## License

GPL-3.0-or-later; see `LICENSE`. 8BitDo firmware is not included in this repository. Not affiliated with or endorsed by 8BitDo.
