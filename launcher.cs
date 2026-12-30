using System;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher {
    const string AppName = "CarLab 三轮车仿真";
    static string exe = Application.ExecutablePath;
    static string root = Path.GetDirectoryName(exe);
    static string python = BuildPaths.Python;

    static void Shortcut(string folder) {
        string path = Path.Combine(folder,AppName+".lnk");
        if (File.Exists(path)) return;
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link = shell.CreateShortcut(path);
        link.TargetPath = exe;
        link.Arguments = "--open";
        link.WorkingDirectory = root;
        link.IconLocation = exe + ",0";
        link.Description = "打开 CarLab 三轮车仿真";
        link.Save();
        dynamic saved = shell.CreateShortcut(path);
        if (!File.Exists(path) || !String.Equals((string)saved.TargetPath,exe,StringComparison.OrdinalIgnoreCase))
            throw new IOException("快捷方式未能保存。");
    }

    [STAThread]
    static int Main(string[] args) {
        bool check = args.Length == 1 && args[0]=="--check";
        if (!File.Exists(Path.Combine(root,"desktop.py"))) root=BuildPaths.Home;
        string log = Path.Combine(root,".cache",check ? "launcher-check.log" : "launcher.log");
        try {
            if (!File.Exists(Path.Combine(root,"desktop.py")) || !File.Exists(python))
                throw new FileNotFoundException("找不到 CarLab 工程或 Python。请在工程目录运行 build_launcher.ps1。");
            Directory.CreateDirectory(Path.GetDirectoryName(log));
            if(check) {
                string testFolder=Path.Combine(root,".cache","shortcut-"+Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(testFolder);
                Shortcut(testFolder);
                File.Delete(Path.Combine(testFolder,AppName+".lnk"));
                Directory.Delete(testFolder);
            } else if(args.Length==0 && !String.Equals(Path.GetDirectoryName(exe),Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),StringComparison.OrdinalIgnoreCase)) {
                try { Shortcut(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)); }
                catch(Exception e) { MessageBox.Show("桌面图标创建失败，仍将启动仿真。\n"+e.Message,AppName); }
            }
            bool first;
            using (Mutex guard=new Mutex(true,check ? null : @"Local\CarLabDesktopSimulator",out first)) {
                if(!first) {
                    MessageBox.Show("仿真已经打开。请在任务栏切换到 CarLab 窗口。",AppName);
                    return 0;
                }
                ProcessStartInfo info = new ProcessStartInfo(python,"-B -X utf8 desktop.py"+(check?" --check":""));
                info.WorkingDirectory=root;
                info.UseShellExecute=false;
                info.CreateNoWindow=true;
                info.RedirectStandardError=true;
                info.RedirectStandardOutput=true;
                info.StandardErrorEncoding=Encoding.UTF8;
                info.StandardOutputEncoding=Encoding.UTF8;
                using(Process p=Process.Start(info)) {
                    var output=p.StandardOutput.ReadToEndAsync();
                    var errors=p.StandardError.ReadToEndAsync();
                    p.WaitForExit();
                    File.WriteAllText(log,output.Result+errors.Result,Encoding.UTF8);
                    if(p.ExitCode!=0 && !check)
                        MessageBox.Show("启动失败，请查看日志。\n"+log+"\n"+errors.Result,AppName,MessageBoxButtons.OK,MessageBoxIcon.Error);
                    return p.ExitCode;
                }
            }
        } catch(Exception e) {
            if(check) File.WriteAllText(log,e.ToString(),Encoding.UTF8);
            else MessageBox.Show(e.Message,AppName,MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}
