# Bodycount | More Bodies Edition

## Windows setup

1. Extract the whole ZIP to a writable folder. Keep the launcher, setup helper, `recomplauncher.json`, `assets`, `game` and `support` together.
2. Open **Bodycount Launcher.exe**. In **Game files**, select your Bodycount ISO or the folder containing the disc's `default.xex`. Choose the matching Title Update 1 ZIP or raw update. This release uses title ID `434D0839` and media ID `41DAC51E`.
3. Click **Prepare game**. Setup checks the disc and update, prepares the PC menus, and compiles the game module on your PC. Keep about 8 GB free beyond the source files. The first build can take several minutes. The required Python and compiler tools are included.
4. Choose **Play**. You can move the entire folder when setup and the game are closed. Use **Verify files** to check the installation. Prepare again after replacing the runtime or when the launcher reports missing or outdated game code.

For RecompLauncher, import the extracted installation using the root `recomplauncher.json`, select both inputs and run setup. Close the standalone launcher before playing through the manager. The manager uses the same installed data and saves.

Place one supported ISO in `assets` or select your disc in **Game files**. The launcher can play the original muted title background before setup. It verifies the movie and caches just that file in `cache/launcher` when reading an ISO. After setup it reads the movie directly from the installed disc. **Reduce motion** shows a still frame. Without a matching source the launcher uses its built-in artwork.

## Updating Bodycount

In **Launcher settings**, choose **Check for updates**. Checks use the public GitHub release feed. Private repositories and drafts are unavailable to this check. Install review builds manually. Startup and play work offline. RecompLauncher handles its own updates.

On a published standalone build, close the game and check for updates. If a verified Windows package is available, choose **Install … and restart** to download it. The launcher restarts once the files are installed. If prompted, open **Game files → Prepare game** to rebuild with your installed disc and update. Your saves, settings and account stay in place. If setup reports a modified file, back it up outside the game folder before retrying.

## Your files

| Location | Contents |
| --- | --- |
| `assets/disc`, `assets/update`, `assets/pc` | Installed game, update, and native menus |
| `game/Bodycount.exe`, `game/Bodycount.dll` | Windows host and locally compiled game module |
| `game/compiler` | Tools and build records for this installation |
| `game/hdd` | Local profile, saves, achievements and private Guide data |
| `game/settings.toml`, `game/cache`, `game/logs` | Graphics and input settings, local caches and error logs |
| `support/launcher`, `support/payload` | Launcher preferences and bundled setup tools |

To move personal progress, close the game first and back up both installations. Copy your own `game/hdd` and `game/settings.toml` into a fresh installation. The development build keeps those two items under `out/build/release`. Keep private account data on your own machine. Never share a prepared installation with personal data.

## In game

Choose **Options → Video → Graphics API** for Direct3D 12, Direct3D 11 or Vulkan. For ultrawide monitors, use **Desktop** and **Match Display** to follow the exact display ratio. Borderless uses the desktop dimensions. The resolution list also includes fixed ultrawide and super ultrawide sizes. Keyboard and mouse bindings are in **Options → Keyboard & Mouse**. **F10** opens RexLiveless. The first profile you sign into can claim local achievements.

The download contains no disc data, title update, compiled guest module or starter shader cache. Each graphics API compiles shaders locally as it encounters them. Some first-use stutter is possible. Prepare game can warm previously cached Direct3D 12 pipelines. Keep your own `game/cache` folder between sessions.

For build failures, see `game/logs/compile.log`. For damaged source files, back up the affected files before selecting a verified copy and preparing again. Extract the original ZIP to a fresh directory to restore damaged bundled tools. Software notices are under `support/licenses`, `support/payload/python` and `game/compiler`.
