using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("TikTok Studio Pro")]
[assembly: AssemblyDescription("TikTok Sinhala Lyrics Video Creator & Photo Editor Pro")]
[assembly: AssemblyCompany("The_Black Hart Studio")]
[assembly: AssemblyProduct("TikTok Studio Pro")]
[assembly: AssemblyVersion("1.1.2.0")]
[assembly: AssemblyFileVersion("1.1.2.0")]

namespace TikTokStudioPro
{
    static class Program
    {
        private const string BaseUrl = "http://localhost:8000";
        private const string HealthUrl = "http://127.0.0.1:8000/api/health";
        private static Mutex _singleInstanceMutex;

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [STAThread]
        static void Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            string appDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            string version = ReadVersion(appDir);

            // Support --version diagnostic check without launching GUI
            if (args != null && args.Length > 0 && args[0] == "--version")
            {
                Console.WriteLine("TikTok Studio Pro v" + version);
                return;
            }

            bool createdNew;
            _singleInstanceMutex = new Mutex(true, "Local\\TikTokStudioPro_SingleInstance_v1", out createdNew);

            // If another instance or backend is already running on :8000, just open the app window!
            if (!createdNew || IsBackendHealthy())
            {
                OpenAppWindow(BaseUrl);
                return;
            }

            try
            {
                Application.Run(new StudioTrayContext(appDir, version));
            }
            finally
            {
                if (_singleInstanceMutex != null)
                {
                    try { _singleInstanceMutex.ReleaseMutex(); } catch { }
                    _singleInstanceMutex.Dispose();
                }
            }
        }

        private static string ReadVersion(string appDir)
        {
            try
            {
                string vp = Path.Combine(appDir, "VERSION");
                if (File.Exists(vp))
                {
                    string v = File.ReadAllText(vp).Trim();
                    if (!string.IsNullOrEmpty(v)) return v;
                }
            }
            catch { }
            return "1.1.2";
        }

