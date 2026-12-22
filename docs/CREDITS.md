# Credits and third-party notices

[Project home](../README.md) · [Installation](INSTALL.md) · [Source build notes](BUILDING.md)

## The game and the port

**Codemasters** developed and published *Bodycount*. The game, its presentation, characters, music and other original content belong to their respective rights holders. Bodycount © 2011 The Codemasters Software Company Limited. The images in this repository are screenshots from a local copy of the game and the More Bodies Edition launcher.

**[TGP482](https://github.com/TGP482)** created **[Xbox360XEXRecomp](https://github.com/TGP482/Xbox360XEXRecomp)**. Its PowerPC recompiler and runtime form the foundation of this project. More Bodies Edition uses a modified SDK based on version 0.1.0. See the [SDK license](../sdk/LICENSE) and [third-party notices](../sdk/THIRD_PARTY.txt).

[linkssy2](https://github.com/linkssy2) maintains More Bodies Edition. The PC adaptation includes the launcher, installation workflow, graphics options, keyboard and mouse support, interface changes and title-specific fixes. The project draws on the earlier Condemned 2 and Crackdown ports.

## Runtime and integration

| Project | Contribution |
| --- | --- |
| [XenonRecomp by hedge-dev](https://github.com/hedge-dev/XenonRecomp) | Reference for the SDK’s function layout and instruction hooks. |
| [Xenia](https://github.com/xenia-project/xenia) · Ben Vanik and contributors | Reference for the title update container format. See the [Xenia notice](../tools/title_update/LICENSE.Xenia). |
| [masterspike52/RexLiveless](https://github.com/masterspike52/RexLiveless/tree/444ef71ba3ee906526e7b96a5f442ceb1a7836fc) and [SolarCookies/RexLiveless](https://github.com/SolarCookies/RexLiveless) | Guide and community service client, adapted to the runtime. |
| [RecompLauncher by elripalda](https://github.com/elripalda/RecompLauncher) | Manager integration through the platform-specific installation manifests. |
| [SDL](https://github.com/libsdl-org/SDL) and [FAudio](https://github.com/FNA-XNA/FAudio) | Input and controller support, Linux windowing and audio output. |
| [FFmpeg](https://ffmpeg.org/) and [BtbN’s Windows builds](https://github.com/BtbN/FFmpeg-Builds) | Audio codecs and the separate [title movie player](TITLE-FFMPEG.md). |
| [DirectX Shader Compiler](https://github.com/microsoft/DirectXShaderCompiler), [Vulkan Headers](https://github.com/KhronosGroup/Vulkan-Headers) and [bcdec by iOrange](https://github.com/iOrange/bcdec) | Shader compilation, graphics API definitions and texture decoding. |
| [Dear ImGui](https://github.com/ocornut/imgui) and [toml++](https://github.com/marzer/tomlplusplus) | Guide UI and settings. The PC options pages use Bodycount’s in-game menus. |

## Build and interface tools

The project uses [LLVM, Clang and LLD](https://llvm.org/), [LLVM-MinGW](https://github.com/mstorsjo/llvm-mingw), [CMake](https://cmake.org/), [Ninja](https://ninja-build.org/), Visual Studio, the Windows SDK, [Python](https://www.python.org/), .NET Framework and WPF, [GTK](https://www.gtk.org/) and [PyGObject](https://pygobject.gnome.org/). OpenAI Codex assisted with development, testing and documentation.

The Guide uses Microsoft’s Selawik font, Kenney Input Prompts, gamer pictures credited to u/EKAJ13, [nlohmann/json](https://github.com/nlohmann/json) and [stb](https://github.com/nothings/stb). See the [Guide integration notes](../third_party/rexliveless/README.md).

## Distribution

Each dependency retains its own terms. Check `support/licenses/` on Windows or `licenses/` on Linux for the bundled notices. The SDK’s license applies to the SDK. It does not grant rights to the original game or third-party assets. The standalone packages require the player’s own disc and update.

**Review status** · Bodycount-specific redistribution permission for the RexLiveless integration and its artwork still needs confirmation before public distribution. The [source dependency list](../third_party/SOURCE_REQUIRED.md) describes the files excluded from this snapshot.
