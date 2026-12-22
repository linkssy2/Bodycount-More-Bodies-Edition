using Microsoft.Win32;
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Interop;

namespace MoreBodies
{
    internal sealed partial class Launcher
    {
        string disc, update, cancelFile;
        bool closePending;
        const string Help = "Verify the installed game or choose sources to check and prepare missing files.";
        sealed class Owner : System.Windows.Forms.IWin32Window
        {
            public IntPtr Handle { get; set; }
        }

        void BindSetup()
        {
            Click("Iso", () => Pick(true));
            Click("Folder", () => {
                using (var dialog = new System.Windows.Forms.FolderBrowserDialog {
                    Description = "Select the extracted Bodycount disc folder containing default.xex.", ShowNewFolderButton = false })
                {
                    var owner = new Owner { Handle = new WindowInteropHelper(Window).Handle };
                    if (dialog.ShowDialog(owner) == System.Windows.Forms.DialogResult.OK)
                    {
                        disc = dialog.SelectedPath;
                        Sources();
                    }
                }
            });
            Click("Update", () => Pick(false));
            Click("Reset", () => { disc = update = null; Sources(); Refresh(); });
            Click("Prepare", () => StartSetup("prepare"));
            Click("Verify", () => StartSetup("verify"));
            Click("Cancel", () => CancelSetup(false));
            Sources();
#if LAUNCHER_PORTABLE
            bool managed = Environment.GetEnvironmentVariable("RECOMPLAUNCHER") == "1";
            Button("CheckUpdate").Visibility = Visibility.Visible;
            Button("CheckUpdate").IsEnabled = !managed;
            Label("ReleaseInfo").Text = managed ? "RecompLauncher manages updates." : "Portable edition  /  Title Update 1";
            if (!managed) Click("CheckUpdate", CheckUpdates);
#else
            if (File.Exists(Path.Combine(Runtime.PayloadDir, "release.json")))
            {
                Button("CheckUpdate").Visibility = Visibility.Visible;
                Label("ReleaseInfo").Text = "Windows release";
                Click("CheckUpdate", CheckUpdates);
            }
#endif
        }

        void Pick(bool game)
        {
            var picker = new OpenFileDialog {
                Title = game ? "Choose the Bodycount disc" : "Choose Bodycount Title Update 1",
                Filter = game ? "Xbox 360 disc (*.iso)|*.iso" : "Title update ZIP or raw package|*.zip;*tu*|All files|*.*",
                CheckFileExists = true
            };
            if (picker.ShowDialog(Window) != true) return;
            if (game) disc = picker.FileName;
            else update = picker.FileName;
            Sources();
        }

        void Sources()
        {
            Label("Disc").Text = disc ?? "Auto  /  Installed disc or local ISO";
            Label("Package").Text = update ?? "Auto  /  Installed update or local ZIP";
            Label("Disc").ToolTip = disc;
            Label("Package").ToolTip = update;
            Progress(0, Help, false);
        }

        void FileStatus()
        {
            Label("InstallStatus").Text = running ? "Close Bodycount before checking or preparing files." :
                issue ?? "Bodycount and Title Update 1 installed";
#if LAUNCHER_PORTABLE
            Label("ShaderStatus").Text = "Bodycount builds its shader cache on this PC as you play.";
#else
            string cache = Path.Combine(Runtime.Root, @"assets\pc\d3d12");
            bool seeded = File.Exists(Path.Combine(cache, "shaders.bin")) && File.Exists(Path.Combine(cache, "pipelines.bin"));
            Label("ShaderStatus").Text = seeded ? "Direct3D 12   /   Shader and pipeline starter caches found" :
                "Direct3D 12   /   The game will compile missing shaders locally.";
#endif
            foreach (string id in new[] { "Iso", "Update", "Folder", "Verify", "Prepare", "Reset" })
                Button(id).IsEnabled = !busy && !running;
            Button("Back").IsEnabled = !busy;
            Button("Cancel").Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            Button("Verify").Visibility = Button("Prepare").Visibility = busy ? Visibility.Collapsed : Visibility.Visible;
        }

