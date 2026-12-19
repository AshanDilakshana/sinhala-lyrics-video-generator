using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("TikTok Studio Pro Setup")]
[assembly: AssemblyDescription("Windows Installer for TikTok Studio Pro")]
[assembly: AssemblyCompany("The_Black Hart Studio")]
[assembly: AssemblyProduct("TikTok Studio Pro Setup")]
[assembly: AssemblyVersion("1.1.2.0")]
[assembly: AssemblyFileVersion("1.1.2.0")]

namespace TikTokStudioProSetup
{
    static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [STAThread]
        static void Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args != null && args.Length > 0)
            {
                if (args[0] == "--version")
                {
                    Console.WriteLine("TikTok Studio Pro Setup");
                    return;
                }
                if (args[0] == "--silent")
                {
                    string targetDir = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                        "TikTokStudioPro"
                    );
                    for (int i = 1; i < args.Length - 1; i++)
                    {
                        if (args[i] == "--dir" && !string.IsNullOrEmpty(args[i + 1]))
                        {
                            targetDir = args[i + 1].Trim().Trim('"');
                        }
                    }
                    int rc = InstallerCore.RunSilentUpdate(targetDir);
                    Environment.Exit(rc);
                    return;
                }
            }
            Application.Run(new InstallerForm());
        }
    }

    static class InstallerCore
    {
        public static string ReadEmbeddedVersion()
        {
            try
            {
                Assembly asm = Assembly.GetExecutingAssembly();
                using (Stream s = asm.GetManifestResourceStream("TikTokStudioPro.VERSION"))
                {
                    if (s != null)
                    {
                        using (StreamReader sr = new StreamReader(s))
                        {
                            string v = sr.ReadToEnd().Trim();
                            if (!string.IsNullOrEmpty(v)) return v;
                        }
                    }
                }
            }
            catch { }
            return "1.1.2";
        }

        public static void ExtractPayload(string targetDir, Action<int, string> onProgress)
        {
            Directory.CreateDirectory(targetDir);
            Assembly asm = Assembly.GetExecutingAssembly();
            using (Stream payloadStream = asm.GetManifestResourceStream("TikTokStudioPro.payload.zip"))
            {
                if (payloadStream == null)
                {
                    throw new Exception("Embedded application payload was not found inside installer.");
                }
                using (ZipArchive archive = new ZipArchive(payloadStream, ZipArchiveMode.Read))
                {
                    int total = Math.Max(1, archive.Entries.Count);
                    int done = 0;
                    string fullRoot = Path.GetFullPath(targetDir);
                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        string rel = entry.FullName.Replace('/', '\\').TrimStart('\\');
                        if (string.IsNullOrEmpty(rel)) continue;
                        string destPath = Path.GetFullPath(Path.Combine(targetDir, rel));
                        if (!destPath.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase))
                        {
                            continue;
                        }
                        if (rel.EndsWith("\\"))
                        {
                            Directory.CreateDirectory(destPath);
                        }
                        else
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(destPath));
                            try
                            {
                                entry.ExtractToFile(destPath, true);
                            }
                            catch (IOException)
                            {
                                // If TikTokStudioPro.exe is currently running during silent self-update,
                                // stage it beside the running exe without aborting the update.
                                if (destPath.EndsWith("TikTokStudioPro.exe", StringComparison.OrdinalIgnoreCase))
                                {
                                    entry.ExtractToFile(destPath + ".new", true);
                                }
                                else
                                {
                                    throw;
                                }
                            }
                        }
                        done++;
                        if (onProgress != null && (done % 5 == 0 || done == total))
                        {
                            int pct = 12 + (int)((done / (double)total) * 70.0);
                            onProgress(pct, "Installing (" + done + "/" + total + " files)...");
                        }
                    }
                }
            }
        }

        public static int RunSilentUpdate(string targetDir)
        {
            try
            {
                ExtractPayload(targetDir, null);
                string version = ReadEmbeddedVersion();
                string exePath = Path.Combine(targetDir, "TikTokStudioPro.exe");
                string iconPath = Path.Combine(targetDir, @"desktop\app.ico");
                if (!File.Exists(iconPath)) iconPath = exePath;
                WriteUninstallerAndRegistry(targetDir, exePath, iconPath, version);
                return 0;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("Silent update failed: " + ex.Message);
                return 1;
            }
        }

        public static void WriteUninstallerAndRegistry(string targetDir, string exePath, string iconPath, string version)
        {
            try
            {
                string uninstallBat = Path.Combine(targetDir, "uninstall.bat");
                string batContent =
                    "@echo off\r\n" +
                    "title Uninstall TikTok Studio Pro\r\n" +
                    "echo Stopping TikTok Studio Pro...\r\n" +
                    "taskkill /F /IM TikTokStudioPro.exe >nul 2>&1\r\n" +
                    "powershell -NoProfile -Command \"Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*backend.main:app*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }\" >nul 2>&1\r\n" +
                    "del /F /Q \"%USERPROFILE%\\Desktop\\TikTok Studio Pro.lnk\" >nul 2>&1\r\n" +
                    "rmdir /S /Q \"%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\TikTok Studio Pro\" >nul 2>&1\r\n" +
                    "reg delete \"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\TikTokStudioPro\" /f >nul 2>&1\r\n" +
                    "echo TikTok Studio Pro shortcuts and registry entries removed.\r\n" +
                    "echo You may safely delete the folder: %~dp0\r\n" +
                    "pause\r\n";
                File.WriteAllText(uninstallBat, batContent);

                using (RegistryKey key = Registry.CurrentUser.CreateSubKey(
                    @"Software\Microsoft\Windows\CurrentVersion\Uninstall\TikTokStudioPro"))
                {
                    if (key != null)
                    {
                        key.SetValue("DisplayName", "TikTok Studio Pro");
                        key.SetValue("DisplayVersion", version);
                        key.SetValue("Publisher", "The_Black Hart Studio");
                        key.SetValue("InstallLocation", targetDir);
                        key.SetValue("DisplayIcon", iconPath);
                        key.SetValue("UninstallString", "\"" + uninstallBat + "\"");
                        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    }
                }
            }
            catch { }
        }
    }

    sealed class InstallerForm : Form
    {
        private readonly TextBox _pathBox;
        private readonly CheckBox _desktopShortcut;
        private readonly CheckBox _startMenuShortcut;
        private readonly CheckBox _launchAfter;
        private readonly ProgressBar _progressBar;
        private readonly Label _statusLabel;
        private readonly Button _installBtn;
        private readonly Button _browseBtn;
        private readonly Button _cancelBtn;
        private readonly string _appVersion;
        private bool _installing;
        private bool _finished;

        public InstallerForm()
        {
            _appVersion = ReadEmbeddedVersion();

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
            Text = "TikTok Studio Pro Setup v" + _appVersion;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(S(560), S(420));
            BackColor = Color.FromArgb(14, 15, 22);
            ForeColor = Color.White;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            // Header Banner
            Panel header = new Panel
            {
                Dock = DockStyle.Top,
                Height = S(86),
                BackColor = Color.FromArgb(20, 22, 32)
            };
            header.Paint += (s, e) =>
            {
                using (Pen pen = new Pen(Color.FromArgb(45, 55, 72), 1))
                {
                    e.Graphics.DrawLine(pen, 0, header.Height - 1, header.Width, header.Height - 1);
                }
            };

            Label title = new Label
            {
                Text = "TikTok Studio Pro",
                Font = new Font("Segoe UI", 17f, FontStyle.Bold),
                ForeColor = Color.White,
                AutoSize = true,
                Location = new Point(S(22), S(14))
            };
            Label subtitle = new Label
            {
                Text = "Version " + _appVersion + "  ·  Sinhala Lyrics Video Creator & Photo Editor Pro",
                Font = new Font("Segoe UI", 9.5f, FontStyle.Regular),
                ForeColor = Color.FromArgb(245, 158, 11),
                AutoSize = true,
                Location = new Point(S(24), S(52))
            };
            header.Controls.Add(title);
            header.Controls.Add(subtitle);

            // Body
            Label locLabel = new Label
            {
                Text = "Install Location:",
                Font = new Font("Segoe UI", 9.5f, FontStyle.Bold),
                ForeColor = Color.FromArgb(220, 225, 235),
                AutoSize = true,
                Location = new Point(S(24), S(104))
            };

            string defaultDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "TikTokStudioPro"
            );

            _pathBox = new TextBox
            {
                Text = defaultDir,
                Font = new Font("Segoe UI", 9.5f),
                BackColor = Color.FromArgb(26, 28, 38),
                ForeColor = Color.White,
                BorderStyle = BorderStyle.FixedSingle,
                Location = new Point(S(24), S(130)),
                Size = new Size(S(412), S(28))
            };

            _browseBtn = new Button
            {
                Text = "Browse...",
                Font = new Font("Segoe UI", 9f),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(38, 42, 56),
                ForeColor = Color.White,
                Location = new Point(S(444), S(129)),
                Size = new Size(S(92), S(30)),
                Cursor = Cursors.Hand
            };
            _browseBtn.FlatAppearance.BorderColor = Color.FromArgb(70, 78, 98);
            _browseBtn.Click += (s, e) =>
            {
                using (FolderBrowserDialog dlg = new FolderBrowserDialog())
                {
                    dlg.SelectedPath = _pathBox.Text;
                    if (dlg.ShowDialog() == DialogResult.OK)
                    {
                        _pathBox.Text = dlg.SelectedPath;
                    }
                }
            };

            _desktopShortcut = new CheckBox
            {
                Text = "Create Desktop shortcut (TikTok Studio Pro)",
                Checked = true,
                AutoSize = true,
                ForeColor = Color.FromArgb(220, 225, 235),
                Font = new Font("Segoe UI", 9.5f),
                Location = new Point(S(24), S(172))
            };

            _startMenuShortcut = new CheckBox
            {
                Text = "Create Start Menu shortcut",
                Checked = true,
                AutoSize = true,
                ForeColor = Color.FromArgb(220, 225, 235),
                Font = new Font("Segoe UI", 9.5f),
                Location = new Point(S(24), S(200))
            };

            _launchAfter = new CheckBox
            {
                Text = "Launch TikTok Studio Pro after installation",
                Checked = true,
                AutoSize = true,
                ForeColor = Color.FromArgb(220, 225, 235),
                Font = new Font("Segoe UI", 9.5f),
                Location = new Point(S(24), S(228))
            };

            Label dataNote = new Label
            {
                Text = "Data-Friendly Setup: Large AI models (PyTorch, Demucs, Voice Aligner) are NOT\n" +
                       "downloaded automatically during install. Inside the app, you choose when to download them.",
                Font = new Font("Segoe UI", 8.5f),
                ForeColor = Color.FromArgb(125, 211, 252),
                BackColor = Color.FromArgb(18, 34, 48),
                Padding = new Padding(S(10), S(8), S(10), S(8)),
                Location = new Point(S(24), S(262)),
                Size = new Size(S(512), S(54))
            };

            _statusLabel = new Label
            {
                Text = "Ready to install TikTok Studio Pro v" + _appVersion + ".",
                Font = new Font("Segoe UI", 9f),
                ForeColor = Color.FromArgb(180, 190, 205),
                AutoSize = false,
                AutoEllipsis = true,
                Location = new Point(S(24), S(326)),
                Size = new Size(S(512), S(22))
            };

            _progressBar = new ProgressBar
            {
                Minimum = 0,
                Maximum = 100,
                Value = 0,
                Location = new Point(S(24), S(352)),
                Size = new Size(S(512), S(12))
            };

            _cancelBtn = new Button
            {
                Text = "Cancel",
                Font = new Font("Segoe UI", 9.5f),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(38, 42, 56),
                ForeColor = Color.White,
                Location = new Point(S(338), S(374)),
                Size = new Size(S(94), S(32)),
                Cursor = Cursors.Hand
            };
            _cancelBtn.FlatAppearance.BorderColor = Color.FromArgb(70, 78, 98);
            _cancelBtn.Click += (s, e) => Close();

            _installBtn = new Button
            {
                Text = "Install",
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(245, 158, 11),
                ForeColor = Color.FromArgb(15, 15, 20),
                Font = new Font("Segoe UI", 9.5f, FontStyle.Bold),
                Location = new Point(S(440), S(374)),
                Size = new Size(S(96), S(32)),
                Cursor = Cursors.Hand
            };
            _installBtn.FlatAppearance.BorderSize = 0;
            _installBtn.Click += OnInstallClicked;

            Controls.Add(header);
            Controls.Add(locLabel);
            Controls.Add(_pathBox);
            Controls.Add(_browseBtn);
            Controls.Add(_desktopShortcut);
            Controls.Add(_startMenuShortcut);
            Controls.Add(_launchAfter);
            Controls.Add(dataNote);
            Controls.Add(_statusLabel);
            Controls.Add(_progressBar);
            Controls.Add(_cancelBtn);
            Controls.Add(_installBtn);
        }

        private string ReadEmbeddedVersion()
        {
            return InstallerCore.ReadEmbeddedVersion();
        }

        private void SetUiState(int pct, string text)
        {
            if (InvokeRequired)
            {
                BeginInvoke((Action)(() => SetUiState(pct, text)));
                return;
            }
            _progressBar.Value = Math.Max(0, Math.Min(100, pct));
            _statusLabel.Text = text;
        }

        private void OnInstallClicked(object sender, EventArgs e)
        {
            if (_finished)
            {
                if (_launchAfter.Checked)
                {
                    string exePath = Path.Combine(_pathBox.Text.Trim(), "TikTokStudioPro.exe");
                    if (File.Exists(exePath))
                    {
                        Process.Start(new ProcessStartInfo
                        {
                            FileName = exePath,
                            WorkingDirectory = _pathBox.Text.Trim(),
                            UseShellExecute = true
                        });
                    }
                }
                Close();
                return;
            }

            if (_installing) return;
            string targetDir = _pathBox.Text.Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show("Please select an installation folder.", "Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _installing = true;
            _installBtn.Enabled = false;
            _browseBtn.Enabled = false;
            _pathBox.Enabled = false;
            _desktopShortcut.Enabled = false;
            _startMenuShortcut.Enabled = false;
            _cancelBtn.Enabled = false;

            bool makeDesktop = _desktopShortcut.Checked;
            bool makeStartMenu = _startMenuShortcut.Checked;

            Thread t = new Thread(() =>
            {
                try
                {
                    SetUiState(5, "Preparing installation folder...");
                    SetUiState(12, "Extracting application files...");
                    InstallerCore.ExtractPayload(targetDir, SetUiState);

                    string exePath = Path.Combine(targetDir, "TikTokStudioPro.exe");
                    string iconPath = Path.Combine(targetDir, @"desktop\app.ico");
                    if (!File.Exists(iconPath)) iconPath = exePath;

                    SetUiState(86, "Creating shortcuts...");
                    if (makeDesktop)
                    {
                        string deskLnk = Path.Combine(
                            Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                            "TikTok Studio Pro.lnk"
                        );
                        CreateShortcut(deskLnk, exePath, targetDir, iconPath, "TikTok Studio Pro");
                    }
                    if (makeStartMenu)
                    {
                        string startDir = Path.Combine(
                            Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                            "TikTok Studio Pro"
                        );
                        Directory.CreateDirectory(startDir);
                        CreateShortcut(
                            Path.Combine(startDir, "TikTok Studio Pro.lnk"),
                            exePath,
                            targetDir,
                            iconPath,
                            "TikTok Studio Pro"
                        );
                    }

                    SetUiState(94, "Registering Windows uninstall entry...");
                    InstallerCore.WriteUninstallerAndRegistry(targetDir, exePath, iconPath, _appVersion);

                    SetUiState(100, "Installation complete! Click Finish to start.");
                    BeginInvoke((Action)(() =>
                    {
                        _installing = false;
                        _finished = true;
                        _installBtn.Text = "Finish";
                        _installBtn.BackColor = Color.FromArgb(16, 185, 129);
                        _installBtn.Enabled = true;
                        _cancelBtn.Visible = false;
                    }));
                }
                catch (Exception ex)
                {
                    BeginInvoke((Action)(() =>
                    {
                        _installing = false;
                        _installBtn.Enabled = true;
                        _browseBtn.Enabled = true;
                        _pathBox.Enabled = true;
                        _cancelBtn.Enabled = true;
                        _statusLabel.Text = "Installation failed: " + ex.Message;
                        MessageBox.Show(
                            "Installation failed:\n\n" + ex.Message,
                            "TikTok Studio Pro Setup",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error
                        );
                    }));
                }
            });
            t.IsBackground = true;
            t.Start();
        }

        private void CreateShortcut(string lnkPath, string targetExe, string workDir, string iconPath, string desc)
        {
            try
            {
                string vbs = Path.Combine(Path.GetTempPath(), "tk_mklnk_" + Guid.NewGuid().ToString("N") + ".vbs");
                string script =
                    "Set sh = CreateObject(\"WScript.Shell\")\r\n" +
                    "Set sc = sh.CreateShortcut(\"" + lnkPath.Replace("\"", "\"\"") + "\")\r\n" +
                    "sc.TargetPath = \"" + targetExe.Replace("\"", "\"\"") + "\"\r\n" +
                    "sc.WorkingDirectory = \"" + workDir.Replace("\"", "\"\"") + "\"\r\n" +
                    "sc.IconLocation = \"" + iconPath.Replace("\"", "\"\"") + ",0\"\r\n" +
                    "sc.Description = \"" + desc.Replace("\"", "\"\"") + "\"\r\n" +
                    "sc.Save\r\n";
                File.WriteAllText(vbs, script);
                ProcessStartInfo psi = new ProcessStartInfo
                {
                    FileName = "wscript.exe",
                    Arguments = "//nologo \"" + vbs + "\"",
                    CreateNoWindow = true,
                    UseShellExecute = false
                };
                using (Process p = Process.Start(psi))
                {
                    p.WaitForExit(5000);
                }
                try { File.Delete(vbs); } catch { }
            }
            catch { }
        }
    }
}
