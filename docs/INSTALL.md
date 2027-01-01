# Installing More Bodies Edition

[Project home](../README.md) · [GitHub downloads](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/tag/v0.1.5) · [GitLab downloads](https://gitlab.com/linkssy4/bodycount-more-bodies-edition/-/releases/v0.1.5) · [Controls](../CONTROLS.md)

## What you need

- Your **Bodycount** Xbox 360 ISO or the complete extracted disc folder containing `default.xex`.
- The matching **Title Update 1** ZIP or raw update. This build targets title ID `434D0839` and media ID `41DAC51E`. Keep the disc and update as separate inputs.
- A writable folder with about 9 GB free in addition to the download and your source files. Leave extra space for caches and saves.

Download the Windows ZIP or Linux AppImage from [GitHub](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/tag/v0.1.5) or [GitLab](https://gitlab.com/linkssy4/bodycount-more-bodies-edition/-/releases/v0.1.5). The automatic source archives are for developers. Check the SHA-256 in the release notes against the output of `Get-FileHash -Algorithm SHA256` in PowerShell or `sha256sum` on Linux, followed by the downloaded filename.

Setup stores generated game files under `assets/installed` on Windows and Linux. Your original ISO and title update package stay in `assets`. If you have an earlier installation, choose **Prepare game** to move its extracted files into the new folder.

## Updating an existing installation

Close the game and back up the installation, settings and saves before updating. Keep your backup until you have loaded your campaign.

- **Windows v0.1.4** — In the standalone launcher choose **Settings → Check for updates**, then **Install and restart**. After restarting, choose **Game files → Prepare game** to rebuild the game module and menus.
- **Manual Windows update** — Close the launcher. Extract the ZIP and merge its contents into your installation. Replace matching files and keep `assets`, `game/hdd` and `game/settings.toml`. Open **bodycount.exe** and choose **Game files → Prepare game**.
- **Native Linux** — Download the new AppImage manually, make it executable and start it. If you used the tarball, choose **Game files → Install folder** and select your existing directory containing `Bodycount.sh`. Choose **Prepare game** to refresh the installation.

The v0.1.5 standalone launcher checks GitHub and GitLab for updates. Windows can retry downloads on the other host when the version, filename, size and SHA-256 match. RecompLauncher handles updates for installations it manages.

## Windows

1. Extract the Windows ZIP completely. Open **bodycount.exe** in the top folder.
2. Place your ISO and Title Update 1 ZIP or raw update in the launcher’s `assets` folder. Choose **Install** to verify both files. For another location or an extracted disc, choose the sources in **Game files**.
3. When **Ready to install** appears, click **Install** again. Setup creates the PC menus, compiles `game/Bodycount.dll` and prepares shaders for all three graphics APIs. On supported Direct3D 12 devices it also builds the recorded pipelines. Python and the compiler are included. Keep the launcher open until setup finishes.
4. Select **Play**. At the title screen, click or press **Enter**. Confirm brightness and the autosave notice on the first launch.
5. Open **Options → Video** for the renderer and monitor settings. Try **Desktop** resolution with **Match Display** first. Select **Campaign** or scroll through **Bodycount Mode** to replay a mission.

For future releases, open **Launcher settings → Check for updates**. The [Windows reference](PORTABLE.md) explains how to update the installation and keep your saves.

## Native Linux · experimental

Use a Vulkan 1.3 driver and a writable Linux filesystem. For desktop dependencies and command-line setup, see the [Linux guide](LINUX.md). Run these commands in the download folder.

```sh
chmod +x Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage
./Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage
```

If FUSE is unavailable, add `--appimage-extract-and-run` to the second command. The launcher stores data outside the AppImage. Choose **Game files → Install folder** to use another writable directory. Put your ISO and update under `assets/` in that directory or select them in **Game files**. Choose **Install** to verify the files and **Install** again to compile the game module and prepare Vulkan shaders.

## Game language

Close the game and open **Settings → Game language** in the launcher. Choose **Auto**, **English**, **Français**, **Deutsch**, **Español** or **Italiano**. The selection applies to text and dialogue the next time you play. Auto uses a supported system language and falls back to English.

## RecompLauncher

Select the Windows ZIP or Linux AppImage in RecompLauncher and use Easy Setup. On Windows you can also import the extracted folder using its root `recomplauncher.json`. Select the disc image and Title Update 1 and run preparation. Close the standalone launcher before choosing **Play**. Once prepared, the game opens directly. You can adjust frame rate, VSync and MSAA through the manager.

## Saves and settings

Close the game and launcher before copying files. Back up your current installation before testing another build.

| System | Saves, profile and Guide data | Video and input settings | Local graphics cache |
| --- | --- | --- | --- |
| Windows | `game/hdd/` | `game/settings.toml` | `game/cache/` |
| Linux, relative to the selected game folder | `hdd/` | `settings.toml` | `cache/` |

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
