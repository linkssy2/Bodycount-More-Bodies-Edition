# Bodycount • More Bodies Edition for Linux

This native x86-64-v2 test build uses Vulkan. It includes the host, setup tools, a local compiler, and third-party notices in `licenses/`. Provide your own complete Bodycount disc or ISO and the matching Title Update 1 ZIP for media ID `41DAC51E`. No disc files, title update, compiled game module, or collected shaders are included.

## Install

Use a writable Linux filesystem with executable files enabled. Allow at least 9 GB of free space in addition to the archive and your source files. Extract into an empty directory with `tar -xzf Bodycount-More-Bodies-Edition-Linux-x86_64.tar.gz`. Open the directory containing `Bodycount.sh`.

The build targets Ubuntu 22.04 or a compatible desktop with glibc 2.35 or newer, libstdc++, a Vulkan 1.3 driver and Python 3.10 or newer. The graphical launcher uses GTK 3 and PyGObject. Install the librsvg GdkPixbuf loader for the animated artwork. On Ubuntu the desktop packages include `python3-gi`, `gir1.2-gtk-3.0` and `librsvg2-common`.

Run `./Bodycount.sh` and select your ISO or extracted disc folder and update. The first install verifies the files and builds Bodycount.so locally. This can take several minutes. Use the in-game Options menu for graphics, sound and controls.

The launcher plays the original muted title background from your installed disc. It can also read the movie before setup from a supported ISO placed in `assets/`. It checks the movie and caches just that file in `cache/launcher/`. Reduced motion shows a still frame. The built-in artwork remains available without the game.

## Terminal and RecompLauncher

The following commands work without GTK. Replace the example paths with your files.

```sh
./Bodycount.sh --prepare --game "/path/disc.iso" --update "/path/update.zip"
./Bodycount.sh --check
./Bodycount.sh --play
```

To import this installation in RecompLauncher, select the included `recomplauncher.json`. Keep the entire directory together when moving it. Shaders and pipelines compile during play, so new areas can stutter on first visit. Back up the `hdd/` directory and your settings before replacing an installation. Keep your prepared game files, cache, profile and saves private. Share only the original clean archive.
