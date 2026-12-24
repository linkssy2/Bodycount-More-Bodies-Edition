# Bodycount: More Bodies Edition

An unofficial native PC recompilation of **Bodycount**, built on [TGP482’s Xbox360XEXRecomp](https://github.com/TGP482/Xbox360XEXRecomp). Play the campaign with a mouse and keyboard, or jump straight into any of the 17 missions in Bodycount Mode.

**[Downloads](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases)** · **[Installation](docs/INSTALL.md)** · **[Controls](CONTROLS.md)** · **[0.1.3 release notes](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/tag/v0.1.3)** · **[Credits](docs/CREDITS.md)**

[![Street firefight with the in-game graph showing 101.1 FPS, 9.9 ms and Unlimited](docs/images/street-5k.jpg)](docs/images/street-5k.jpg)

*5120 × 2880 gameplay capture. The HUD reads 101.1 FPS and 9.9 ms with the frame limit set to Unlimited. This is one moment in play. Performance varies with hardware and scene.*

> [!IMPORTANT]
> **Bring your own Bodycount Xbox 360 disc image or extracted disc, plus Title Update 1.** Setup checks both and builds the game module locally. The downloads contain no playable game data. Back up existing saves before updating.

**Version 0.1.3** adds **Settings → Game language** to both launchers. Choose Auto, English, Français, Deutsch, Español or Italiano for text and spoken dialogue. Close the game before changing languages.

On Windows 0.1.2, choose **Settings → Check for updates**, then **Install v0.1.3 and restart**. After the launcher restarts, run **Game files → Prepare game** once. For Windows 0.1, native Linux or a launcher that can't reach GitHub, follow the [manual update instructions](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/tag/v0.1.3).

## Start playing

| Download | Run after extracting |
| --- | --- |
| [Windows x64 · ZIP](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/latest/download/Bodycount-More-Bodies-Edition-Windows.zip) | Open **bodycount.exe** in the top folder. Direct3D 12, Direct3D 11 and Vulkan are available. |
| [Native Linux x86-64 · TAR.GZ](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/latest/download/Bodycount-More-Bodies-Edition-Linux-x86_64.tar.gz) | Run `./Bodycount.sh`. The experimental Linux build uses Vulkan. |

[Release notes and SHA-256 checksums](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases/latest) · [All releases and source archives](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/releases)

1. Extract the whole archive into a new writable folder. Keep the launcher and its subfolders together.
2. Place your ISO and Title Update 1 ZIP or raw update in `assets/`. Choose **Install** to detect and verify both files, even if you renamed them.
3. When both files pass, choose **Install** again. The first build takes several minutes. When it finishes, choose **Play**. For files elsewhere or an extracted disc, use **Game files**.

[![Windows launcher using the original title artwork from a user-supplied ISO](docs/images/launcher.png)](docs/images/launcher.png)

*The launcher reads the animated title sequence from your copy of the game. Turn on **Reduce motion** to keep a still frame. The **Install** button changes to **Play** after setup.*

See the [installation guide](docs/INSTALL.md) for supported media, Linux requirements, RecompLauncher import, save locations and troubleshooting.

## In-game options

Open **Options** from the main menu or pause screen. Change settings in the game itself. Select any image below to view the full capture.

<table>
<tr>
<td width="50%"><a href="docs/images/video.png"><img src="docs/images/video.png" alt="Video menu showing Unlimited, V-Sync off, 2560 × 1440, 4× MSAA and 100° field of view"></a><br><strong>Video</strong><br>Choose 30, 60, 90, 120, 144 FPS or Unlimited. Enable the FPS and frame-time graph to check performance while playing.</td>
<td width="50%"><a href="docs/images/keyboard-mouse.png"><img src="docs/images/keyboard-mouse.png" alt="Keyboard and mouse settings with reload on R and activate on E"></a><br><strong>Keyboard and mouse</strong><br>Rebind 19 actions, adjust sensitivity and reticle size, and switch weapons with the wheel. In-game prompts follow your bindings.</td>
</tr>
<tr>
<td width="50%"><a href="docs/images/audio.png"><img src="docs/images/audio.png" alt="Audio menu with separate music, speech, effects and master levels and 7.1 selected"></a><br><strong>Audio</strong><br>Balance music, speech and effects. Choose Auto, Stereo, 5.1, 7.1 or Mono for your speaker layout.</td>
<td width="50%"><a href="docs/images/tower-4k.jpg"><img src="docs/images/tower-4k.jpg" alt="A 3840 × 2160 view over the city from the opening tower"></a><br><strong>World detail</strong><br>Adjust view distance up to 400%, select Original, High or Full detail and shadow distance, and choose shadow maps from 1024 to 8192 pixels per side.</td>
</tr>
</table>

### Tune the picture

- **Unlocked frame rate** — Set **Frame Limit** to **Unlimited** and **V-Sync** to **Off**. Turn on **FPS / Frame Time** to see the graph.
- **Ultrawide** — Use **Desktop** and **Match Display** or select a fixed ratio, including 21:9 and 32:9. The gameplay view expands while menus, movies and the central HUD retain their original framing.
- **Image quality** — Adjust horizontal FOV from 60° to 120°, render scale from 75% to 200%, MSAA up to 4× and texture filtering up to 16×.

### Play your way

Move either thumbstick in the main menu or Pause to take control and hide the pointer. Move or click the mouse to switch back. In Video, Audio and Keyboard & Mouse, use the D-pad or left stick to adjust values and LB or RB to switch columns.

**Campaign** keeps its own progression. In **Bodycount Mode**, scroll through all 17 missions and left-click one to launch it. At a weapon cache, hover to preview a weapon, left-click to equip it as primary or click **Secondary** for the other slot. See the [default bindings](CONTROLS.md).

**F10** opens the RexLiveless Guide. Local play tracks 41 achievements worth 1,000G. Public achievement sync and internet matchmaking still need confirmation with signed-in players.

## Testing and feedback

Setup compiles shaders from your own game files using draw variants observed across all 17 mission openings. It also prepares Direct3D 12 pipelines on supported devices. Unseen effects, driver changes and Vulkan pipeline creation can still cause hitches. Native Linux reached the main menu using software Vulkan under WSL. A full campaign playthrough, physical Linux GPU testing, Steam Deck and Proton testing remain outstanding.

[Report a problem](https://github.com/linkssy2/Bodycount-More-Bodies-Edition/issues) with your build version, OS, GPU, graphics API, frame cap, mission and steps to reproduce. A screenshot or short clip helps. Keep disc files, saves and account data private.

## Credits

- **[TGP482](https://github.com/TGP482)** created [Xbox360XEXRecomp](https://github.com/TGP482/Xbox360XEXRecomp), the foundation of this port.
- **Codemasters** developed and published the original game. Bodycount © 2011 The Codemasters Software Company Limited.
- **[masterspike52](https://github.com/masterspike52/RexLiveless), [SolarCookies](https://github.com/SolarCookies/RexLiveless) and the RexLiveless contributors** developed the Guide and community service client.
- **[elripalda](https://github.com/elripalda/RecompLauncher)** created RecompLauncher. See [tool and library credits](docs/CREDITS.md) for XenonRecomp, Xenia, FFmpeg, SDL, LLVM and the other projects used here.

See [source build notes](docs/BUILDING.md) for the development toolchain and files you need to restore locally. This is an independent fan project.
