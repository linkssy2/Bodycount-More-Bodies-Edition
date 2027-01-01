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
        const string Help = "Place the ISO and Title Update 1 in assets for automatic verification, or choose them here.";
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
            Click("Reset", () => {
                disc = update = null;
                Sources();
                Refresh();
            });
            Click("Prepare", () => StartSetup("prepare"));
            Click("Verify", () => {
#if LAUNCHER_PORTABLE
                if (FreshInstall) { RecheckSources(); return; }
#endif
                StartSetup("verify");
            });
            Click("Cancel", () => CancelSetup(false));
            Sources();
#if LAUNCHER_PORTABLE
            bool managed = Environment.GetEnvironmentVariable("RECOMPLAUNCHER") == "1";
            Button("CheckUpdate").Visibility = Visibility.Visible;
            Button("CheckUpdate").IsEnabled = !managed;
            Label("ReleaseInfo").Text = managed ? "RecompLauncher manages updates." : "Portable edition  /  Title Update 1";
            if (!managed) Click("CheckUpdate", CheckUpdates);
#else
            if (Environment.GetEnvironmentVariable("RECOMPLAUNCHER") != "1" &&
                File.Exists(Path.Combine(Runtime.PayloadDir, "release.json")))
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
            Label("Disc").ClearValue(TextBlock.ForegroundProperty);
            Label("Package").ClearValue(TextBlock.ForegroundProperty);
            Label("Disc").Text = disc ?? "Auto  /  Installed disc or local ISO";
            Label("Package").Text = update ?? "Auto  /  Installed update or local ZIP";
            Label("Disc").ToolTip = disc;
            Label("Package").ToolTip = update;
#if LAUNCHER_PORTABLE
            bool reuse = disc == null && update == null && Runtime.HasMedia;
            Progress(0, reuse ? "Setup will reuse your installed disc and Title Update 1." : Help, false);
            if (page == "GameFiles" && !busy) RecheckSources();
#else
            Progress(0, Help, false);
