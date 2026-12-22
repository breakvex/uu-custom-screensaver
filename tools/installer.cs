using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new InstallForm(args.Length > 0 && args[0] == "--auto"));
    }
}

class InstallForm : Form
{
    Label lblStatus;
    TextBox txtLog;
    Button btnClose;
    string tempDir;
    bool autoClose;

    public InstallForm(bool auto)
    {
        autoClose = auto;
        Text = "UU自定义屏保 安装程序";
        ClientSize = new Size(580, 380);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = false;
        Font = new Font("Microsoft YaHei UI", 9f);

        Label title = new Label();
        title.Text = "UU自定义屏保";
        title.Font = new Font("Microsoft YaHei UI", 15f, FontStyle.Bold);
        title.AutoSize = true;
        title.Location = new Point(20, 16);
        Controls.Add(title);

        lblStatus = new Label();
        lblStatus.Text = "正在准备安装…";
        lblStatus.AutoSize = true;
        lblStatus.Location = new Point(22, 58);
        Controls.Add(lblStatus);

        txtLog = new TextBox();
        txtLog.Multiline = true;
        txtLog.ReadOnly = true;
        txtLog.ScrollBars = ScrollBars.Vertical;
        txtLog.Location = new Point(20, 88);
        txtLog.Size = new Size(540, 230);
        txtLog.Font = new Font("Microsoft YaHei UI", 8.5f);
        Controls.Add(txtLog);

        btnClose = new Button();
        btnClose.Text = "请稍候…";
        btnClose.Enabled = false;
        btnClose.Size = new Size(110, 32);
        btnClose.Location = new Point(450, 330);
        btnClose.Click += delegate { Close(); };
        Controls.Add(btnClose);

        Shown += delegate
        {
            Thread worker = new Thread(Run);
            worker.IsBackground = true;
            worker.Start();
        };
        FormClosing += delegate(object s, FormClosingEventArgs e)
        {
            if (!btnClose.Enabled)
            {
                e.Cancel = true;
                SetStatus("正在安装，请稍候…");
            }
        };
    }

    void SetStatus(string text)
    {
        if (IsDisposed) return;
        if (InvokeRequired) { BeginInvoke(new Action<string>(SetStatus), text); return; }
        lblStatus.Text = text;
    }

    void Log(string line)
    {
        if (IsDisposed) return;
        if (InvokeRequired) { BeginInvoke(new Action<string>(Log), line); return; }
        txtLog.AppendText(line + Environment.NewLine);
    }

    void Done(int code)
    {
        if (IsDisposed) return;
        if (InvokeRequired) { BeginInvoke(new Action<int>(Done), code); return; }
        btnClose.Enabled = true;
        btnClose.Text = code == 0 ? "完成" : "关闭";
        if (code == 0)
        {
            lblStatus.Text = "安装完成。";
            btnClose.Focus();
        }
        else
        {
            lblStatus.Text = "安装失败（退出码 " + code + "），日志：" + Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "UUPrivacyScreensaver", "install.log");
        }
        if (autoClose)
        {
            Close();
        }
    }

    static void CopyResource(Assembly asm, string name, string dest)
    {
        using (Stream input = asm.GetManifestResourceStream(name))
        {
            if (input == null) throw new InvalidOperationException("缺少内嵌资源 " + name);
            using (FileStream output = File.Create(dest))
            {
                input.CopyTo(output);
            }
        }
    }

    void Run()
    {
        int code = -1;
        try
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            tempDir = Path.Combine(Path.GetTempPath(), "UUInstaller_" + Guid.NewGuid().ToString("N").Substring(0, 8));
            Directory.CreateDirectory(tempDir);
            string zip = Path.Combine(tempDir, "payload.zip");
            string script = Path.Combine(tempDir, "install.ps1");
            CopyResource(asm, "payload.zip", zip);
            CopyResource(asm, "install.ps1", script);
            string payload = Path.Combine(tempDir, "payload");
            ZipFile.ExtractToDirectory(zip, payload);
            SetStatus("正在安装守护组件…");

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = "powershell.exe";
            psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\" -SrcDir \"" + payload + "\"";
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = new UTF8Encoding(false);
            psi.StandardErrorEncoding = new UTF8Encoding(false);
            psi.WorkingDirectory = tempDir;

            using (Process process = new Process())
            {
                process.StartInfo = psi;
                process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (!string.IsNullOrEmpty(e.Data)) Log(e.Data);
                };
                process.Start();
                process.BeginErrorReadLine();
                string line;
                while ((line = process.StandardOutput.ReadLine()) != null)
                {
                    Log(line);
                }
                process.WaitForExit();
                code = process.ExitCode;
            }
        }
        catch (Exception exc)
        {
            Log("安装程序出错：" + exc.Message);
            code = -1;
        }
        finally
        {
            try
            {
                if (tempDir != null && Directory.Exists(tempDir))
                {
                    Directory.Delete(tempDir, true);
                }
            }
            catch { }
        }
        Done(code);
    }
}
