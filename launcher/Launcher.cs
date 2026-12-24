using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

[assembly: AssemblyTitle("Bodycount: More Bodies Edition")]
[assembly: AssemblyProduct("Bodycount: More Bodies Edition")]

namespace MoreBodies
{
    internal sealed partial class Launcher
    {
        internal readonly Window Window;
        internal T Find<T>(string id) where T : class { return (T)Window.FindName(id); }
        Button Button(string id) { return Find<Button>(id); }
        CheckBox Toggle(string id) { return Find<CheckBox>(id); }
        TextBlock Label(string id) { return Find<TextBlock>(id); }
        static readonly string Cache = Runtime.CacheDir;
        static readonly string Prefs = Path.Combine(Cache, "preferences.ini");
        readonly DispatcherTimer watch = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(950) };
        readonly DispatcherTimer input = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(16) };
        readonly ScaleTransform burst;
        readonly TranslateTransform sweep;
        readonly Button[] choices;
        readonly RotateTransform rotor;
        Button selected;
        Process child;
        bool running, restore, moving, busy, closed;
        string issue, verificationIssue, page = "Home", log;
        string returnTo = "Play";
        Point lastPointer;
        bool keyboard;
        static readonly string[] shortcuts = { "ViewLog", "Saves", "Open" };

        [STAThread]
        static int Main()
        {
            bool first;
            string instance = @"Local\XEXRecomp.Bodycount.";
#if LAUNCHER_PORTABLE
            // A portable copy must not activate the developer launcher or a different installation.
            using (var hash = System.Security.Cryptography.SHA256.Create())
                instance += BitConverter.ToString(hash.ComputeHash(System.Text.Encoding.UTF8.GetBytes(Runtime.Root.ToUpperInvariant()))) + ".";
#endif
            using (var gate = new Mutex(true, instance + "Launcher", out first))
            using (var activate = new EventWaitHandle(false, EventResetMode.AutoReset, instance + "Raise"))
            {
                if (!first) { activate.Set(); return 0; }
                try
                {
                    var app = new Application();
                    var ui = new Launcher();
                    ui.watch.Tick += delegate {
                        if (!activate.WaitOne(0)) return;
                        ui.Window.WindowState = WindowState.Normal;
                        ui.Window.Activate();
                    };
                    return app.Run(ui.Window);
                }
                catch (Exception error)
                {
                    MessageBox.Show(error.GetBaseException().Message, "Bodycount: More Bodies Edition", MessageBoxButton.OK, MessageBoxImage.Error);
                    return 1;
                }
            }
        }

        internal Launcher()
        {
            var assembly = Assembly.GetExecutingAssembly();
            using (var stream = assembly.GetManifestResourceStream("MoreBodies.MainWindow"))
                Window = (Window)XamlReader.Load(stream);
            using (var stream = assembly.GetManifestResourceStream("MoreBodies.Icon"))
                Window.Icon = BitmapFrame.Create(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            var shards = Find<Image>("Shards");
            shards.Source = DrawShards();
            burst = (ScaleTransform)shards.RenderTransform;
            sweep = (TranslateTransform)Find<Border>("Sweep").RenderTransform;
            var area = SystemParameters.WorkArea;
            double scale = Math.Min(1, Math.Min(area.Width / Window.Width, area.Height / Window.Height));
            Window.Width *= scale;
            Window.Height *= scale;
            rotor = (RotateTransform)Find<Canvas>("Rotor").RenderTransform;

            choices = new[] { Button("Play"), Button("Files"), Button("Settings") };
            foreach (var button in choices)
            {
                var target = button;
                button.GotKeyboardFocus += delegate { Select(target); };
            }
            Click("Min", () => Window.WindowState = WindowState.Minimized);
            Click("Quit", Window.Close);
            Find<Grid>("DragArea").MouseLeftButtonDown += delegate {
                if (Mouse.LeftButton == MouseButtonState.Pressed) Window.DragMove();
            };
            Click("Play", Play);
            Click("Files", () => ShowPage("GameFiles"));
            Click("Settings", () => ShowPage("Preferences"));
            Click("PreviousLanguage", () => ChangeLanguage(-1));
            Click("NextLanguage", () => ChangeLanguage(1));
            Click("Language", () => ChangeLanguage(1));
            Click("Back", () => ShowPage("Home"));
            Click("Open", () => Runtime.OpenFolder(Runtime.Root));
            Click("Saves", () => Runtime.OpenFolder(Runtime.SavesDir));
            Click("ViewLog", () => {
                if (!File.Exists(log)) throw new FileNotFoundException("No log was written for this session.");
                using (Process.Start(new ProcessStartInfo("notepad.exe", "\"" + log + "\"") { UseShellExecute = false })) { }
            });
            BindSetup();
            LoadPreferences();
            foreach (string name in new[] { "Minimize", "Reduce", "Skip" })
                Toggle(name).Click += delegate { Motion(); Guard(SavePreferences); };
            Window.PreviewKeyDown += delegate(object sender, KeyEventArgs e) {
                if (Keyboard.Modifiers != ModifierKeys.None) return;
                if (e.IsRepeat && (!keyboard || e.Key == Key.Return)) { e.Handled = true; return; }
                keyboard = true;
                lastPointer = Mouse.GetPosition(Window);
                PadCursor(false);
                e.Handled = Navigate(e.Key);
            };
            Window.PreviewMouseMove += delegate(object sender, MouseEventArgs e) {
                Pointer(e.GetPosition(Window), false);
            };
            Window.PreviewMouseDown += delegate { Pointer(Mouse.GetPosition(Window), true); };
            Window.PreviewMouseWheel += delegate { Pointer(Mouse.GetPosition(Window), true); };
            Window.MouseRightButtonUp += delegate { if (!Window.ForceCursor) Navigate(Key.Escape); };
            input.Tick += delegate {
                Key key = Controller.Poll(Window.IsActive && Window.IsEnabled && Window.WindowState != WindowState.Minimized);
                Gamepad(key, Controller.Connected);
            };
            watch.Tick += delegate {
                Guard(CheckGame);
#if LAUNCHER_PORTABLE
                CheckSources();
#endif
                LoadTitle();
            };
            Window.Activated += delegate { lastPointer = Mouse.GetPosition(Window); Guard(Refresh); Motion(); };
            Window.Deactivated += delegate { Controller.Poll(false); PadCursor(false); keyboard = false; Motion(); };
            Window.StateChanged += delegate { Motion(); };
            Window.ContentRendered += delegate { if (page == "Home") selected.Focus(); };
            Window.Loaded += delegate {
                SystemParameters.StaticPropertyChanged += SystemChanged;
                watch.Start(); input.Start(); Motion(); LoadTitle();
            };
            Window.Closing += delegate(object sender, System.ComponentModel.CancelEventArgs e) {
#if LAUNCHER_PORTABLE
                if (installing) { e.Cancel = true; return; }
#endif
                if (busy) { e.Cancel = true; CancelSetup(true); }
            };
            Window.Closed += delegate {
                closed = true;
                StopTitle();
                watch.Stop(); input.Stop();
                SystemParameters.StaticPropertyChanged -= SystemChanged;
                if (child != null) child.Dispose();
            };
            Refresh();
            Select(running ? Button("Files") : Button("Play"));
        }

        void PadCursor(bool hide)
        {
            if (Window.ForceCursor == hide) return;
            // Scope cursor suppression to this window, including controls with hand cursors.
            Window.Cursor = hide ? Cursors.None : null;
            Window.ForceCursor = hide;
            Mouse.UpdateCursor();
        }

        internal void Pointer(Point position, bool pressed)
        {
            // Layout and page switches can put a button under a stationary mouse.
            if (!Window.IsActive || (!pressed && position == lastPointer)) return;
            lastPointer = position;
            keyboard = false;
            PadCursor(false);
            if (page != "Home" || Window.IsMouseCaptureWithin) return;
            foreach (var target in choices)
                if (target.IsEnabled && target.IsMouseOver && !target.IsFocused) target.Focus();
        }

        internal void Gamepad(Key key, bool connected)
        {
            if (!connected) { PadCursor(false); return; }
            if (key == Key.None) return;
            keyboard = false;
            lastPointer = Mouse.GetPosition(Window);
            if (Window.IsMouseCaptureWithin) Mouse.Capture(null);
            PadCursor(true);
            Navigate(key);
        }

        void SystemChanged(object sender, System.ComponentModel.PropertyChangedEventArgs e)
        {
            if (e.PropertyName == "HighContrast" || e.PropertyName == "ClientAreaAnimation") Motion();
        }

        void Click(string name, Action action) { Button(name).Click += delegate { Guard(action); }; }

        void Guard(Action action)
        {
            try { action(); }
            catch (Exception error)
            {
                MessageBox.Show(Window, error.GetBaseException().Message, Window.Title, MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }

        // Use the game's boot setting for launcher, direct and managed play alike.
        static readonly string SettingsPath = Path.Combine(Runtime.GameDir, "settings.toml");
        static readonly int[] LanguageIds = { 0, 1, 4, 3, 5, 6 };
        static readonly string[] Languages = { "Auto", "English", "Français", "Deutsch", "Español", "Italiano" };

        internal static string GameLanguage(string path, int step)
        {
            bool exists = File.Exists(path);
            var utf8 = new UTF8Encoding(false, true);
            if (exists && (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Game settings must be a regular file.");
            string text = exists ? utf8.GetString(File.ReadAllBytes(path)) : "";
            string bom = text.StartsWith("\uFEFF", StringComparison.Ordinal) ? "\uFEFF" : "";
            text = text.Substring(bom.Length);
            // The runtime writes a flat TOML file. Leave comments and any tables alone.
            var table = Regex.Match(text, @"(?m)^[ \t]*\[");
            var entries = Regex.Matches(table.Success ? text.Substring(0, table.Index) : text,
                @"(?m)^[ \t]*(?:language|'language'|""language"")[ \t]*=[ \t]*([^#\r\n]*)");
            int id = 0;
            if (entries.Count > 1 || (entries.Count == 1 && !Int32.TryParse(entries[0].Groups[1].Value, out id)))
                throw new InvalidDataException("Check the language setting in " + path);
            int index = Array.IndexOf(LanguageIds, id);
            if (index < 0) index = 1; // The game falls back to English for unsupported language IDs.
            if (step == 0) return Languages[index];
            index = (index + step + Languages.Length) % Languages.Length;
            string value = LanguageIds[index].ToString();
            if (entries.Count == 0) text = "language = " + value + (text.Contains("\r\n") ? "\r\n" : "\n") + text;
            else
            {
                var field = entries[0].Groups[1];
                text = text.Remove(field.Index, field.Value.TrimEnd().Length).Insert(field.Index, value);
            }
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllText(temp, bom + text, utf8);
                if (exists) File.Replace(temp, path, null);
                else File.Move(temp, path);
            }
            finally { File.Delete(temp); }
            return Languages[index];
        }

        void ChangeLanguage(int step)
        {
            var button = Button("Language");
            button.Focus();
            button.Content = Runtime.WhileGameIdle(() => GameLanguage(SettingsPath, step));
        }

        void LoadPreferences()
        {
            Toggle("Minimize").IsChecked = true;
            if (!File.Exists(Prefs)) return;
            try
            {
                string[] rows = File.ReadAllLines(Prefs);
                Toggle("Minimize").IsChecked = !rows.Contains("minimize_on_play=0");
                Toggle("Reduce").IsChecked = rows.Contains("reduce_motion=1");
                Toggle("Skip").IsChecked = rows.Contains("skip_intro=1");
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        void SavePreferences()
        {
            Directory.CreateDirectory(Cache);
            File.WriteAllLines(Prefs, new[] {
                "minimize_on_play=" + (Toggle("Minimize").IsChecked == true ? "1" : "0"),
                "reduce_motion=" + (Toggle("Reduce").IsChecked == true ? "1" : "0"),
                "skip_intro=" + (Toggle("Skip").IsChecked == true ? "1" : "0")
            });
        }

        // One frozen layer of faceted fragments and tracers. Animate only the
        // transform so the scene costs no layout or random work per frame.
        static DrawingImage DrawShards()
        {
            var art = new DrawingGroup();
            var random = new Random(371);
            var rim = new Pen(new SolidColorBrush(Color.FromArgb(136, 112, 235, 255)), 1);
            var glow = new Pen(new SolidColorBrush(Color.FromArgb(91, 255, 107, 13)), 6);
            var spark = new Pen(Brushes.LightGoldenrodYellow, 1.5);
            var faces = new[] { "#020D19", "#051D31", "#0D4055", "#153346", "#112B3C", "#36768A" }
                .Select(c => new SolidColorBrush((Color)ColorConverter.ConvertFromString(c))).ToArray();
            using (var dc = art.Open())
            {
                dc.DrawRectangle(Brushes.Transparent, null, new Rect(0, 0, 1280, 650));
                dc.PushClip(new RectangleGeometry(new Rect(0, 0, 1280, 650)));
                for (int i = 0; i < 570; i++)
                {
                    double angle = random.NextDouble() * Math.PI * 2;
                    double radius = .90 + random.NextDouble() * 1.3;
                    double x = Math.Cos(angle), y = Math.Sin(angle);
                    var ray = new Vector(582 * x, 111 * y);
                    var point = new Point(640, 198) + ray * radius;
                    var tip = point + ray * (.03 + random.NextDouble() * .69);
                    if (i >= 500)
                    {
                        var tail = point + (tip - point) * .23;
                        dc.DrawLine(glow, point, tail);
                        dc.DrawLine(spark, point, tail);
                        continue;
                    }
                    double width = (4 + random.NextDouble() * 34) * (radius - .68);
                    if (i % 3 == 0) tip = point + new Vector(x * width * 1.6, y * width * .85);
                    var lip = point + new Vector(-y, x) * width;
                    var edge = tip + new Vector(-y, x) * (width * (i % 2 == 0 ? 0 : .46));
                    var fragment = new StreamGeometry();
                    using (var path = fragment.Open())
                    {
                        path.BeginFigure(point, true, true);
                        path.LineTo(lip, true, false);
                        path.LineTo(edge, true, false);
                        path.LineTo(tip, true, false);
                    }
                    dc.DrawGeometry(faces[random.Next(faces.Length)], null, fragment);
                    if (i % 4 == 0) dc.DrawLine(rim, point, tip);
                }
                dc.Pop();
            }
            var image = new DrawingImage(art);
            image.Freeze();
            return image;
        }

        void Motion()
        {
            bool reduce = Toggle("Reduce").IsChecked == true || !SystemParameters.ClientAreaAnimation || SystemParameters.HighContrast;
            bool active = !closed && !running && Window.IsActive && Window.WindowState != WindowState.Minimized && page == "Home" && !reduce;
            bool fallback = title == null;
            if (moving == active && burst.HasAnimatedProperties == (active && fallback)) return;
            moving = active;
            if (active && resumeTitle != null) resumeTitle.TrySetResult(true);
            var zoom = active && fallback ? new DoubleAnimation(1, 1.19, TimeSpan.FromSeconds(8)) {
                AutoReverse = true, RepeatBehavior = RepeatBehavior.Forever,
                EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut }
            } : null;
            burst.BeginAnimation(ScaleTransform.ScaleXProperty, zoom);
            burst.BeginAnimation(ScaleTransform.ScaleYProperty, zoom);
            sweep.BeginAnimation(TranslateTransform.XProperty, active && fallback ?
                new DoubleAnimation(-650, 1700, TimeSpan.FromSeconds(6)) { RepeatBehavior = RepeatBehavior.Forever } : null);
            rotor.BeginAnimation(RotateTransform.AngleProperty, active ?
                new DoubleAnimation(0, 360, TimeSpan.FromSeconds(14)) { RepeatBehavior = RepeatBehavior.Forever } : null);
        }

        void Select(Button button)
        {
            if (selected == button) return;
            selected = button;
            foreach (var item in choices)
            {
                item.IsDefault = item == button;
                item.ApplyTemplate();
                var face = item.Template.FindName("Face", item) as Border;
                if (face == null) continue;
                face.BeginAnimation(FrameworkElement.MarginProperty, null);
                if (!moving || item != button) continue;
                face.BeginAnimation(FrameworkElement.MarginProperty,
                    new ThicknessAnimation(new Thickness(0,0,38,0), new Thickness(0), TimeSpan.FromMilliseconds(145)) {
                        EasingFunction = new QuadraticEase { EasingMode = EasingMode.EaseOut },
                        FillBehavior = FillBehavior.Stop
                    });
            }
        }

        internal void ShowPage(string next)
        {
            if (busy) return;
            if (page == "Home" && next != "Home") returnTo = selected.Name;
            page = next;
            bool home = page == "Home";
            if (home) LoadTitle();
            Find<Canvas>("Home").Visibility = home ? Visibility.Visible : Visibility.Collapsed;
            Find<Grid>("Detail").Visibility = home ? Visibility.Collapsed : Visibility.Visible;
            foreach (var id in new[] { "GameFiles", "Preferences" })
                Find<FrameworkElement>(id).Visibility = id == page ? Visibility.Visible : Visibility.Collapsed;
            Label("Heading").Text = page == "GameFiles" ? "GAME FILES" : "LAUNCHER SETTINGS";
            if (page == "Preferences") RefreshLanguage();
            if (page == "GameFiles")
            {
                Refresh();
#if LAUNCHER_PORTABLE
                if (FreshInstall)
                {
                    Label("Heading").Text = "INSTALL GAME";
                    RecheckSources();
                }
#endif
            }
            Motion();
            var target = Find<Control>(home ? returnTo : page == "GameFiles" ? "Verify" : "Reduce");
            if (home && !target.IsEnabled) target = Button("Files");
            if (page == "GameFiles" && !target.IsEnabled && Button("Prepare").IsEnabled) target = Button("Prepare");
            if (!target.IsEnabled || !target.IsVisible) target = Button("Back");
            target.Focus();
        }

        bool Navigate(Key key)
        {
#if LAUNCHER_PORTABLE
            if (installing) return true;
#endif
            if (key == Key.Escape || key == Key.Back)
            {
                if (!busy && page != "Home") ShowPage("Home");
                return true;
            }
            Control current = Keyboard.FocusedElement as Control;
            if (current == Button("Language") && (key == Key.Left || key == Key.Right))
            {
                Guard(() => ChangeLanguage(key == Key.Left ? -1 : 1));
                return true;
            }
            if (key == Key.Return)
            {
                var toggle = current as CheckBox;
                if (toggle != null && toggle.IsEnabled && toggle.IsVisible)
                {
                    toggle.IsChecked = toggle.IsChecked != true;
                    toggle.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
                    return true;
                }
                var button = current as Button;
                if (button != null && button.IsEnabled && button.IsVisible)
                    button.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
                return true;
            }
            if (key != Key.Up && key != Key.Left && key != Key.Down && key != Key.Right) return false;
            string[] items = page == "Home" ? new[] { "Play", "Files", "Settings" } :
                page == "GameFiles" ? new[] { "Iso", "Folder", "Update", "Reset", "Verify", "Prepare", "Cancel", "Back" } :
                new[] { "Reduce", "Minimize", "Skip", "Language", "CheckUpdate", "Back" };
            var targets = items.Concat(shortcuts).Select(id => Find<Control>(id)).Where(b => b.IsEnabled && b.IsVisible).ToList();
            if (targets.Count == 0) return true;
            int i = targets.IndexOf(current);
            int delta = key == Key.Left || key == Key.Up ? -1 : 1;
            targets[i < 0 ? 0 : (i + delta + targets.Count) % targets.Count].Focus();
            return true;
        }

        void Refresh()
        {
            CheckGame();
            issue = Runtime.Readiness() ?? verificationIssue;
            Status();
        }

        void CheckGame()
        {
            if (child != null && child.HasExited)
            {
                int exit = child.ExitCode;
                child.Dispose();
                child = null;
                if (restore && Window.WindowState == WindowState.Minimized) Window.WindowState = WindowState.Normal;
                restore = false;
                issue = Runtime.Readiness() ?? verificationIssue;
                if (exit != 0)
                {
                    ShowLog(Path.Combine(Runtime.LogsDir, "bodycount.log"));
                    MessageBox.Show(Window, "Bodycount exited with code " + exit + ". Check the game log for details.", Window.Title);
                }
            }
            bool now = child != null || Runtime.IsRunning();
            if (now != running)
            {
                running = now;
                Status();
                Motion();
                if (page == "Home" && !now) Button("Play").Focus();
            }
        }

        void ShowLog(string path)
        {
            log = path;
            Button("ViewLog").Visibility = Visibility.Visible;
        }

        void RefreshLanguage()
        {
            var picker = Find<StackPanel>("LanguagePicker");
            var hint = Label("LanguageHint");
            picker.IsEnabled = !running && !busy;
            hint.Text = running ? "Close Bodycount to change the game language." :
                "Auto uses your system language when available, otherwise English.";
            if (running) return;
            try { Button("Language").Content = GameLanguage(SettingsPath, 0); }
            catch (Exception ex)
            {
                if (!(ex is IOException || ex is UnauthorizedAccessException ||
                    ex is InvalidDataException || ex is DecoderFallbackException)) throw;
                picker.IsEnabled = false;
                Button("Language").Content = "Unavailable";
                hint.Text = "Check settings.toml, then reopen Settings.";
            }
        }

        void Status()
        {
            if (page == "Preferences") RefreshLanguage();
            Button("Play").Content = running ? "PLAYING" : issue != null ? "INSTALL" : "PLAY";
#if LAUNCHER_PORTABLE
            if (!running && issue != null && !FreshInstall) Button("Play").Content = "PREPARE";
#endif
            Button("Play").IsEnabled = !running && !busy;
            Label("State").Text = busy ? "Working" : running ? "Playing" : issue != null ? "Setup required" : "Ready to play";
            Label("StateInfo").Text = issue != null ? "Check game files" : "Title Update 1";
            Find<System.Windows.Shapes.Ellipse>("Light").Fill =
                busy || issue != null ? Brushes.Orange : running ? Brushes.DeepSkyBlue : Brushes.Turquoise;
            FileStatus();
#if LAUNCHER_PORTABLE
            DetectionStatus();
#endif
        }

        void Play()
        {
            CheckGame();
            if (issue != null) Refresh();
            if (issue != null) {
                ShowPage("GameFiles");
                return;
            }
            if (busy || running) return;
            child = Runtime.Launch(Toggle("Skip").IsChecked == true);
            restore = Toggle("Minimize").IsChecked == true;
            if (restore) Window.WindowState = WindowState.Minimized;
            CheckGame();
        }
    }
}

