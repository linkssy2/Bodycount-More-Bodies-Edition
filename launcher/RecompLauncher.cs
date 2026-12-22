using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

namespace MoreBodies
{
    // RecompLauncher owns the UI and tracks this process for the game's lifetime.
    internal static class RecompLauncher
    {
        static string Quote(string arg)
        {
            if (arg.Contains("\"")) throw new ArgumentException("Invalid path.");
            return "\"" + arg + new string('\\', arg.Length - arg.TrimEnd('\\').Length) + "\"";
        }

        static int Main(string[] args)
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            try
            {
                Environment.SetEnvironmentVariable("RECOMPLAUNCHER", "1");
                if (args.Length == 1 && args[0] == "launch")
                {
                    var prefs = Path.Combine(Runtime.CacheDir, "preferences.ini");
                    bool skip = File.Exists(prefs) && File.ReadLines(prefs).Contains("skip_intro=1");
                    using (var game = Runtime.Launch(skip))
                    {
                        game.WaitForExit();
                        return game.ExitCode;
                    }
                }
                if (args.Length == 0 || args[0] != "prepare" ||
                    args.Skip(1).Any(a => !a.StartsWith("--game=", StringComparison.Ordinal) &&
                                         !a.StartsWith("--update=", StringComparison.Ordinal)))
                    throw new ArgumentException("Use prepare [--game=PATH] [--update=PATH] or launch.");
                if (Runtime.IsRunning()) throw new InvalidOperationException("Close Bodycount before preparing files.");
                var start = Runtime.PythonCommand("setup_backend.py", String.Join(" ", args.Select(Quote)));
                using (var setup = Process.Start(start))
                {
                    setup.ErrorDataReceived += (sender,e) => { if (e.Data != null) Console.Error.WriteLine(e.Data); };
                    setup.BeginErrorReadLine();
                    string line;
                    while ((line = setup.StandardOutput.ReadLine()) != null) Console.WriteLine(line);
                    setup.WaitForExit();
                    return setup.ExitCode;
                }
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine(ex.Message);
                return 1;
            }
        }
    }
}
