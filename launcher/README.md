# Bodycount: More Bodies Edition

For a standalone copy, follow the [portable setup guide](../docs/PORTABLE.md). The paths below refer to the development build.

Open **Bodycount Launcher.exe** in the project root. Keep it with the project's `assets`, `out`, `tools` and `launcher` folders. **Play** uses the normal Windows build, your existing profile and the game's saved settings. Closing the launcher leaves a running game alone. **Play Bodycount.cmd** remains available for direct launches.

Use the mouse, Tab and the arrow keys, or an XInput controller's D-pad or left stick. Enter or A selects. Escape, Backspace, right-click or B goes back.

Controller input hides the pointer, including on the pause screen. Move or click the mouse to bring it back. In the game's Video, Audio and Keyboard & Mouse menus, use the left stick or D-pad to select rows and adjust values. LB and RB switch columns.

## Game files

The launcher checks the Windows runtime and key assets, including both XEX hashes, before Play. On a fresh portable install, put the ISO and Title Update 1 in `assets/`. Choose **Install** to verify both files. When **Ready to install** appears, choose **Install** again to begin setup. Use **Game files** to select sources elsewhere or resolve duplicate matches.

- **Verify files** checks the 478 runtime disc files, Title Update 1, PC assets, and Windows binaries. Selecting a source also checks it. A full check reads about 5.9 GB from the installed disc.
- **Prepare game** reuses installed files. Missing inputs default to the original ISO and TU1 ZIP in the project root. Use **Choose ISO** or **Choose folder** for another copy of the disc. Select the folder containing `default.xex`. **Choose update** accepts a ZIP or raw TU1 package for media ID `41DAC51E`.
- Setup checks source hashes before installing disc files. Move a mismatched installation file to a backup location before retrying. **Reset sources** clears the selection and rechecks the installed files. **Cancel** or closing the launcher waits for the current file or build step to finish.
- File checks and setup use the staged Python in `out/launcher/python` or an installed Python 3.11 or later. Preparing missing Windows binaries invokes `build.cmd` and needs the [project build tools](../docs/BUILDING.md). A prepared copy can play without Python.

## Settings and shortcuts

- **Game language** changes the language on the next game launch. With the game closed, use the arrows or D-pad to choose Auto, English, Français, Deutsch, Español or Italiano. Auto follows the system language and falls back to English. Direct play reads the same choice from the game's `settings.toml`.
- **Reduce motion** pauses the original artwork. The launcher also respects the Windows animation and high contrast preferences. The animated background, spinning reticle and menu animation pause in the background and during gameplay.
- **Minimize on play** is on by default. The launcher returns when the game exits.
- **Skip intro** is off by default. With the normal PC input configuration it advances the opening logo and Press Start. Legal notices, setup, save prompts and story scenes still play.
- **Saves** and **Open folder** open the profile directory and project root. View or change bindings in **Options → Keyboard & Mouse** in the game.

The launcher writes its preferences to `out/launcher/preferences.ini`. Startup makes no update request.

## GitHub releases

The repository and build version are recorded in [release.json](release.json). Update the version before packaging each release. Checks are manual and anonymous. They require a public GitHub release feed and ignore drafts and prereleases. For local offline fixtures set both fields to `null` before packaging.

Upload only the Windows ZIP and Linux tarball to the matching stable release. Keep the Windows filename `Bodycount-More-Bodies-Edition-Windows.zip` and the archive folder name intact. Include both SHA-256 checksums in the release notes and use GitHub’s automatic source archives. The installer checks the release asset's size and SHA-256 digest from GitHub, the internal `support/SHA256SUMS`, the repository and the version. Drafts and prereleases are skipped. A release without a verified ZIP gets a release link only.

The first configured package must be installed manually. A local package with no repository cannot discover the initial release. Editing a packaged identity invalidates its checksum. Subsequent standalone releases support **Launcher settings → Check for updates → Install … and restart**. RecompLauncher manages its own updates. Run `python -B launcher/test_updates.py` for offline update tests.

## RecompLauncher

Keep `recomplauncher.json` and `bodycount.exe` at the top of the Windows installation. Double-clicking `bodycount.exe` opens **Bodycount Launcher.exe**. RecompLauncher uses the same executable with `prepare` and `launch` for setup and play without a second window. Choose your disc ISO or extracted folder and the matching TU1 ZIP or raw update. Preparation prints progress, preserves valid files and marks the installation ready after verification. Repeated setup can use the installed data.

**Play** starts the game directly, honors Skip intro, waits for the game and returns its exit code. RecompLauncher manages updates in this mode. The settings exposed are frame limit, V-Sync and scene MSAA. Backup paths cover the default local campaign folder, profile, achievements and game settings. The Guide account directory is excluded.

Close the standalone Bodycount launcher before using **Play** in RecompLauncher. RecompLauncher 0.95.0-beta.2 counts other programs running from the installation folder toward playtime, including the standalone launcher. On a local import, a warning about a missing optional `hdd/profile.bin` is expected until the game writes Xbox profile settings.

The [RecompLauncher developer guide](https://github.com/elripalda/RecompLauncher/blob/main/docs/DEVELOPERS.md) describes the manifest format. Windows desktop import and Play were tested with the development tree. The portable ZIP was tested through the manifest's setup and launch commands after extraction. Cloud backup and other operating systems remain untested.

## Rebuild and test

Run from the project root with PowerShell and the .NET Framework 4.8 compiler.

```powershell
.\tools\build_launcher.ps1
.\tools\stage_launcher_python.ps1
.\tools\build_launcher.ps1 -Testing
.\out\launcher\LauncherTests.exe --verify
.\out\launcher\LauncherTests.exe --live
python -B launcher/test_setup.py
python -B tools/test_recomplauncher.py
```

With no game files, the launcher draws its own artwork. The title player uses the verified movie on the installed disc or in your ISO. Use `-StageOnly` to build without replacing the root executable.

## Portable Windows package

Prepare the local TU1 image and [build the title player](../docs/TITLE-FFMPEG.md) first. The shipping host uses the shared dependency notices in the adjacent Crackdown and Condemned 2 projects and the installed Microsoft redistributable files. Run these commands in the project root with PowerShell and Python 3.12.

```powershell
.\tools\title_update\build.cmd
.\build.cmd --shipping
.\tools\stage_launcher_python.ps1
.\tools\build_launcher.ps1 -Portable -StageOnly
python -B tools/package_windows.py
```

The output is `out/release/Bodycount-More-Bodies-Edition-Windows.zip` and its SHA-256 checksum. The ZIP includes the launcher animation, standalone setup tools, and runtime. Graphics caches are built locally. The player supplies the disc and Title Update 1. Portable setup stores generated content in `assets/installed` and builds `game/Bodycount.dll` locally. The development tree keeps its existing paths. Keep installed copies, profiles and settings out of release archives.

To check the two-step installer, build with `.\tools\build_launcher.ps1 -Portable -Testing`. Extract the ZIP into a private folder and put a supported ISO and TU1 in `assets`. From the extracted folder, run the project's `out\launcher\PortableLauncherTests.exe --live --install-check`. It captures the verification and confirmation screens on an isolated desktop and exits before installation.

Close the game before running tests. The default tests render the three pages. The optional verification check also tests cancellation. The live test requires Windows animations enabled and uses an isolated Windows desktop for focus, keyboard and animation. These commands do not start a campaign or write saves.
