# Bodycount • More Bodies Edition for Linux

**Version 0.1.3** adds a game language selector to the launcher. Choose Auto or one of the five supported languages in Settings.
To update, close the game and launcher, back up `hdd/` and `settings.toml`, then extract the archive over your existing installation.
Choose **Prepare game** or run `./Bodycount.sh --prepare` once to refresh the menus using your installed files.

This native x86-64-v2 test build uses Vulkan. It includes the host, setup tools, a local compiler, and third-party notices in `licenses/`. Provide your own complete Bodycount disc or ISO and the matching Title Update 1 ZIP for media ID `41DAC51E`. No disc files, title update, compiled game module, or collected shaders are included.

## Install

Use a writable Linux filesystem with executable files enabled. Allow at least 9 GB of free space in addition to the archive and your source files. Extract into an empty directory with `tar -xzf Bodycount-More-Bodies-Edition-Linux-x86_64.tar.gz`. Open the directory containing `Bodycount.sh`.

The build targets Ubuntu 22.04 or a compatible desktop with glibc 2.35 or newer, libstdc++, a Vulkan 1.3 driver and Python 3.10 or newer. The graphical launcher uses GTK 3 and PyGObject. Install the librsvg GdkPixbuf loader for the animated artwork. On Ubuntu the desktop packages include `python3-gi`, `gir1.2-gtk-3.0` and `librsvg2-common`.

Place your ISO and Title Update 1 ZIP or raw update in `assets/`. Run `./Bodycount.sh` and choose **Install** to verify both files. When both pass, choose **Install** again to begin setup. For other locations, an extracted disc or multiple matching copies, select the sources in **Game files**. The first install builds Bodycount.so locally. This can take several minutes. Use the in-game Options menu for graphics, sound and controls.

The launcher plays the original muted title background from your installed disc. It can also read the movie before setup from a supported ISO placed in `assets/`. It checks the movie and caches just that file in `cache/launcher/`. Reduced motion shows a still frame. The built-in artwork remains available without the game.

Setup puts the disc files, applied update, PC menus and shader inputs in `assets/installed`. Choose **Prepare game** to move an earlier installation there. Your ISO and update package stay where you put them.

## Game language

Close the game, open **Settings → Game language** in the launcher and choose **Auto**, **English**, **Français**, **Deutsch**, **Español** or **Italiano**. Auto follows the system language from `LANG` and falls back to English. The launcher saves the choice in `settings.toml` for the next launch.

## Controller

In the main menu and Pause, move either thumbstick to switch to controller prompts and navigate. Move or click the mouse to bring the pointer back.

In Video, Audio and Keyboard & Mouse, use the D-pad or left stick to move between rows and change values. **LB** and **RB** switch columns. Press **A** on a binding to assign a key or mouse button. **B** cancels or goes back.

## Terminal and RecompLauncher

The following commands work without GTK. Replace the example paths with your files.

```sh
./Bodycount.sh --prepare --game "/path/disc.iso" --update "/path/update.zip"
./Bodycount.sh --check
./Bodycount.sh --play
```

To import this installation in RecompLauncher, select the included `recomplauncher.json`. Keep the entire directory together when moving it. Setup compiles Vulkan shaders from your verified files before first launch using variants recorded across all 17 mission openings. Vulkan still builds device-specific pipelines during play. New effects and driver changes can cause stutter. Back up the `hdd/` directory and your settings before replacing an installation. Keep your prepared game files, cache, profile and saves private. Share only the original clean archive.
