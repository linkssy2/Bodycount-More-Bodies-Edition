using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace MoreBodies
{
    internal sealed partial class Launcher
    {
        WriteableBitmap title;
        Process decoder;
        TaskCompletionSource<bool> resumeTitle;
        bool loadingTitle;
        string lastSource;

        // The same verified 1280 x 720, 25 fps title loop is used in every language.
        // Only one decoded frame is queued. When inactive the pipe holds the decoder
        // at the current position, without a media file or a growing frame cache.
        static void ReadFrame(Stream stream, byte[] pixels)
        {
            for (int offset = 0; offset < pixels.Length; )
            {
                int count = stream.Read(pixels, offset, pixels.Length - offset);
                if (count == 0) throw new EndOfStreamException();
                offset += count;
            }
        }

        static string FindMovie(string selected)
        {
            var command = Runtime.PythonCommand("title_art.py", selected == null ? "" : Quote(selected));
            using (var process = Process.Start(command))
            {
                process.BeginErrorReadLine();
                string path = process.StandardOutput.ReadLine();
                process.WaitForExit();
                return process.ExitCode == 0 && File.Exists(path) ? path : null;
            }
        }

        void StopTitle()
        {
            if (resumeTitle != null) resumeTitle.TrySetResult(false);
            if (decoder == null) return;
            try { if (!decoder.HasExited) decoder.Kill(); }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
            decoder.Dispose();
            decoder = null;
        }

#if LAUNCHER_PORTABLE
        void ReleaseLegacyTitle()
        {
            // A paused decoder can still lock the old disc directory during migration.
            lastSource = null;
            StopTitle();
            title = null;
            Find<Image>("TitleMovie").Source = null;
            Find<Canvas>("FallbackArt").Visibility = Find<Canvas>("FallbackLogo").Visibility = Visibility.Visible;
        }
#endif

        async void LoadTitle()
        {
            if (closed || running || busy || loadingTitle || title != null || page != "Home") return;
            string selected = disc;
#if LAUNCHER_PORTABLE
            selected = selected ?? assetDisc;
#endif
            loadingTitle = true;
            try
            {
                string assets = Runtime.AssetsDir;
                const string movie = @"disc\data\gui\video\press_start.bik";
                string installed = Path.Combine(Runtime.ContentDir, movie);
#if LAUNCHER_PORTABLE
                if (!File.Exists(installed)) installed = Path.Combine(assets, movie);
#endif
                string source = selected ?? assets;
                string stamp = source + "|" + File.GetLastWriteTimeUtc(source).Ticks + "|" +
                    File.GetLastWriteTimeUtc(installed).Ticks;
                // Creating a large ISO updates the directory before the copy finishes.
                if (selected == null && !File.Exists(installed) && Directory.Exists(assets))
                    foreach (var iso in new DirectoryInfo(assets).EnumerateFiles("*.iso"))
                        stamp += "|" + iso.Name + "|" + iso.Length + "|" + iso.LastWriteTimeUtc.Ticks;
                if (lastSource == stamp) return;
                lastSource = stamp;
#if LAUNCHER_PORTABLE
                string helper = Path.Combine(Runtime.PayloadDir, "title-ffmpeg.exe");
#else
                string helper = Path.Combine(Cache, "title-ffmpeg.exe");
#endif
                if (!File.Exists(helper)) return;
                var path = await Task.Run(() => FindMovie(selected));
#if LAUNCHER_PORTABLE
                if (closed || path == null || lastSource != stamp || selected != (disc ?? assetDisc)) return;
#else
                if (closed || path == null || selected != disc) return;
#endif
                var command = new ProcessStartInfo(helper, "-nostdin -loglevel error -stream_loop -1 -i " +
                    Quote(path) + " -an -pix_fmt bgra -f rawvideo pipe:1") {
                    UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
                    RedirectStandardError = true, WorkingDirectory = Runtime.Root
                };
                decoder = Process.Start(command);
                decoder.BeginErrorReadLine();
                var pipe = decoder.StandardOutput.BaseStream;
                var pixels = new byte[1280 * 720 * 4];
                var clock = Stopwatch.StartNew();
                long nextFrame = 0;
                while (!closed)
                {
                    if (title != null && !moving)
                    {
                        resumeTitle = new TaskCompletionSource<bool>();
                        if (!await resumeTitle.Task) return;
                        resumeTitle = null;
                        nextFrame = clock.ElapsedMilliseconds;
                    }
                    await Task.Run(() => ReadFrame(pipe, pixels));
                    if (closed || decoder == null) return;
                    if (title == null)
                    {
                        title = new WriteableBitmap(1280, 720, 96, 96, PixelFormats.Bgr32, null);
                        Find<Image>("TitleMovie").Source = title;
                        Find<Canvas>("FallbackArt").Visibility = Find<Canvas>("FallbackLogo").Visibility = Visibility.Collapsed;
                        Motion();
                        nextFrame = clock.ElapsedMilliseconds;
                    }
                    title.WritePixels(new Int32Rect(0, 0, 1280, 720), pixels, 1280 * 4, 0);
                    nextFrame = Math.Max(nextFrame + 40, clock.ElapsedMilliseconds);
                    int delay = (int)(nextFrame - clock.ElapsedMilliseconds);
                    if (delay > 0) await Task.Delay(delay);
                }
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
            finally
            {
                loadingTitle = false;
                StopTitle();
            }
        }
    }
}
