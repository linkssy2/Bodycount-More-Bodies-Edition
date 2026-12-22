# Installing More Bodies Edition

[Project home](../README.md) · [Downloads](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases) · [Controls](../CONTROLS.md)

## What you need

- Your **Bodycount** Xbox 360 ISO or the complete extracted disc folder containing `default.xex`.
- The matching **Title Update 1** ZIP or raw update. This build targets title ID `434D0839` and media ID `41DAC51E`. Keep the disc and update as separate inputs.
- A writable folder with about 9 GB free in addition to the download and your source files. Leave extra space for caches and saves.

Use the Windows ZIP or Linux tarball from **Releases**. GitHub’s source archives contain developer files. To verify a download, compare its SHA-256 with `SHA256SUMS.txt`. Use `Get-FileHash -Algorithm SHA256` in PowerShell or `sha256sum` on Linux with the archive name.

## Windows

1. Extract the Windows ZIP completely. Open **Bodycount Launcher.exe** from the extracted folder.
2. Select **Game files**. Choose your ISO or extracted disc folder and TU1. Alternatively, place one ISO and the update ZIP in the launcher’s `assets` folder.
3. Click **Prepare game**. Setup verifies the inputs, creates the PC menus and compiles `game/Bodycount.dll`. Python and the compiler are included. Keep the launcher open until setup finishes.
4. Select **Play**. At the title screen, click or press **Enter**. Confirm brightness and the autosave notice on the first launch.
5. Open **Options → Video** for the renderer and monitor settings. Try **Desktop** resolution with **Match Display** first. Select **Campaign** or scroll through **Bodycount Mode** to replay a mission.

The [Windows reference](PORTABLE.md) describes the folder layout and updates. While the repository is private, install the review package manually. Update checks can only see public stable releases.

## Native Linux · experimental

Use an x86-64-v2 system with glibc 2.35 or later, libstdc++, Python 3.10 or later and a Vulkan 1.3 driver. The graphical launcher uses GTK 3 and PyGObject. On Ubuntu, install `python3-gi`, `gir1.2-gtk-3.0` and `librsvg2-common` for the GUI and artwork.

Extract on a writable Linux filesystem that allows executable files. Run these commands in the download directory.

```sh
tar -xzf Bodycount-More-Bodies-Edition-Linux-x86_64.tar.gz
cd Bodycount-More-Bodies-Edition-Linux-x86_64
./Bodycount.sh
```

Choose the game and update in **Game files**. The first setup compiles `Bodycount.so`. To prepare and launch without GTK, substitute your own paths below.

```sh
./Bodycount.sh --prepare --game "/path/to/Bodycount.iso" --update "/path/to/TU1.zip"
./Bodycount.sh --check
./Bodycount.sh --play
```

See the [Linux reference](LINUX.md) for the native package details. Testing so far covers setup, launch, audio output and menu input under WSL with software Vulkan.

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
| Install remains visible | Open **Game files** and check the selected folder contains `default.xex`. Verify the update media ID, then run **Prepare game** again. |
| More than one ISO or ZIP | Select the exact files in **Game files**. Setup avoids choosing among ambiguous sources. |
| Setup reports a changed file | Back up the affected file and use **Verify files**. Try a fresh extraction in another folder if the bundled tools are damaged. |
| The title artwork is missing | The original movie comes from the verified disc. Check the selected ISO and restart the launcher after the copy finishes. Built-in artwork remains available. |
| A new area stutters | The renderer compiles shaders locally on first use. Keep the cache between sessions. Switching graphics APIs starts a separate cache. |
| A high frame rate still looks capped | Check **Frame Limit → Unlimited**, **V-Sync → Off**, display refresh and any external frame cap. |
| Surround output sounds wrong | Try **Game Mix → Surround** and **Speaker Output → Auto**. The original 5.1 mix is mapped to the available speakers. |

For an installation failure on Windows, inspect `game/logs/compile.log` if present. Remove personal paths and account details before sharing an excerpt.
