using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Launcher {
    [STAThread]
    static void Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, "runtime", "pythonw.exe");
        string app = Path.Combine(root, "main.py");
        try {
            if (!File.Exists(python)) throw new Exception("Please extract the entire ZIP before opening AskPaw.exe.");
            var start = new ProcessStartInfo(python, "\"" + app + "\"");
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.EnvironmentVariables["PYTHONUTF8"] = "1";
            start.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            start.EnvironmentVariables["PATH"] = Path.Combine(root, "runtime") + ";" + Environment.GetEnvironmentVariable("PATH");
            Process.Start(start);
        } catch (Exception error) {
            MessageBox.Show(error.Message + "\n\nRun Start.cmd for diagnostic output.", "AskPaw", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
}
