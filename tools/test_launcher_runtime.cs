using System;
using System.IO;

namespace MoreBodies
{
    internal static class RuntimeTests
    {
        // Run from the launcher folder. Never start the game or change its files.
        internal static void Run()
        {
            string problem = Runtime.Readiness();
            if (problem != null) throw new InvalidOperationException(problem);
            if (!File.Exists(Runtime.Python())) throw new Exception("Setup Python missing.");

            var skip = Runtime.GameStart(true);
            var play = Runtime.GameStart();
            if (skip.EnvironmentVariables["BODYCOUNT_SKIP_INTRO"] != "1" ||
                play.EnvironmentVariables.ContainsKey("BODYCOUNT_SKIP_INTRO"))
                throw new Exception("Intro skipping must be opt-in.");
#if LAUNCHER_PORTABLE
            string release = Path.Combine(Runtime.Root, "game");
            if (Runtime.PayloadDir != Path.Combine(Runtime.Root, @"support\payload") ||
                Runtime.CacheDir != Path.Combine(Runtime.Root, @"support\launcher") ||
                Runtime.Python() != Path.Combine(Runtime.PayloadDir, @"python\python.exe"))
                throw new Exception("Portable installation paths changed.");
            var setup = Runtime.PythonCommand("setup_backend.py", "verify");
            if (setup.FileName != Runtime.Python() || !setup.Arguments.StartsWith("-I -B -X utf8 ") ||
                setup.WorkingDirectory != Runtime.Root)
                throw new Exception("Portable setup must run its isolated interpreter.");
#else
            string release = Path.Combine(Runtime.Root, @"out\build\release");
#endif
            foreach (var start in new[] { skip, play })
            {
                if (start.UseShellExecute || start.WorkingDirectory != release ||
                    start.FileName != Path.Combine(release, "Bodycount.exe") || start.Arguments != "")
                    throw new Exception("Game path or default save instance changed.");
                if (start.EnvironmentVariables["BODYCOUNT_REXLIVELESS"] !=
                    Environment.GetEnvironmentVariable("BODYCOUNT_REXLIVELESS"))
                    throw new Exception("RexLiveless preference changed.");
            }
            foreach (string name in typeof(Launcher).Assembly.GetManifestResourceNames())
                if (name != "MoreBodies.Icon" && name != "MoreBodies.Hashes" && name != "MoreBodies.MainWindow")
                    throw new Exception("Unexpected launcher resource: " + name);
        }
    }
}