        void Progress(int percent, string text, bool failed)
        {
            Label("ProgressLabel").Text = text;
            Label("ProgressLabel").ToolTip = text;
            Label("ProgressLabel").Foreground = failed ? Brushes.Orange : (Brush)Window.Resources["Soft"];
            var meter = Find<System.Windows.Shapes.Rectangle>("Meter");
            meter.Width = 896 * Math.Min(100, Math.Max(0, percent)) / 100.0;
            meter.Fill = failed ? Brushes.Orange : Brushes.DeepSkyBlue;
        }

        static string Quote(string path)
        {
            // Windows doubles trailing separators before a closing quote (e.g. D:\).
            if (path.Contains("\"")) throw new ArgumentException("Invalid file path.");
            return "\"" + path + (path.EndsWith("\\") ? "\\" : "") + "\"";
        }

#if LAUNCHER_PORTABLE
        string updateTag;
        bool installing;

        async Task<string> UpdateHelper(string script, string arguments)
        {
            using (var process = Process.Start(Runtime.PythonCommand(script, arguments)))
            {
                var errors = process.StandardError.ReadToEndAsync();
                string result = null, line;
                while ((line = await process.StandardOutput.ReadLineAsync()) != null)
                {
                    var parts = line.Split(new[] { ' ' }, 3);
                    int percent;
                    if (installing && parts.Length == 3 && parts[0] == "PROGRESS" &&
                        Int32.TryParse(parts[1], out percent) && percent >= 0 && percent <= 100)
                        Label("ReleaseInfo").Text = percent + "%   /   " + parts[2];
                    else if (line.Length > 0) result = result == null ? line : result + "\n" + line;
                }
                string error = (await errors).Trim();
                await Task.Run(() => process.WaitForExit());
                if (process.ExitCode != 0)
                    throw new InvalidOperationException(error.Length > 0 ? error :
                        installing ? "Installation failed. Check for updates again." : result ?? "Unable to check for updates.");
                return result ?? "";
            }
        }

        async void CheckUpdates()
        {
            var button = Button("CheckUpdate");
            if (!button.IsEnabled || busy) return;
            var info = Label("ReleaseInfo");
            info.Foreground = (Brush)Window.Resources["Soft"];
            bool restart = false;
            button.IsEnabled = false;
            try
            {
                if (running || Runtime.IsRunning())
                    throw new InvalidOperationException("Close Bodycount before updating.");
                if (updateTag == null)
                {
                    info.Text = "Checking for updates…";
                    string result = await UpdateHelper("check_updates.py", "");
                    if (closed) return;
                    if (!result.StartsWith("update|", StringComparison.Ordinal))
                    {
                        info.Text = result.Length > 0 ? result : "Unable to check for updates.";
                        return;
                    }
                    string tag = result.Substring(7);
                    if (!System.Text.RegularExpressions.Regex.IsMatch(tag,
                        @"\Av?(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){1,2}\z"))
                        throw new InvalidDataException("Invalid update version. Check again.");
                    updateTag = tag;
                    info.Text = "An update is available. Installing it will restart the launcher.";
                    return;
                }

                // Only a second click on the versioned install button authorizes replacement.
                string version = updateTag;
                updateTag = null;
                busy = installing = true;
                Window.IsEnabled = false;
                button.Content = "Installing " + version;
                info.Text = "Checking installed files…";
                string reply;
                using (var current = Process.GetCurrentProcess())
                    reply = await UpdateHelper("install_update.py", "--install " + version + " --wait-pid " + current.Id);
                if (reply != "restart") throw new InvalidDataException("The updater did not confirm the restart. Check again.");
                restart = true;
            }
            catch (Exception error)
            {
                info.Foreground = Brushes.Orange;
                info.Text = error.GetBaseException().Message;
            }
            finally
            {
                if (installing)
                {
                    busy = installing = false;
                    Window.IsEnabled = true;
                    if (!restart) Status();
                }
                button.Content = updateTag == null ? "Check for updates" : "Install " + updateTag + " and restart";
                button.IsEnabled = true;
                if (!closed && !restart && page == "Preferences" && Window.IsActive) button.Focus();
            }
            if (restart) Window.Close();
        }
#else
        async void CheckUpdates()
        {
            Button("CheckUpdate").IsEnabled = false;
            try
            {
                using (var process = Process.Start(Runtime.PythonCommand("check_updates.py", "")))
                {
                    var errors = process.StandardError.ReadToEndAsync();
                    var result = await process.StandardOutput.ReadToEndAsync();
                    await errors;
                    if (!closed)
                        MessageBox.Show(Window, String.IsNullOrWhiteSpace(result) ? "Unable to check for updates." : result.Trim(), Window.Title);
                }
            }
            catch (Exception ex) { if (!closed) MessageBox.Show(Window, ex.Message, Window.Title); }
            finally { Button("CheckUpdate").IsEnabled = true; }
        }
#endif

