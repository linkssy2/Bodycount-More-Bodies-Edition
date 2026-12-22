# More Bodies Edition 0.1

[Project home](../README.md) · [Installation](INSTALL.md) · [Controls](../CONTROLS.md) · [Credits](CREDITS.md)

[Version 0.1](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/tag/v0.1) brings Bodycount to Windows x64 and experimental native Linux x86-64. The portable launcher builds the game locally from the player's Xbox 360 disc and Title Update 1.

Put both files in `assets/`. Choose **Install** to verify them, then **Install** again when the launcher says they’re ready. Setup stores the extracted files in `assets/installed/`. On an older installation, choose **Prepare game** to move the extracted files there.

## SHA-256 checksums

```text
34abd3aa8494af16ccfbc9f1143cf4d4cfd866106d7905f94cc4f96510ee5097  Bodycount-More-Bodies-Edition-Windows.zip
e420cfc568c09c40e14d7ce38effd976ff664e2d973e10a9890a07b38a72ed3c  Bodycount-More-Bodies-Edition-Linux-x86_64.tar.gz
```

## Highlights

- Prepare shaders locally before first play. Windows builds Direct3D 12, Direct3D 11 and Vulkan shaders. Linux builds Vulkan shaders. On supported Windows GPUs, setup also builds the Direct3D 12 pipelines for the recorded mission routes.
- Switch between mouse and controller in the main and pause menus. Either thumbstick takes control and hides the pointer. Move or click the mouse to switch back. Use LB and RB to switch columns in the PC options pages.
- Aim with the mouse, rebind 19 gameplay actions, and use separate **R** and **E** inputs to reload and interact. Keyboard and mouse prompts follow the current bindings.
- Play the campaign or replay all 17 missions in **Bodycount Mode**. Browse the mission list and weapon caches with the mouse wheel.
- Select **Unlimited** with **V-Sync Off** and enable the in-game FPS and frame-time graph. Fixed limits range from 30 to 144 FPS.
- Set a 60–120° FOV, ultrawide aspect ratio, render scale, MSAA, texture filtering, view distance, level of detail, shadow resolution and shadow distance.
- Adjust music, effects and speech independently. Select Auto, Stereo, 5.1, 7.1 or Mono output.
- Use the animated launcher, reduce motion when preferred or import the included RecompLauncher manifest. Press **F10** to open the RexLiveless Guide.

## Tested scope

Clean installations and upgrades from the earlier folder layout passed on Windows and under WSL. Both thumbsticks passed offline checks for menu navigation, diagonal movement and switching back to the mouse. Physical controller coverage is limited.

Windows preparation, repeat verification and the RecompLauncher launch command passed on an isolated installation. The in-game settings screenshots were captured at 2560 × 1440. The 4K tower view used a private Direct3D 12 capture session. The 5K street view is an earlier gameplay capture with the graph enabled. These images show individual moments, not comparative benchmarks.

Native Linux preparation, module loading, startup movies, keyboard navigation and the main menu were tested under WSL using software Vulkan. Audio was checked through a disk output device. Physical surround playback, Linux gaming hardware, Steam Deck and Proton remain unverified.

## Known limitations

The first encounter with a shader or pipeline can hitch. Keep your local cache. A complete campaign playthrough and broad hardware testing are outstanding. The translator reports three unresolved jump-table warnings. Both builds started successfully. Public achievement synchronization and internet matchmaking still require signed-in testing.

Keep a backup of your saves. Report issues with the mission, reproduction steps, platform, GPU, renderer, resolution and frame cap. Avoid uploading game files, profiles or account data.
