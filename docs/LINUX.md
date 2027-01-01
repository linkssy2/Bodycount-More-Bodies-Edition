# Bodycount • More Bodies Edition for Linux

**Version 0.1.5** ships as a native x86-64 AppImage. The application and your writable game folder stay separate.
Choose **Settings → Check for updates** to check GitHub and GitLab for the latest stable Linux release. If one service is unavailable, the launcher uses the other. RecompLauncher manages its own installations.

To update, close the game and launcher, back up your game folder and verify the new AppImage against the published SHA-256. Replace the old AppImage, make the new one executable and start it. Select **Prepare game** after replacing the image.

Coming from the 0.1.4 archive? Download the AppImage manually. Back up the old installation. Choose **Game files → Install folder**, select the old directory containing `Bodycount.sh`, then choose **Prepare game**. This reuses your installed disc, settings and saves. Keep the original backup until you have loaded your campaign.

This native x86-64-v2 test build uses Vulkan. It includes the host, setup tools, a local compiler, and third-party notices in `licenses/`. Provide your own complete Bodycount disc or ISO and the matching Title Update 1 ZIP for media ID `41DAC51E`. No disc files, title update, compiled game module, or collected shaders are included.

## Install

Use a writable Linux filesystem with executable files enabled. Allow at least 9 GB of free space in addition to your ISO and title update. Open a terminal in the download folder and run the commands below.

~~~sh
chmod +x Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage
./Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage
~~~

If FUSE is unavailable, use `./Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage --appimage-extract-and-run`.

Standalone data defaults to `$XDG_DATA_HOME/Bodycount-More-Bodies-Edition` or `~/.local/share/Bodycount-More-Bodies-Edition`. Choose **Game files → Install folder** to select another location, including a mounted SD card. Review the path and free space. Changing the folder does not move or delete previous installations. Reconnect a missing drive, reselect the folder or choose **Use default**. An absolute `BODYCOUNT_DATA` path overrides the saved location. RecompLauncher uses `RECOMPLAUNCHER_DATA` first.

The build targets Ubuntu 22.04 or a compatible desktop with glibc 2.35 or newer, libstdc++, a Vulkan 1.3 driver and Python 3.10 or newer. The graphical launcher uses GTK 3 and PyGObject. Install the librsvg GdkPixbuf loader for the animated artwork. On Ubuntu the desktop packages include `python3-gi`, `gir1.2-gtk-3.0` and `librsvg2-common`.

Place your ISO and Title Update 1 ZIP or raw update in the selected game folder’s `assets/` directory. Choose **Install** to verify both files. When both pass, choose **Install** again to begin setup. For other locations, an extracted disc or multiple matching copies, select the sources in **Game files**. The first install builds Bodycount.so locally. This can take several minutes. Use the in-game Options menu for graphics, sound and controls.

The launcher plays the original muted title background from your installed disc. It can also read the movie before setup from a supported ISO placed in `assets/`. It checks the movie and caches just that file in `cache/launcher/`. Reduced motion shows a still frame. The built-in artwork remains available without the game.

Setup puts the disc files, applied update, PC menus and shader inputs in `assets/installed`. Choose **Prepare game** to move an earlier installation there. Your ISO and update package stay where you put them.

## Game language

Close the game, open **Settings → Game language** in the launcher and choose **Auto**, **English**, **Français**, **Deutsch**, **Español** or **Italiano**. Auto follows the system language from `LANG` and falls back to English. The launcher saves the choice in `settings.toml` for the next launch.

## Controller

In the main menu and Pause, move either thumbstick to switch to controller prompts and navigate. Move or click the mouse to bring the pointer back.

In the main menu or Pause, choose **Options → Keyboard & Mouse → Reticle Position**. **Original** keeps the lower aiming point. **Centered** moves both the reticle and your aim to screen center. The setting applies to mouse and controller. **Reticle Size** works independently.

In Video, Audio and Keyboard & Mouse, use the D-pad or left stick to move between rows and change values. **LB** and **RB** switch columns. Press **A** on a binding to assign a key or mouse button. **B** cancels or goes back.

## Terminal and RecompLauncher

The following commands work without GTK. Replace the example paths with your files.

```sh
./Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage --prepare --game "/path/disc.iso" --update "/path/update.zip"
./Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage --check
./Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage --play
```

In RecompLauncher, use the Linux AppImage download and its Easy Setup wizard. The unpacked application runs through `AppRun`. Restore your four save slots after setup if moving from a previous managed install. Setup compiles Vulkan shaders from your verified files before first launch using variants recorded across all 17 mission openings. Vulkan still builds device-specific pipelines during play. New effects and driver changes can cause stutter. Back up the `hdd/` directory and your settings before replacing an installation. Keep your prepared game files, cache, profile and saves private. Share only the original clean AppImage.