        void CancelSetup(bool close)
        {
            closePending |= close;
            if (!Button("Cancel").IsEnabled) return;
            try
            {
                File.WriteAllText(cancelFile, "");
                Button("Cancel").IsEnabled = false;
                Label("ProgressLabel").Text = "Cancelling after the current step…";
            }
            catch (Exception error)
            {
                closePending = false;
                Progress(0, "Could not request cancellation. " + error.Message, true);
            }
        }

        internal async void StartSetup(string action)
        {
            if (busy || running) return;
            var output = new StringBuilder();
            try
            {
                if (Runtime.IsRunning()) { Refresh(); return; }
                Directory.CreateDirectory(Cache);
                cancelFile = Path.Combine(Cache, Guid.NewGuid().ToString("N") + ".cancel");
                string args = action + " --cancel-file " + Quote(cancelFile);
                if (disc != null) args += " --game " + Quote(disc);
                if (update != null) args += " --update " + Quote(update);
                using (var process = Process.Start(Runtime.PythonCommand("setup_backend.py", args)))
                {
                    busy = true;
                    Button("Cancel").IsEnabled = true;
                    Status();
                    Button("Cancel").Focus();
                    Progress(0, "Checking Bodycount files…", false);
                    var errors = process.StandardError.ReadToEndAsync();
                    string line, last = null;
                    while ((line = await process.StandardOutput.ReadLineAsync()) != null)
                    {
                        output.AppendLine(line);
                        string[] parts = line.Split(new[] { ' ' }, 3);
                        int n;
                        if (parts.Length == 3 && parts[0] == "PROGRESS" && int.TryParse(parts[1], out n))
                        {
                            if (Button("Cancel").IsEnabled) Progress(n, parts[2] + "   /   " + n + "%", false);
                        }
                        else if (!String.IsNullOrWhiteSpace(line)) last = line;
                    }
                    string stderr = await errors;
                    output.Append(stderr);
                    await Task.Run(() => process.WaitForExit());
                    int code = process.ExitCode;
                    if (code == 0)
                    {
                        verificationIssue = null;
                        disc = update = null;
                        Sources();
#if LAUNCHER_PORTABLE
                        if (Runtime.NeedsPrepare) Progress(100, "Files checked. Select Prepare game to finish updating.", false);
                        else
#endif
                        Progress(100, "Verification complete. Bodycount is ready to play.", false);
                    }
                    else if (code == 2 && File.Exists(cancelFile)) Progress(0, "Cancelled. You can resume by starting the operation again.", false);
                    else
                    {
                        if (disc == null && update == null)
                            verificationIssue = "Verification failed. Check the log and verify the game again.";
                        Progress(0, last ?? "Setup failed. Open the log for details.", true);
                    }
                    if (code != 0 && code != 2)
                    {
                        string path = Path.Combine(Cache, "setup.log");
                        File.WriteAllText(path, output.ToString());
                        ShowLog(path);
                    }
                }
            }
            catch (Exception error) { Progress(0, error.GetBaseException().Message, true); }
            finally
            {
                busy = false;
                if (cancelFile != null && File.Exists(cancelFile)) Guard(() => File.Delete(cancelFile));
                cancelFile = null;
                Guard(Refresh);
                if (closePending) Window.Close();
                else Button("Back").Focus();
            }
        }
    }
}