        internal static bool IsBackendHealthy()
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(HealthUrl);
                req.Timeout = 1000;
                req.ReadWriteTimeout = 1000;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                {
                    return resp.StatusCode == HttpStatusCode.OK;
                }
            }
            catch
            {
                return false;
            }
        }

        internal static void OpenAppWindow(string url)
        {
            string[] candidates = new string[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Google\Chrome\Application\chrome.exe")
            };

            Rectangle wa = Screen.PrimaryScreen != null
                ? Screen.PrimaryScreen.WorkingArea
                : new Rectangle(0, 0, 1280, 720);
            int winW = Math.Min(1440, Math.Max(960, wa.Width - 24));
            int winH = Math.Min(900, Math.Max(640, wa.Height - 24));
            string sizeArg = "--window-size=" + winW + "," + winH;

            foreach (string browser in candidates)
            {
                if (File.Exists(browser))
                {
                    try
                    {
                        Process.Start(new ProcessStartInfo
                        {
                            FileName = browser,
                            Arguments = "--app=" + url + " " + sizeArg,
                            UseShellExecute = false
                        });
                        return;
                    }
                    catch { }
                }
            }

            try
            {
                Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
            }
            catch { }
        }
    }

    sealed class SplashForm : Form
    {
        private readonly Label _statusLabel;

        public SplashForm(string version, Icon icon)
        {
            float dpiScale = 1.0f;
            try
            {
                using (Graphics g = CreateGraphics())
                {
                    if (g.DpiX > 0) dpiScale = g.DpiX / 96.0f;
                }
            }
            catch { }
            Func<int, int> S = (px) => (int)Math.Round(px * dpiScale);

            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(S(420), S(164));
            BackColor = Color.FromArgb(14, 15, 22);
            ShowInTaskbar = false;
            TopMost = true;
            if (icon != null) Icon = icon;

            Panel border = new Panel
            {
                Dock = DockStyle.Fill,
                Padding = new Padding(S(18)),
                BackColor = Color.FromArgb(14, 15, 22)
            };
            border.Paint += (s, e) =>
            {
                using (Pen pen = new Pen(Color.FromArgb(56, 189, 248), Math.Max(2f, dpiScale * 1.5f)))
                {
                    e.Graphics.DrawRectangle(pen, 1, 1, border.Width - 3, border.Height - 3);
                }
            };

            Label title = new Label
            {
                Text = "TikTok Studio Pro",
                Font = new Font("Segoe UI", 16f, FontStyle.Bold),
                ForeColor = Color.White,
                AutoSize = true,
                Location = new Point(S(22), S(20))
            };

            Label ver = new Label
            {
                Text = "v" + version + "  ·  Video & Photo Editor",
                Font = new Font("Segoe UI", 9f, FontStyle.Regular),
                ForeColor = Color.FromArgb(245, 158, 11),
                AutoSize = true,
                Location = new Point(S(24), S(56))
            };

            _statusLabel = new Label
            {
                Text = "Starting local studio engine...",
                Font = new Font("Segoe UI", 9.5f, FontStyle.Regular),
                ForeColor = Color.FromArgb(180, 195, 210),
                AutoSize = false,
                AutoEllipsis = true,
                Location = new Point(S(24), S(96)),
                Size = new Size(S(372), S(24))
            };

            ProgressBar bar = new ProgressBar
            {
                Style = ProgressBarStyle.Marquee,
                MarqueeAnimationSpeed = 24,
                Location = new Point(S(24), S(128)),
                Size = new Size(S(372), S(12))
            };

            border.Controls.Add(title);
            border.Controls.Add(ver);
            border.Controls.Add(_statusLabel);
            border.Controls.Add(bar);
            Controls.Add(border);
        }

        public void SetStatus(string text)
        {
            if (InvokeRequired)
            {
                try { BeginInvoke((Action)(() => _statusLabel.Text = text)); } catch { }
            }
            else
            {
                _statusLabel.Text = text;
            }
        }
    }

    sealed class StudioTrayContext : ApplicationContext
    {
        private readonly string _appDir;
        private readonly string _version;
        private readonly NotifyIcon _trayIcon;
        private readonly Icon _appIcon;
        private Process _backendProc;

        public StudioTrayContext(string appDir, string version)
        {
            _appDir = appDir;
            _version = version;
            _appIcon = LoadIcon();

            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("Open TikTok Studio Pro", null, (s, e) => Program.OpenAppWindow("http://localhost:8000"));
            menu.Items.Add("Open Photo Editor Pro", null, (s, e) => Program.OpenAppWindow("http://localhost:8000/photo-editor/"));
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Exit & Stop Server", null, (s, e) => ShutdownAndExit());

            _trayIcon = new NotifyIcon
            {
                Icon = _appIcon ?? SystemIcons.Application,
                Text = "TikTok Studio Pro v" + version,
                ContextMenuStrip = menu,
                Visible = true
            };
            _trayIcon.DoubleClick += (s, e) => Program.OpenAppWindow("http://localhost:8000");

            StartStudioAsync();
        }

        private Icon LoadIcon()
        {
            try
            {
                return Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            }
            catch
            {
                return SystemIcons.Application;
            }
        }

        private void StartStudioAsync()
        {
            SplashForm splash = new SplashForm(_version, _appIcon);
            splash.Show();

            Thread t = new Thread(() =>
            {
                try
                {
                    string venvPy = Path.Combine(_appDir, @"venv\Scripts\python.exe");
                    if (!File.Exists(venvPy))
                    {
                        bool ok = SetupCoreVenvWithPermission(splash);
                        if (!ok)
                        {
                            CloseSplashAndExit(splash);
                            return;
                        }
                    }

                    splash.SetStatus("Starting FastAPI local server...");
                    StartBackendProcess(venvPy);

                    // Wait up to 25 seconds for /api/health
                    bool ready = false;
                    for (int i = 0; i < 50; i++)
                    {
                        if (Program.IsBackendHealthy())
                        {
                            ready = true;
                            break;
                        }
                        if (_backendProc != null && _backendProc.HasExited)
                        {
                            break;
                        }
                        Thread.Sleep(500);
                    }

                    CloseSplash(splash);

                    if (!ready)
                    {
                        MessageBox.Show(
                            "The local studio server could not start.\n\nPlease make sure Python 3.10+ is installed or reinstall using TikTokStudioPro-Setup.exe.",
                            "TikTok Studio Pro",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error
                        );
                        ShutdownAndExit();
                        return;
                    }

                    Program.OpenAppWindow("http://localhost:8000");
                    _trayIcon.ShowBalloonTip(
                        2500,
                        "TikTok Studio Pro v" + _version,
                        "Running in the system tray. Right-click this icon anytime to open or exit.",
                        ToolTipIcon.Info
                    );
                }
                catch (Exception ex)
                {
                    CloseSplash(splash);
                    MessageBox.Show(
                        "Failed to start TikTok Studio Pro:\n" + ex.Message,
                        "TikTok Studio Pro",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                    ShutdownAndExit();
                }
            });
            t.IsBackground = true;
            t.Start();
        }

        private bool SetupCoreVenvWithPermission(SplashForm splash)
        {
            DialogResult consent = DialogResult.No;
            splash.Invoke((Action)(() =>
            {
                splash.Hide();
                consent = MessageBox.Show(
                    "First-Time Lightweight Core Setup (~35 MB)\n\n" +
                    "TikTok Studio Pro needs to install its lightweight core runtime (FastAPI, FFmpeg, Pillow).\n\n" +
                    "NOTE: Heavy AI models (PyTorch / Demucs / Voice Aligner) will NOT be downloaded now — " +
                    "you can choose to download them later inside the app only when you have data.\n\n" +
                    "Allow downloading the ~35 MB core runtime now?",
                    "TikTok Studio Pro — Permission Required",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question
                );
                if (consent == DialogResult.Yes) splash.Show();
            }));

            if (consent != DialogResult.Yes) return false;

            string sysPy = FindSystemPython();
            if (string.IsNullOrEmpty(sysPy))
            {
                MessageBox.Show(
                    "Python 3.10+ was not found on this PC.\n\n" +
                    "Please install Python from https://www.python.org/downloads/ (check 'Add Python to PATH') and launch TikTok Studio Pro again.",
                    "Python Required",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning
                );
                return false;
            }

            splash.SetStatus("Creating local Python environment...");
            RunHidden(sysPy, "-m venv venv", _appDir);

            string venvPy = Path.Combine(_appDir, @"venv\Scripts\python.exe");
            if (!File.Exists(venvPy)) return false;

            string reqFile = File.Exists(Path.Combine(_appDir, "requirements-core.txt"))
                ? "requirements-core.txt"
                : "requirements.txt";

            splash.SetStatus("Installing core engine (~35 MB)...");
            int rc = RunHidden(venvPy, "-m pip install --disable-pip-version-check -r \"" + reqFile + "\"", _appDir);
            if (rc != 0)
            {
                MessageBox.Show(
                    "Core runtime installation failed. Please check your internet connection/data and try again.",
                    "Setup Failed",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return false;
            }
            return true;
        }

        private string FindSystemPython()
        {
            foreach (string cmd in new[] { "python", "py" })
            {
                try
                {
                    ProcessStartInfo psi = new ProcessStartInfo
                    {
                        FileName = cmd,
                        Arguments = cmd == "py" ? "-3 --version" : "--version",
                        CreateNoWindow = true,
                        UseShellExecute = false,
                        RedirectStandardOutput = true,
                        RedirectStandardError = true
                    };
                    using (Process p = Process.Start(psi))
                    {
                        p.WaitForExit(3000);
                        if (p.ExitCode == 0)
                        {
                            return cmd;
                        }
                    }
                }
                catch { }
            }
            return null;
        }

        private int RunHidden(string fileName, string args, string cwd)
        {
            ProcessStartInfo psi = new ProcessStartInfo
            {
                FileName = fileName,
                Arguments = args,
                WorkingDirectory = cwd,
                CreateNoWindow = true,
                UseShellExecute = false
            };
            using (Process p = Process.Start(psi))
            {
                p.WaitForExit();
                return p.ExitCode;
            }
        }

        private void StartBackendProcess(string venvPy)
        {
            ProcessStartInfo psi = new ProcessStartInfo
            {
                FileName = venvPy,
                Arguments = "-m uvicorn backend.main:app --host 127.0.0.1 --port 8000",
                WorkingDirectory = _appDir,
                CreateNoWindow = true,
                UseShellExecute = false
            };
            _backendProc = Process.Start(psi);
        }

        private void CloseSplash(SplashForm splash)
        {
            try
            {
                if (!splash.IsDisposed)
                {
                    splash.Invoke((Action)(() => splash.Close()));
                }
            }
            catch { }
        }

        private void CloseSplashAndExit(SplashForm splash)
        {
            CloseSplash(splash);
            ShutdownAndExit();
        }

        private void ShutdownAndExit()
        {
            try
            {
                if (_backendProc != null && !_backendProc.HasExited)
                {
                    _backendProc.Kill();
                    _backendProc.WaitForExit(2000);
                }
            }
            catch { }

            try
            {
                _trayIcon.Visible = false;
                _trayIcon.Dispose();
            }
            catch { }

            ExitThread();
        }
    }
}
