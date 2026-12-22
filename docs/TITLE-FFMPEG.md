# FFmpeg title player

The launcher uses a separate, replaceable FFmpeg 8.1.2 program under the GNU Lesser General Public License, version 2.1 or later. The program reads Bink video from the player's own disc and writes raw frames to a local pipe. It contains no game media.

The source is [FFmpeg 8.1.2](https://ffmpeg.org/releases/ffmpeg-8.1.2.tar.xz). The accompanying build script records the configuration for each target. Run it in a Linux build environment with Clang 22 and GNU make, using an unpacked source tree. The Windows cross-build additionally uses LLVM-MinGW and LLVM tools.

```sh
bash tools/build_title_ffmpeg.sh linux /path/to/ffmpeg-8.1.2
LLVM_MINGW=/path/to/llvm-mingw bash tools/build_title_ffmpeg.sh windows /path/to/ffmpeg-8.1.2
```

The packaged copy of the script is named `build.sh`. The Windows player lives at `support/payload/title-ffmpeg.exe` and the Linux player at `lib/title-ffmpeg`. An absent or unsupported player leaves the fallback artwork available.
