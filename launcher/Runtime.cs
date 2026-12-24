using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace MoreBodies
{
    internal static class Runtime
    {
#if LAUNCHER_TESTING
        internal static readonly string Root = Directory.GetCurrentDirectory();
#else
        internal static readonly string Root = Path.GetDirectoryName(typeof(Runtime).Assembly.Location);
#endif
        internal static readonly string AssetsDir = Path.Combine(Root, "assets");
#if LAUNCHER_PORTABLE
        internal static readonly string ContentDir = Path.Combine(AssetsDir, "installed");
        internal static readonly string GameDir = Path.Combine(Root, "game");
        internal static readonly string PayloadDir = Path.Combine(Root, @"support\payload");
        internal static readonly string CacheDir = Path.Combine(Root, @"support\launcher");
        internal static bool NeedsPrepare { get { return File.Exists(Path.Combine(Root, @"support\.prepare-required")); } }

        // Route extracted copies to Prepare even when the generated DLL needs rebuilding.
        // This is a setup hint only. Play always checks the full installed layout below.
        static bool HasDisc(string dir) { return File.Exists(Path.Combine(dir, @"disc\default.xex")); }
        static bool HasUpdate(string dir)
        {
            return File.Exists(Path.Combine(dir, @"update\default.xexp")) ||
                File.Exists(Path.Combine(dir, @"update\default.xex"));
        }

        internal static bool HasMedia
        {
            // Prepare can resume if it moved the disc but not the update.
            get { return (HasDisc(ContentDir) || HasDisc(AssetsDir)) &&
                (HasUpdate(ContentDir) || HasUpdate(AssetsDir)); }
        }

        internal static bool NeedsMigration
        {
            get { return (!HasDisc(ContentDir) || !HasUpdate(ContentDir)) && HasMedia; }
        }

        internal static bool NeedsSources
        {
            get { return !NeedsPrepare && !File.Exists(Path.Combine(GameDir, "Bodycount.dll")) && !HasMedia; }
        }
#else
        internal static readonly string ContentDir = AssetsDir;
        internal static readonly string GameDir = Path.Combine(Root, @"out\build\release");
        internal static readonly string PayloadDir = Path.Combine(Root, "launcher");
        internal static readonly string CacheDir = Path.Combine(Root, @"out\launcher");
#endif
        internal static readonly string LogsDir = Path.Combine(GameDir, "logs");
        internal static readonly string SavesDir = Path.Combine(GameDir, @"hdd\hdd\Content");
        static readonly string GameExe = Path.Combine(GameDir, "Bodycount.exe");

        static readonly string[] Binaries = {
            "Bodycount.exe", "Bodycount.dll", "dxcompiler.dll", "dxil.dll",
            "avcodec-62.dll", "avutil-60.dll", "swresample-6.dll"
        };

        // Fast startup checks. Full verification belongs to setup and FindBodycount.
        static readonly string[] Assets = {
            @"disc\default.xex", @"disc\data_x360\config_platform.dat",
            @"disc\data_x360\NeFS\x360_000.nfs", @"disc\data_x360\NeFS\x360_000.000",
            @"update\default.xex", @"update\nefs\x360_000.000", @"update\nefs\x360_000.nfs",
            @"update\system\memory_map_application.dat", @"pc\system\memory_map_update.dat",
            @"pc\platform\config_platform.dat", @"pc\mission\x360_000.040",
            @"pc\gui\menus\in_game\pc_menus.xml", @"pc\gui\gui_composite_groups.xml",
            @"pc\gui\composite_groups\hud\hud_prompts.xml", @"pc\gui\composite_groups\hud\pc_osb.xml",
            @"pc\gui\composite_groups\hud\hud_hit_indicators.xml",
            @"pc\gui\composite_groups\screens\in_game\combat_console\combat_console.xml"
        };

        static bool Present(string dir, string name)
        {
            var file = new FileInfo(Path.Combine(dir, name));
            return file.Exists && file.Length > 0;
        }

        internal static string Readiness()
        {
            try { return CheckFiles(); }
            catch (IOException ex) { return ex.Message; }
            catch (UnauthorizedAccessException ex) { return ex.Message; }
        }

        static string CheckFiles()
        {
#if LAUNCHER_PORTABLE
            if (NeedsPrepare) return "Update installed. Select Prepare game in Game files before playing.";
#endif
            foreach (string name in Binaries)
            {
                if (Present(GameDir, name)) continue;
#if LAUNCHER_PORTABLE
                if (name == "Bodycount.dll") continue; // Created by Prepare after verifying the disc and TU1.
                return "Missing game\\" + name + ". Restore the portable package.";
#else
                return "Missing " + name + ". Prepare game files to build the game.";
#endif
            }

            // The SDK takes the first assets folder above the executable.
            for (var dir = new DirectoryInfo(GameDir); dir != null &&
                !String.Equals(dir.FullName, Root, StringComparison.OrdinalIgnoreCase); dir = dir.Parent)
            {
                string extra = Path.Combine(dir.FullName, "assets");
                if (Directory.Exists(extra)) return "Move the extra assets folder before playing. Found " + extra;
            }

            string assets = ContentDir;
#if LAUNCHER_PORTABLE
            if (NeedsSources)
                return "Add the disc and Title Update 1 to assets, or choose them below.";
            if (NeedsMigration)
                return "Previous installation found. Select Prepare game to move it into assets\\installed.";
            // The module can exist before setup finishes preparing shaders.
            if (!Present(GameDir, "Bodycount.dll") || !Present(assets, ".bodycount-ready-v1.json"))
                return "Setup is incomplete. Select Prepare game to finish installation.";
#endif
            foreach (string name in Assets)
                if (!Present(assets, name)) return "Prepare game files. Missing " + name + ".";
            // Confirm the two supported images without scanning the entire disc before Play.
            using (var rows = new StreamReader(typeof(Runtime).Assembly.GetManifestResourceStream("MoreBodies.Hashes")))
            using (var sha = SHA256.Create())
            {
                string line;
                int matched = 0;
                while ((line = rows.ReadLine()) != null)
                {
                    string[] fields = line.Split(new[] { ' ' }, 3);
#if LAUNCHER_PORTABLE
                    var file = new FileInfo(Path.Combine(assets, fields[2]));
                    if (!file.Exists) return "Prepare game files. Missing " + fields[2] + ".";
                    if (file.Length != Int64.Parse(fields[1]))
                        return "Unexpected " + fields[2] + ". Verify your disc and Title Update 1.";
#endif
                    if (!line.EndsWith("/default.xex", StringComparison.Ordinal)) continue;
                    using (var stream = File.OpenRead(Path.Combine(assets, fields[2])))
                    {
                        string hash = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
                        if (!String.Equals(hash, fields[0], StringComparison.OrdinalIgnoreCase))
                            return "Unexpected " + fields[2] + ". Verify your disc and Title Update 1.";
                        matched++;
                    }
                }
                if (matched != 2) return "Incomplete game manifest. Rebuild the launcher.";
            }
            return null;
        }

        internal static bool IsRunning()
        {
            bool running = false;
            foreach (var process in Process.GetProcessesByName("Bodycount"))
            using (process)
            {
                try
                {
                    if (String.Equals(process.MainModule.FileName, GameExe, StringComparison.OrdinalIgnoreCase))
                        running = true;
                }
                catch (InvalidOperationException) { } // Game exited during enumeration.
                catch (Win32Exception ex)
                {
                    // An elevated or still-starting game may not expose its path yet.
                    if (ex.NativeErrorCode == 5 || ex.NativeErrorCode == 299) running = true;
                }
            }
            return running;
        }

        internal static ProcessStartInfo GameStart(bool skipIntro = false)
        {
            var start = new ProcessStartInfo(GameExe) { WorkingDirectory = GameDir, UseShellExecute = false };
            if (skipIntro) start.EnvironmentVariables["BODYCOUNT_SKIP_INTRO"] = "1";
            else start.EnvironmentVariables.Remove("BODYCOUNT_SKIP_INTRO");
            return start;
        }

        internal static T WhileGameIdle<T>(Func<T> action)
        {
            using (var gate = new Mutex(false, @"Local\XEXRecomp.Bodycount.Launch"))
            {
                bool acquired;
                try { acquired = gate.WaitOne(0); }
                catch (AbandonedMutexException) { acquired = true; }
                if (!acquired) throw new InvalidOperationException("Another launch is in progress.");
                try
                {
                    if (IsRunning()) throw new InvalidOperationException("Bodycount is already running.");
                    return action();
                }
                finally { gate.ReleaseMutex(); }
            }
        }

        internal static Process Launch(bool skipIntro = false)
        {
            return WhileGameIdle(() => {
                string problem = Readiness();
                if (problem != null) throw new InvalidOperationException(problem);
                return Process.Start(GameStart(skipIntro));
            });
        }

#if LAUNCHER_PORTABLE
        internal static string Python()
        {
            string dir = Path.Combine(PayloadDir, "python");
            foreach (string name in new[] { "python.exe", "python312.dll", "python312._pth" })
                if (!Present(dir, name))
                    throw new FileNotFoundException("Restore the bundled setup runtime in support\\payload\\python.");
            return Path.Combine(dir, "python.exe");
        }
#else
        static IEnumerable<string> PythonDirectories()
        {
            yield return Path.Combine(CacheDir, "python");
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? "";
            yield return Path.Combine(local, @"Programs\Python\Python312");
            foreach (string entry in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
                yield return entry.Trim().Trim('"');
            foreach (string version in new[] { "Python314", "Python313", "Python312", "Python311" })
            {
                yield return Path.Combine(local, @"Programs\Python", version);
                yield return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), version);
            }
        }

        internal static string Python()
        {
            foreach (string dir in PythonDirectories())
            {
                try
                {
                    if (!Path.IsPathRooted(dir)) continue;
                    string exe = Path.Combine(dir, "python.exe");
                    if (!File.Exists(exe)) continue;
                    var version = FileVersionInfo.GetVersionInfo(exe);
                    if (version.ProductMajorPart == 3 && version.ProductMinorPart >= 11) return exe;
                }
                catch (ArgumentException) { }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
                catch (Win32Exception) { }
            }
            throw new FileNotFoundException("Install Python 3.11 or newer to prepare or verify game files.");
        }
#endif

        internal static ProcessStartInfo PythonCommand(string script, string arguments)
        {
            string path = Path.Combine(PayloadDir, script);
            if (!File.Exists(path)) throw new FileNotFoundException("Missing launcher component " + script);
#if LAUNCHER_PORTABLE
            const string flags = "-I -B -X utf8 ";
#else
            const string flags = "-B ";
#endif
            var start = new ProcessStartInfo(Python(), flags + "\"" + path + "\" " + arguments) {
                WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            start.EnvironmentVariables["PYTHONUTF8"] = "1";
            return start;
        }

        internal static void OpenFolder(string path)
        {
            if (path == SavesDir && Directory.Exists(GameDir))
                Directory.CreateDirectory(path);
            if (!Directory.Exists(path)) throw new DirectoryNotFoundException("Folder not found: " + path);
            using (Process.Start(new ProcessStartInfo(path) { UseShellExecute = true, Verb = "open" })) { }
        }
    }
}
