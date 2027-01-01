# Bodycount | More Bodies Edition

## Windows setup

1. Extract the whole ZIP to a writable folder. Keep the launcher, setup helper, `recomplauncher.json`, `assets`, `game` and `support` together.
2. Put your Bodycount ISO and Title Update 1 ZIP or raw update in `assets`. Open **bodycount.exe** in the top folder. Choose **Install** to find and verify both files, even if you renamed them. This release uses title ID `434D0839` and media ID `41DAC51E`. Use the file selectors for sources elsewhere, an extracted disc or multiple matching copies.
3. When **Ready to install** appears, click **Install** again. Setup prepares the PC menus, compiles the game module and builds graphics caches on your PC. Keep about 8 GB free beyond the source files. The first build can take several minutes. The required Python and compiler tools are included.
4. Choose **Play**. You can move the entire folder when setup and the game are closed. Use **Verify files** to check the installation. Prepare again after replacing the runtime or when the launcher reports missing or outdated game code.

For RecompLauncher, import the extracted installation using the root `recomplauncher.json`, select both inputs and run setup. Close the standalone launcher before playing through the manager. The manager uses the same installed data and saves.

Place one supported ISO in `assets` or select your disc in **Game files**. The launcher can play the original muted title background before setup. It verifies the movie and caches just that file in `cache/launcher` when reading an ISO. After setup it reads the movie directly from the installed disc. **Reduce motion** shows a still frame. Without a matching source the launcher uses its built-in artwork.

## Game language

With the game closed, open **Settings → Game language** in the launcher. Use the arrows, Left and Right keys or D-pad to choose **Auto**, **English**, **Français**, **Deutsch**, **Español** or **Italiano**. Auto follows your Windows display language and falls back to English. The choice applies on the next launch, including through RecompLauncher.

## Updating Bodycount

In **Launcher settings**, choose **Check for updates**. The launcher checks GitHub and GitLab for the newest stable package. If one service is down, it uses the other. An interrupted download can restart from the other service when both copies agree on version, filename, size and SHA-256. Private repositories and drafts are unavailable to this check. Install review builds manually. Startup and play work offline. RecompLauncher handles its own updates.

On a published standalone build, close the game and check for updates. If a verified Windows package is available, choose **Install … and restart** to download it. The launcher restarts once the files are installed. If prompted, open **Game files → Prepare game** to rebuild with your installed disc and update. Your saves, settings and account stay in place. If setup reports a modified file, back it up outside the game folder before retrying.

## Your files

Choose **Game files → Prepare game** to move an earlier installation into `assets/installed`. Setup reuses the extracted files. It leaves the ISO and title update package where you put them.

| Location | Contents |
| --- | --- |
| `assets` | Your ISO, title update package and setup instructions |
| `assets/installed` | Disc files, applied update, PC menus, shader inputs and readiness record |
| `game/Bodycount.exe`, `game/Bodycount.dll` | Windows host and locally compiled game module |
| `game/compiler` | Tools and build records for this installation |
| `game/hdd` | Local profile, saves, achievements and private Guide data |
| `game/settings.toml`, `game/cache`, `game/logs` | Language, graphics and input settings, local caches and error logs |
| `support/launcher`, `support/payload` | Launcher preferences and bundled setup tools |

To move personal progress, close the game first and back up both installations. Copy your own `game/hdd` and `game/settings.toml` into a fresh installation. The development build keeps those two items under `out/build/release`. Keep private account data on your own machine. Never share a prepared installation with personal data.

## In game

In the main menu and Pause, move either thumbstick to switch to controller prompts and navigate. Move or click the mouse to bring the pointer back.

In the main menu or Pause, choose **Options → Keyboard & Mouse → Reticle Position**. **Original** keeps the lower aiming point. **Centered** moves both the reticle and your aim to screen center. The setting applies to mouse and controller. **Reticle Size** works independently.

In Video, Audio and Keyboard & Mouse, use the D-pad or left stick to move between rows and change values. **LB** and **RB** switch columns. Press **A** on a binding to assign a keyboard key or mouse button. **B** cancels or goes back.

Choose **Options → Video → Graphics API** for Direct3D 12, Direct3D 11 or Vulkan. For ultrawide monitors, use **Desktop** and **Match Display** to follow the exact display ratio. Borderless uses the desktop dimensions. The resolution list also includes fixed ultrawide and super ultrawide sizes. Keyboard and mouse bindings are in **Options → Keyboard & Mouse**. **F10** opens RexLiveless. The first profile you sign into can claim local achievements.

The download contains no disc data, title update, compiled guest module or starter shader cache. **Prepare game** reads shaders from your files and compiles the variants recorded across all 17 mission openings for Direct3D 12, Direct3D 11 and Vulkan. On supported Direct3D 12 devices it also builds the matching pipelines, including MSAA variants. Other pipelines, unseen effects and driver changes may still cause first-use stutter. Keep `game/cache` between sessions. Run **Prepare game** again to refill missing caches.

For build failures, see `game/logs/compile.log`. For damaged source files, back up the affected files before selecting a verified copy and preparing again. Extract the original ZIP to a fresh directory to restore damaged bundled tools. Software notices are under `support/licenses`, `support/payload/python` and `game/compiler`.
