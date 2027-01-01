using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace MoreBodies
{
    internal static class LauncherTests
    {
        // The optional live test has an isolated desktop. Never switch the user's input desktop.
        [DllImport("user32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern IntPtr CreateDesktop(string name, IntPtr device, IntPtr mode, uint flags, uint access, IntPtr attributes);
        [DllImport("user32.dll", SetLastError=true)]
        static extern bool SetThreadDesktop(IntPtr desktop);
        [DllImport("user32.dll")]
        static extern bool CloseDesktop(IntPtr desktop);

        static void Require(bool value, string message)
        {
            if (!value) throw new Exception(message);
        }

        static void Capture(Launcher ui, string name)
        {
            var stage = ui.Find<Grid>("Stage");
            stage.Measure(new Size(1280,760));
            stage.Arrange(new Rect(0,0,1280,760));
            stage.UpdateLayout();
            var bitmap = new RenderTargetBitmap(1280,760,96,96,PixelFormats.Pbgra32);
            bitmap.Render(stage);
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(bitmap));
            Directory.CreateDirectory(Runtime.CacheDir);
            using (var file = File.Create(Path.Combine(Runtime.CacheDir, name + ".png"))) encoder.Save(file);
        }

        static void WaitUntil(Func<bool> ok, int seconds)
        {
            var timer = Stopwatch.StartNew();
            while (!ok() && timer.Elapsed.TotalSeconds < seconds)
            {
                var frame = new DispatcherFrame();
                var tick = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
                tick.Tick += delegate { tick.Stop(); frame.Continue = false; };
                tick.Start();
                Dispatcher.PushFrame(frame);
            }
            Require(ok(), "Timed out after " + seconds + " seconds");
        }

        [STAThread]
        static int Main(string[] args)
        {
            if (Array.IndexOf(args, "--live") < 0) return Run(args);
            int result = 1;
            var desktop = CreateDesktop("LauncherTest-" + Guid.NewGuid().ToString("N"),
                IntPtr.Zero, IntPtr.Zero, 0, 0x1ff, IntPtr.Zero);
            if (desktop == IntPtr.Zero) return Marshal.GetLastWin32Error();
            var test = new Thread(() => {
                if (!SetThreadDesktop(desktop)) { Console.WriteLine("No isolated desktop"); return; }
                result = Run(args);
            });
            test.SetApartmentState(ApartmentState.STA);
            test.Start();
            test.Join();
            CloseDesktop(desktop);
            return result;
        }

        static Cursor QueryCursor(Control control)
        {
            var query = new QueryCursorEventArgs(Mouse.PrimaryDevice, Environment.TickCount) {
                RoutedEvent = Mouse.QueryCursorEvent };
            control.RaiseEvent(query);
            return query.Cursor;
        }

        static void Handoff(Launcher ui)
        {
            ui.Window.Show();
            ui.Window.Activate();
            WaitUntil(() => ui.Window.IsActive, 5);
            var pad = new Controller.Navigation();
            var files = ui.Find<Button>("Files");
            var settings = ui.Find<Button>("Settings");
            ui.Find<Button>("Play").Focus();
            Require(pad.Input(0x1000, 0, 22000) == Key.None && pad.Input(0x1000, 0, 21000) == Key.None,
                "Held input leaked across controller connection");
            Require(pad.Input(0, 0, 0) == Key.None && pad.Input(0, -9000, 16000) == Key.None, "Stick drift");
            ui.Window.RaiseEvent(new KeyEventArgs(Keyboard.PrimaryDevice, PresentationSource.FromVisual(ui.Window),
                Environment.TickCount, Key.Down) { RoutedEvent = Keyboard.PreviewKeyDownEvent });
            Require(files.IsDefault && QueryCursor(files) == Cursors.Hand, "Keyboard handoff");
            ui.Gamepad(pad.Input(2, 0, 0), true);
            Require(settings.IsDefault && QueryCursor(settings) == Cursors.None, "Immediate D-pad handoff");
            files.RaiseEvent(new MouseEventArgs(Mouse.PrimaryDevice, Environment.TickCount) {
                RoutedEvent = Mouse.MouseEnterEvent });
            ui.Pointer(Mouse.GetPosition(ui.Window), false);
            Require(settings.IsDefault && ui.Window.ForceCursor, "Stationary mouse reclaimed selection");
            ui.Gamepad(pad.Input(0x1002, 0, 0), true);
            Require(ui.Find<StackPanel>("Preferences").IsVisible, "A while D-pad held");
            Require(pad.Input(0x1002, 0, 0) == Key.None, "Repeated activation");
            ui.Pointer(Mouse.GetPosition(ui.Window) + new Vector(6, 0), false);
            Require(QueryCursor(ui.Find<CheckBox>("Reduce")) == Cursors.Hand, "Mouse movement");
            ui.Gamepad(pad.Input(0, 0, -22000), true);
            Require(ui.Find<CheckBox>("Minimize").IsFocused && ui.Window.ForceCursor, "Stick handoff");
            Require(pad.Input(0, 0, -17000) == Key.None && pad.Input(0, 0, -21000) == Key.None, "Stick jitter");
            ui.Gamepad(Key.Down, true);
            ui.Gamepad(Key.Down, true);
            Require(ui.Find<Button>("Language").IsFocused, "Game language controller focus");
            ui.Gamepad(Key.Up, true);
            Require(ui.Find<CheckBox>("Skip").IsFocused, "Leave language selector");
            ui.Gamepad(pad.Input(0x2000, 0, -22000), true);
            Require(settings.IsVisible && settings.IsDefault, "B while stick held");
            ui.Window.RaiseEvent(new MouseButtonEventArgs(Mouse.PrimaryDevice, Environment.TickCount, MouseButton.Left) {
                RoutedEvent = Mouse.PreviewMouseDownEvent });
            Require(QueryCursor(files) == Cursors.Hand, "Click failed to restore cursor");
            ui.Gamepad(pad.Input(1, 0, 0), true);
            Require(ui.Window.ForceCursor, "Controller after click");
            ui.Gamepad(Key.None, false);
            Require(QueryCursor(files) == Cursors.Hand, "Cursor hidden after unplug");
            Console.WriteLine("WPF handoff passed with simulated keys, pad samples and mouse events.");
        }

        static void Live(Launcher ui, bool session)
        {
            var burst = (ScaleTransform)ui.Find<Image>("Shards").RenderTransform;
            var sweep = (TranslateTransform)ui.Find<Border>("Sweep").RenderTransform;
            ui.Window.Show();
            ui.Window.Activate();
            WaitUntil(() => ui.Window.IsActive, 5);
            Console.WriteLine("Focus OK. Windows motion: " + SystemParameters.ClientAreaAnimation);
            bool motion = SystemParameters.ClientAreaAnimation && !SystemParameters.HighContrast;
            var movie = ui.Find<Image>("TitleMovie");
            Func<bool> animated = () => movie.Source != null || (burst.ScaleX > 1 && sweep.X > 0);
            if (motion) WaitUntil(animated, 5);
            Capture(ui,"motion");
            var arrow = new Action<Key>(key =>
                ui.Window.RaiseEvent(new KeyEventArgs(Keyboard.PrimaryDevice,PresentationSource.FromVisual(ui.Window),Environment.TickCount,key)
                    { RoutedEvent = Keyboard.PreviewKeyDownEvent }));
            ui.Find<Button>("Play").Focus();
            arrow(Key.Down);
            Require(ui.Find<Button>("Files").IsDefault, "Game files selection");
            arrow(Key.Down);
            arrow(Key.Return);
            Require(ui.Find<StackPanel>("Preferences").IsVisible && !burst.HasAnimatedProperties, "Preferences");
            ui.Find<CheckBox>("Reduce").IsChecked = true;
            arrow(Key.Escape);
            Require(ui.Find<Canvas>("Home").IsVisible && !burst.HasAnimatedProperties && !sweep.HasAnimatedProperties, "Reduced motion");
            ui.ShowPage("Preferences");
            ui.Find<CheckBox>("Reduce").IsChecked = false;
            arrow(Key.Escape);
            if (motion) WaitUntil(animated, 5);
            Console.WriteLine("Keyboard and motion controls OK.");
            if (!session) return;
            Require(Runtime.Root.EndsWith(@"\out\launcher\session", StringComparison.OrdinalIgnoreCase)
                && File.Exists(Path.Combine(Runtime.Root,"hidden-test.flag")), "Expected a private hidden test host");
            ui.Find<CheckBox>("Minimize").IsChecked = true;
            ui.Find<CheckBox>("Skip").IsChecked = true;
            ui.Find<Button>("Play").Focus();
            arrow(Key.Return);
            WaitUntil(() => Runtime.IsRunning() && ui.Window.WindowState == WindowState.Minimized,5);
            Require(!ui.Find<Button>("Play").IsEnabled, "Duplicate launch state");
            WaitUntil(() => !Runtime.IsRunning() && ui.Window.WindowState == WindowState.Normal && ui.Find<Button>("Play").IsEnabled,55);
            Console.WriteLine("Play, minimize, duplicate protection and restore OK.");
        }

#if LAUNCHER_PORTABLE
        static void OfflineUpdate(Launcher ui)
        {
            // Only exercise the offline placeholder, even if a public release is configured later.
            string release = File.ReadAllText(Path.Combine(Runtime.PayloadDir, "release.json"));
            Require(System.Text.RegularExpressions.Regex.Replace(release, @"\s", "") == "{\"repo\":null,\"version\":null}",
                "Expected the unconfigured release.json placeholder.");
            Require(Runtime.Python() == Path.Combine(Runtime.Root, @"support\payload\python\python.exe"),
                "Expected the packaged Python runtime.");
            ui.ShowPage("Preferences");
            var button = ui.Find<Button>("CheckUpdate");
            var info = ui.Find<TextBlock>("ReleaseInfo");
            Require(button.Visibility == Visibility.Visible && button.IsEnabled &&
                button.Content.ToString() == "Check for updates", "Manual update check unavailable.");
            button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            WaitUntil(() => button.IsEnabled, 15);
            Require(info.Text == "Update checks will be available after the first GitLab release.", info.Text);
            Require(button.Content.ToString() == "Check for updates", "Offline check offered an install.");
            Capture(ui, "settings-offline-update");
            Console.WriteLine("Portable offline update check OK. " + info.Text);
        }
#endif

        static int Run(string[] args)
        {
            try
            {
                var app = new Application();
                System.Threading.SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
                if (Array.IndexOf(args, "--handoff") >= 0)
                {
                    Require(Array.IndexOf(args, "--live") >= 0, "Use --live --handoff on a private desktop.");
                    var handoff = new Launcher();
                    Handoff(handoff);
                    handoff.Window.Close();
                    app.Shutdown();
                    return 0;
                }
#if LAUNCHER_PORTABLE
                Require(Runtime.AssetsDir == Path.Combine(Runtime.Root, "assets") &&
                    Runtime.ContentDir == Path.Combine(Runtime.Root, @"assets\installed"),
                    "Portable source and installed directories must stay separate.");
                if (Array.IndexOf(args, "--prepare-check") >= 0)
                {
                    bool legacy = File.Exists(Path.Combine(Runtime.AssetsDir, @"disc\default.xex")) ||
                        File.Exists(Path.Combine(Runtime.AssetsDir, @"update\default.xexp"));
                    Require(Runtime.HasMedia, "Expected extracted disc and TU1.");
                    var existing = new Launcher();
                    var home = existing.Find<Button>("Play");
                    Require(home.IsEnabled && home.Content.ToString() == "PREPARE", "Expected Prepare.");
                    home.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    var prepare = existing.Find<Button>("Prepare");
                    Require(prepare.Visibility == Visibility.Visible && prepare.IsEnabled &&
                        prepare.Content.ToString() == "Prepare game" &&
                        existing.Find<Button>("Verify").Content.ToString() == "Verify files",
                        "Setup requested source media for an existing installation.");
                    Require(!legacy || (Runtime.NeedsMigration && !existing.Find<Button>("Verify").IsEnabled),
                        "Legacy files moved or offered Verify before Prepare.");
                    Capture(existing, "prepare-existing");
                    existing.Window.Close();
                    app.Shutdown();
                    Console.WriteLine("Existing disc and TU1 offered Prepare without source media or migration.");
                    return 0;
                }
                if (Array.IndexOf(args, "--install-check") >= 0)
                {
                    var fresh = new Launcher();
                    fresh.Window.Show();
                    var home = fresh.Find<Button>("Play");
                    var install = fresh.Find<Button>("Prepare");
                    var status = fresh.Find<TextBlock>("InstallStatus");
                    Require(home.IsEnabled && home.Content.ToString() == "INSTALL", "Expected a clean package.");
                    home.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    Require(!install.IsVisible && status.Text.Contains("Verifying"), status.Text);
                    Capture(fresh, "verifying");
                    WaitUntil(() => install.IsVisible, 120);
                    Require(install.Content.ToString() == "Install" && install.IsEnabled &&
                        status.Text == "Ready to install", status.Text);
                    Require(!File.Exists(Path.Combine(Runtime.GameDir, "Bodycount.dll")) &&
                        !Directory.Exists(Path.Combine(Runtime.AssetsDir, "disc")) &&
                        !File.Exists(Path.Combine(Runtime.AssetsDir, ".bodycount-ready-v1.json")) &&
                        !Directory.Exists(Path.Combine(Runtime.ContentDir, "disc")) &&
                        !File.Exists(Path.Combine(Runtime.ContentDir, ".bodycount-ready-v1.json")),
                        "Setup wrote game files before confirmation.");
                    Capture(fresh, "ready-to-install");
                    fresh.Window.Close();
                    app.Shutdown();
                    Console.WriteLine("Verified both sources and waited for installation confirmation.");
                    return 0;
                }
                if (Array.IndexOf(args, "--title") >= 0)
                {
                    var testWindow = new Launcher();
                    testWindow.Window.Show();
                    testWindow.Window.Activate();
                    var image = testWindow.Find<Image>("TitleMovie");
                    WaitUntil(() => testWindow.Window.IsActive && image.Source != null, 15);
                    Require(!testWindow.Find<Canvas>("FallbackLogo").IsVisible, "Duplicate title");
                    var frame = (WriteableBitmap)image.Source;
                    Require(frame.PixelWidth == 1280 && frame.PixelHeight == 720, "Unexpected title size");
                    Capture(testWindow, "disc-title");
                    int changes = 0;
                    frame.Changed += delegate { ++changes; };
                    if (SystemParameters.ClientAreaAnimation && !SystemParameters.HighContrast)
                        WaitUntil(() => changes >= 8, 5);
                    testWindow.ShowPage("Preferences");
                    testWindow.Find<CheckBox>("Reduce").IsChecked = true;
                    testWindow.ShowPage("Home");
                    var timer = Stopwatch.StartNew();
                    WaitUntil(() => timer.ElapsedMilliseconds > 250, 2);
                    int still = changes;
                    WaitUntil(() => timer.ElapsedMilliseconds > 750, 2);
                    Require(still == changes, "Title kept moving in reduced motion");
                    testWindow.Window.Close();
                    app.Shutdown();
                    Console.WriteLine("Disc title loaded, " + changes + " updates, reduced motion stopped playback.");
                    return 0;
                }
                if (Array.IndexOf(args, "--offline-update") >= 0)
                {
                    // A clean portable package has no generated game DLL yet.
                    var fresh = new Launcher();
                    OfflineUpdate(fresh);
                    fresh.Window.Close();
                    app.Shutdown();
                    return 0;
                }
#endif
                RuntimeTests.Run();
                var ui = new Launcher();
                Require(ui.Window.Icon != null && ui.Find<Image>("Shards").Source != null &&
                    ui.Window.FindName("Diagnostics") == null && ui.Window.FindName("Logs") == null, "Launcher resources");
                Capture(ui,"home");
                bool running = Runtime.IsRunning();
                Require(ui.Find<Button>("Play").Content.ToString() == (running ? "PLAYING" : "PLAY") &&
                    ui.Find<Button>("Play").IsEnabled == !running, "Unexpected Play state");
                if (running) Require(Array.IndexOf(args, "--live") < 0 && Array.IndexOf(args, "--verify") < 0,
                    "Live and verification tests require an idle game.");
                ui.ShowPage("Preferences");
                Capture(ui,"settings");
                Require(ui.Window.FindName("Controls") == null && ui.Window.FindName("Keys") == null,
                    "Gameplay controls belong in the game");
                ui.ShowPage("GameFiles");
                Capture(ui,"files");
                if (Array.IndexOf(args, "--verify") >= 0)
                {
                    ui.StartSetup("verify");
                    WaitUntil(() => ui.Find<Button>("Cancel").Visibility != Visibility.Visible, 120);
                    var result = ui.Find<TextBlock>("ProgressLabel").Text;
                    Require(result.StartsWith("Verification complete."), result);
                    Console.WriteLine(result);
                    ui.StartSetup("verify");
                    ui.Find<Button>("Cancel").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    WaitUntil(() => ui.Find<Button>("Cancel").Visibility != Visibility.Visible, 20);
                    Require(ui.Find<TextBlock>("ProgressLabel").Text.StartsWith("Cancelled."), "Cancel failed");
                    Console.WriteLine("Verification cancelled cleanly.");
                }
                ui.ShowPage("Home");
                if (Array.IndexOf(args,"--live") >= 0) Live(ui, Array.IndexOf(args,"--session") >= 0);
                ui.Window.Close();
                app.Shutdown();
                Console.WriteLine("Launcher runtime and three WPF pages OK.");
                return 0;
            }
            catch (Exception error)
            {
                Console.Error.WriteLine(error);
                return 1;
            }
        }
    }
}

