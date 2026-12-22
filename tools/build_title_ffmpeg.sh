#!/usr/bin/env bash
# Build from a clean FFmpeg 8.1.2 source tree on Linux. No downloads or game media.
# Windows uses LLVM-MinGW's headers and CRT. Set LLVM_MINGW to its prefix.
set -euo pipefail
if (( $# != 2 )); then
    echo "Usage: bash tools/build_title_ffmpeg.sh linux|windows /path/to/ffmpeg-8.1.2" >&2
    exit 2
fi
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
src=$(realpath -- "$2")
[[ $(cat "$src/RELEASE") == 8.1.2 ]] || { echo "Expected FFmpeg 8.1.2" >&2; exit 2; }
options=(--disable-everything --disable-autodetect --disable-network --disable-doc
         --disable-debug --disable-ffplay --disable-ffprobe --disable-avdevice
         --disable-x86asm --enable-small --enable-ffmpeg --enable-protocol=file
         --enable-demuxer=bink --enable-decoder=bink --enable-filter=scale)
work=$(mktemp -d /tmp/bodycount-ffmpeg.XXXXXXXX)
cd "$work"
case "$1" in
    linux)
        options+=(--cc=clang-22 --enable-protocol=pipe --enable-encoder=rawvideo --enable-muxer=rawvideo)
        binary=ffmpeg
        target=title-ffmpeg-linux
        ;;
    windows)
        : "${LLVM_MINGW:?Set LLVM_MINGW to the LLVM-MinGW 22 prefix}"
        export LLVM_MINGW
        mkdir -p resource/lib/windows
        ln -s "$(clang-22 -print-resource-dir)/include" resource/include
        cp "$LLVM_MINGW/lib/clang/22/lib/windows/libclang_rt.builtins-x86_64.a" resource/lib/windows/
        export FF_RESOURCE="$work/resource"
        # Keep local absolute paths out of the embedded configure command.
        cat >ff-mingw-clang <<'WRAPPER'
#!/bin/sh
exec clang-22 --target=x86_64-w64-mingw32 -rtlib=compiler-rt -unwindlib=none -fuse-ld=lld \
    --sysroot="$LLVM_MINGW/x86_64-w64-mingw32" -resource-dir="$FF_RESOURCE" \
    -isystem "$LLVM_MINGW/include" -Wno-unused-command-line-argument "$@"
WRAPPER
        chmod +x ff-mingw-clang
        export PATH="$work:$PATH"
        options+=(--enable-cross-compile --target-os=mingw32 --arch=x86_64 --cc=ff-mingw-clang
                  --ar=llvm-ar-14 --ranlib=llvm-ranlib-14 --nm=llvm-nm-14 --strip=llvm-strip-14
                  --disable-pthreads --enable-w32threads --enable-protocol=pipe
                  --enable-encoder=rawvideo --enable-muxer=rawvideo)
        binary=ffmpeg.exe
        target=title-ffmpeg.exe
        ;;
    *) echo "Unknown target" >&2; exit 2 ;;
esac
echo "Building $target in $work"
"$src/configure" "${options[@]}"
make -j"${JOBS:-10}" "$binary"
mkdir -p "$root/out/launcher"
install -m 755 "$binary" "$root/out/launcher/$target"
