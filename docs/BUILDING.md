# Source build notes

[Player installation](INSTALL.md) · [Project home](../README.md)

The source snapshot is for development. Use the [portable packages](https://gitlab.com/linkssy4/bodycount-more-bodies-edition/-/releases) to play. The standalone setup compilers build the guest module on the player’s machine. The source snapshot has no prebuilt module or game files.

## Dependencies

First restore the 30 build-time inputs in [the dependency manifest](../third_party/SOURCE_REQUIRED.md). The snapshot omits one upstream SDK file and the Guide images listed there. Verify their hashes before building.

Windows development requires a 64-bit Visual Studio C++ toolchain with Clang, the Windows SDK, CMake 3.25+, Ninja and Python 3.11+. The launcher uses the .NET Framework 4.8 compiler. The Windows packaging scripts expect Python 3.12 and the dependency notices and redistributable files referenced in `tools/package_windows.py`.

## Local build

Place your own supported ISO and TU1 ZIP in the project root. The development scripts use the names `Bodycount (USA, Europe) (En,Fr,De,Es,It).iso` and `Bodycount (World) (v1).zip`. The portable launcher also supports selecting your own paths.

```powershell
.\tools\title_update\build.cmd
.\prepare.cmd
.\build.cmd
```

The first step builds the title update helper. Preparation checks the disc and update, then creates the local PC menu and mission files. A mismatched file stops the process. Keep the generated folders out of version control.

For a Windows shipping host, use `.\build.cmd --shipping`. See [launcher build steps](../launcher/README.md#portable-windows-package) and [title player build steps](TITLE-FFMPEG.md). For Linux, the build expects the generated host bindings, Clang/LLD 22, SDL, FAudio, FFmpeg, DXC, Vulkan headers, OpenSSL, libpng and the native dependencies in `linux/CMakeLists.txt`. AppImage packaging also uses patchelf and SquashFS tools. Supply the Type 2 `runtime-x86_64` and `appimage-license.txt` in `out/appimage-deps/` or pass their folder with `--runtime-dir`. The packager checks both digests.

```sh
bash tools/build_linux.sh
python3 -B tools/package_linux.py
```

Release engineering scripts refer to the shared dependency caches from the Condemned 2 and Crackdown development trees. Supply those paths or adjust them for the local toolchain. Rebuilding solely from a clean checkout on a second machine has not been verified. These build prerequisites are separate from the player downloads.
