# Installing More Bodies Edition

[Project home](../README.md) · [Downloads](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases) · [Controls](../CONTROLS.md)

## What you need

- Your **Bodycount** Xbox 360 ISO or the complete extracted disc folder containing `default.xex`.
- The matching **Title Update 1** ZIP or raw update. This build targets title ID `434D0839` and media ID `41DAC51E`. Keep the disc and update as separate inputs.
- A writable folder with about 9 GB free in addition to the download and your source files. Leave extra space for caches and saves.

Download the Windows ZIP or Linux tarball from [Releases](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases). GitHub’s **Source code** archives are for developers. To verify your download, run `Get-FileHash -Algorithm SHA256` in PowerShell or `sha256sum` on Linux with the archive name. Compare the result with the SHA-256 checksum for your platform in that version’s release notes.

Setup stores generated game files under `assets/installed` on Windows and Linux. Your original ISO and title update package stay in `assets`. If you have an earlier installation, choose **Prepare game** to move its extracted files into the new folder.

## Windows

1. Extract the Windows ZIP completely. Open **bodycount.exe** in the top folder.
2. Place your ISO and Title Update 1 ZIP or raw update in the launcher’s `assets` folder. Choose **Install** to verify both files. For another location or an extracted disc, choose the sources in **Game files**.
3. When **Ready to install** appears, click **Install** again. Setup creates the PC menus, compiles `game/Bodycount.dll` and prepares shaders for all three graphics APIs. On supported Direct3D 12 devices it also builds the recorded pipelines. Python and the compiler are included. Keep the launcher open until setup finishes.
4. Select **Play**. At the title screen, click or press **Enter**. Confirm brightness and the autosave notice on the first launch.
5. Open **Options → Video** for the renderer and monitor settings. Try **Desktop** resolution with **Match Display** first. Select **Campaign** or scroll through **Bodycount Mode** to replay a mission.

For future releases, open **Launcher settings → Check for updates**. The [Windows reference](PORTABLE.md) explains how to update the installation and keep your saves.

## Native Linux · experimental

Use an x86-64-v2 system with glibc 2.35 or later, libstdc++, Python 3.10 or later and a Vulkan 1.3 driver. The graphical launcher uses GTK 3 and PyGObject. On Ubuntu, install `python3-gi`, `gir1.2-gtk-3.0` and `librsvg2-common` for the GUI and artwork.

Extract on a writable Linux filesystem that allows executable files. Run these commands in the download directory.

```sh
tar -xzf Bodycount-More-Bodies-Edition-Linux-x86_64.tar.gz
cd Bodycount-More-Bodies-Edition-Linux-x86_64
./Bodycount.sh
```

Place the ISO and Title Update 1 ZIP or raw update in `assets/`. Choose **Install** to verify both files and **Install** again to begin setup. Use **Game files** for another location. The first setup compiles `Bodycount.so` and the Vulkan shaders. To prepare and launch without GTK, substitute your own paths below.

```sh
./Bodycount.sh --prepare --game "/path/to/Bodycount.iso" --update "/path/to/TU1.zip"
./Bodycount.sh --check
./Bodycount.sh --play
```

See the [Linux reference](LINUX.md) for the native package details. Testing so far covers setup, launch, audio output and menu input under WSL with software Vulkan.

## Game language

Close the game and open **Settings → Game language** in the launcher. Choose **Auto**, **English**, **Français**, **Deutsch**, **Español** or **Italiano**. The selection applies to text and dialogue the next time you play. Auto uses a supported system language and falls back to English.

## RecompLauncher

Import the `recomplauncher.json` at the root of the **extracted platform package**. Select the same two inputs, run preparation, then choose **Play**. Close the standalone launcher before playing through the manager. Both paths share the same installation and profile.

## Saves and settings

Close the game and launcher before copying files. Back up your current installation before testing another build.

| System | Saves, profile and Guide data | Video and input settings | Local graphics cache |
| --- | --- | --- | --- |
| Windows | `game/hdd/` | `game/settings.toml` | `game/cache/` |
| Linux | `hdd/` | `settings.toml` | `cache/` |

The profile folders may contain personal information. Keep them private. When moving to another PC, prepare the game there first and restore your own saves and settings. Leave graphics caches on the machine that created them.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Install appears a second time | After both files pass verification, select **Install** again to start setup. |
| Verification fails | Open **Game files** and check the selected ISO or extracted folder and the update media ID. An extracted disc must contain `default.xex`. |
| More than one matching ISO or update | Choose the copy you want in **Game files**. Setup ignores unrelated files. |
| Setup reports a changed file | Back up the affected file and use **Verify files**. Try a fresh extraction in another folder if the bundled tools are damaged. |
| The title artwork is missing | The original movie comes from the verified disc. Check the selected ISO and restart the launcher after the copy finishes. Built-in artwork remains available. |
| A new area stutters | Keep the cache between sessions. Rerun **Prepare game** after a driver change or if the cache is missing. New effects and device-specific Vulkan pipelines can still require work during play. |
| A high frame rate still looks capped | Check **Frame Limit → Unlimited**, **V-Sync → Off**, display refresh and any external frame cap. |
| Surround output sounds wrong | Try **Game Mix → Surround** and **Speaker Output → Auto**. The original 5.1 mix is mapped to the available speakers. |

For an installation failure on Windows, inspect `game/logs/compile.log` if present. Remove personal paths and account details before sharing an excerpt.

If Linux treats a copied Windows save as a new profile, back up both copies first. In testing, converting only the copied `.content` text file to Unix (LF) line endings restored **Resume Campaign**. Keep the original save and profile files unchanged.