#endif
        }

        void FileStatus()
        {
            Label("InstallStatus").Text = running ? "Close Bodycount before checking or preparing files." :
                issue ?? "Bodycount and Title Update 1 installed";
#if LAUNCHER_PORTABLE
            if (busy && FreshInstall) Label("InstallStatus").Text = "Installing Bodycount…";
            Label("ShaderStatus").Text = "Setup builds shaders and Direct3D 12 pipelines on this PC.";
            Button("Prepare").Content = FreshInstall ? "Install" : "Prepare game";
            Button("Verify").Content = FreshInstall ? "Refresh files" : "Verify files";
#else
            string cache = Path.Combine(Runtime.ContentDir, @"pc\d3d12");
            bool seeded = File.Exists(Path.Combine(cache, "shaders.bin")) && File.Exists(Path.Combine(cache, "pipelines.bin"));
            Label("ShaderStatus").Text = seeded ? "Direct3D 12   /   Shader and pipeline starter caches found" :
                "Direct3D 12   /   The game will compile missing shaders locally.";
#endif
            foreach (string id in new[] { "Iso", "Update", "Folder", "Verify", "Prepare", "Reset" })
                Button(id).IsEnabled = !busy && !running;
            Button("Back").IsEnabled = !busy;
            Button("Cancel").Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            Button("Verify").Visibility = Button("Prepare").Visibility = busy ? Visibility.Collapsed : Visibility.Visible;
#if LAUNCHER_PORTABLE
            if (Runtime.NeedsMigration) Button("Verify").IsEnabled = false;
#endif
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
        string sourceStamp, assetDisc, assetUpdate, discStatus, updateStatus;
        bool checkingSources;

        bool FreshInstall {
            get { return issue != null && Runtime.NeedsSources; }
        }

        bool VerifiedPair {
            get { return !checkingSources && sourceStamp != null && assetDisc != null && assetUpdate != null; }
        }

        void RecheckSources()
        {
            sourceStamp = null;
            CheckSources();
        }

        string AssetStamp()
        {
            var root = new DirectoryInfo(Runtime.AssetsDir);
            var stamp = new StringBuilder();
            if (root.Exists)
                foreach (var item in root.EnumerateFileSystemInfos())
                    AppendStamp(stamp, item);
            foreach (var path in new[] { disc, update })
            {
                if (path == null) continue;
                if (Directory.Exists(path)) AppendStamp(stamp, new DirectoryInfo(path));
                else AppendStamp(stamp, new FileInfo(path));
            }
            return stamp.ToString();
        }

        static void AppendStamp(StringBuilder stamp, FileSystemInfo item)
        {
            stamp.Append('|').Append(item.FullName).Append('|').Append(item.LastWriteTimeUtc.Ticks);
            var file = item as FileInfo;
            if (file != null && file.Exists) stamp.Append('|').Append(file.Length);
        }

        async void CheckSources()
        {
            if (closed || page != "GameFiles" || checkingSources || busy || running || !FreshInstall) return;
            try
            {
                string stamp = AssetStamp();
                if (stamp == sourceStamp) return;
                sourceStamp = stamp;
                checkingSources = true;
                assetDisc = assetUpdate = null;
                discStatus = updateStatus = "Checking…";
                Progress(0, "Checking the game disc and Title Update 1…", false);
                Status();
                string args = "detect";
                if (disc != null) args += " --game " + Quote(disc);
                if (update != null) args += " --update " + Quote(update);
                string result = await RunHelper("setup_backend.py", args);
                if (closed || busy || !FreshInstall) return;
                if (stamp != AssetStamp() || stamp != sourceStamp) { sourceStamp = null; return; }
                string[] rows = result.Split('\n');
                if (rows.Length != 2) throw new InvalidDataException();
                string[] game = rows[0].Split('\t'), patch = rows[1].Split('\t');
                if (game.Length != 3 || patch.Length != 3 || game[0] != "game" || patch[0] != "update")
                    throw new InvalidDataException();
                assetDisc = game[1].Length == 0 ? null : game[1];
                assetUpdate = patch[1].Length == 0 ? null : patch[1];
                discStatus = game[2];
                updateStatus = patch[2];
            }
            catch (Exception)
            {
                assetDisc = assetUpdate = null;
                discStatus = updateStatus = "Cannot read files. Check the paths and try again.";
            }
            finally
            {
                bool refresh = checkingSources || sourceStamp == null;
                checkingSources = false;
                if (refresh && !closed && !busy && page == "GameFiles" && FreshInstall) {
                    Status();
                    if (sourceStamp != null)
                    {
                        Progress(VerifiedPair ? 100 : 0, VerifiedPair ? "Files verified. Choose Install to begin setup." :
                            (assetDisc == null ? discStatus : updateStatus), !VerifiedPair);
                        if (VerifiedPair && Window.IsActive && (Button("Back").IsFocused || !Window.IsKeyboardFocusWithin))
                            Button("Prepare").Focus();
                    }
                }
            }
        }

        void DetectionStatus()
        {
            if (busy || running || page != "GameFiles" || !FreshInstall) return;
            Button("Prepare").Visibility = VerifiedPair ? Visibility.Visible : Visibility.Collapsed;
            Button("Prepare").IsEnabled = VerifiedPair;
            Button("Verify").IsEnabled = !checkingSources;
            if (discStatus == null) return;
            ShowSource("Disc", assetDisc, discStatus);
            ShowSource("Package", assetUpdate, updateStatus);
            if (checkingSources)
            {
                Label("State").Text = "Checking files";
                Label("StateInfo").Text = "Verifying disc and TU1…";
                Label("InstallStatus").Text = "Verifying the game disc and Title Update 1…";
            }
            else if (VerifiedPair)
            {
                Label("State").Text = "Ready to install";
                Label("StateInfo").Text = "Disc and TU1 verified";
                Label("InstallStatus").Text = "Ready to install";
                Find<System.Windows.Shapes.Ellipse>("Light").Fill = Brushes.Turquoise;
            }
            else
            {
                Label("InstallStatus").Text = "Check the game disc and Title Update 1";
                Label("StateInfo").Text = assetDisc == null ? discStatus : updateStatus;
            }
        }

        void ShowSource(string id, string path, string message)
        {
            Label(id).Text = path == null ? message : "Verified  /  " + Path.GetFileName(path);
            Label(id).ToolTip = path ?? message;
            Label(id).Foreground = path != null ? Brushes.Turquoise : checkingSources ? (Brush)Window.Resources["Soft"] : Brushes.Orange;
        }

        async Task<string> RunHelper(string script, string arguments)
        {
            using (var process = Process.Start(Runtime.PythonCommand(script, arguments)))
            {
                var errors = process.StandardError.ReadToEndAsync();
                string result = null, line;
                while ((line = await process.StandardOutput.ReadLineAsync()) != null)
                {
                    var parts = line.Split(new[] { ' ' }, 3);
                    int percent;
                    if (parts.Length == 3 && parts[0] == "PROGRESS" &&
                        Int32.TryParse(parts[1], out percent) && percent >= 0 && percent <= 100)
                    {
                        if (installing) Label("ReleaseInfo").Text = percent + "%   /   " + parts[2];
                        else if (page == "GameFiles" && checkingSources)
                            Progress(percent, parts[2] + "   /   " + percent + "%", false);
                    }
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
                    string result = await RunHelper("check_updates.py", "");
                    if (closed) return;
                    if (!result.StartsWith("update|", StringComparison.Ordinal))
                    {
                        info.Text = result.Length > 0 ? result : "Unable to check for updates.";
                        return;
                    }
                    string[] fields = result.Substring(7).Split('|');
                    string tag = fields[0];
                    if (!System.Text.RegularExpressions.Regex.IsMatch(tag,
                        @"\Av?(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){1,2}\z"))
                        throw new InvalidDataException("Invalid update version. Check again.");
                    updateTag = tag;
                    info.Text = (fields.Length > 1 ? fields[1] + " " : "") + "An update is available. Installing it will restart the launcher.";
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
                    reply = await RunHelper("install_update.py", "--install " + version + " --wait-pid " + current.Id);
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
            bool installed = false;
            try
            {
                if (Runtime.IsRunning()) { Refresh(); return; }
#if LAUNCHER_PORTABLE
                if (FreshInstall && action == "prepare" && (!VerifiedPair || AssetStamp() != sourceStamp))
                {
                    RecheckSources();
                    return;
                }
#endif
                Directory.CreateDirectory(Cache);
                cancelFile = Path.Combine(Cache, Guid.NewGuid().ToString("N") + ".cancel");
                string args = action + " --cancel-file " + Quote(cancelFile);
                string gamePath = disc, updatePath = update;
#if LAUNCHER_PORTABLE
                if (action == "prepare" && FreshInstall) {
                    gamePath = gamePath ?? assetDisc;
                    updatePath = updatePath ?? assetUpdate;
                }
                if (action == "prepare" && Runtime.NeedsMigration)
                    ReleaseLegacyTitle();
#endif
                if (gamePath != null) args += " --game " + Quote(gamePath);
                if (updatePath != null) args += " --update " + Quote(updatePath);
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
                        installed = action == "prepare";
                        verificationIssue = null;
                        disc = update = null;
                        Sources();
#if LAUNCHER_PORTABLE
                        if (Runtime.NeedsPrepare || Runtime.Readiness() != null)
                            Progress(100, "Files checked. Select Prepare game to finish installation.", false);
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
                else if (installed && issue == null) { returnTo = "Play"; ShowPage("Home"); }
                else Button("Back").Focus();
            }
        }
    }
}
