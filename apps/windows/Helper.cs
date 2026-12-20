using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Threading;
using Microsoft.CSharp.RuntimeBinder;

namespace Hearts.Windows;

internal sealed class Helper : Window
{
    private readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 12, 0, 12) };
    private readonly Button stop = new() { Content = "관찰 중지 · Ctrl+Alt+F10", Padding = new Thickness(8) };
    private readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromSeconds(1) };
    private readonly WinEvent handler;
    private nint hwnd, foregroundHook, focusHook;
    private OutlookDraft? draft;
    private Observation? observation;
    private bool busy;

    [STAThread]
    public static void Main() => new Application().Run(new Helper());

    private Helper()
    {
        Title = "Hearts · 첨부 확인";
        Topmost = true;
        Width = 430;
        MinWidth = 330;
        SizeToContent = SizeToContent.Height;
        FontSize = 16;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        Content = new StackPanel
        {
            Margin = new Thickness(20),
            Children =
            {
                new TextBlock
                {
                    TextWrapping = TextWrapping.Wrap,
                    Text = "클래식 Outlook에서 저장한 초안의 본문에 커서를 놓고 Ctrl+Alt+F9를 누르세요. " +
                           "선택한 창의 계정, 본문과 첨부 여부만 이 기기에서 확인해요. 전송하지 않아요."
                }, status, stop
            }
        };
        handler = Changed;
        stop.Click += (_, _) => Stop();
        timer.Tick += (_, _) => Check();
        StateChanged += (_, _) => { if (WindowState == WindowState.Minimized) Stop(); };
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        hwnd = new WindowInteropHelper(this).Handle;
        HwndSource.FromHwnd(hwnd).AddHook(Message);
        Stop();
        // A late stop must never accidentally select a different window.
        if (!WTSRegisterSessionNotification(hwnd, 0) || !RegisterHotKey(hwnd, 2, 0x4003, 0x79) ||
            !RegisterHotKey(hwnd, 1, 0x4003, 0x78))
            status.Text = "잠금 감지 또는 단축키를 사용할 수 없어 관찰을 시작할 수 없어요.";
    }

    private nint Message(nint handle, int message, nint key, nint data, ref bool handled)
    {
        if (message is 0x02B1 or 0x0218) Stop(); // session change or power transition
        if (message == 0x0312 && (key == 1 || key == 2)) // WM_HOTKEY
        {
            handled = true;
            if (key == 2 || busy || foregroundHook != 0) Stop();
            else if (WindowState != WindowState.Minimized) Check(OutlookDraft.GetForegroundWindow());
        }
        return 0;
    }

    private void Check(nint? selected = null, DraftScope? start = null)
    {
        if (busy) return;
        busy = true;
        try
        {
            if (selected is { } target)
            {
                // Stop on the first transition, even if focus returns between timer ticks.
                foregroundHook = SetWinEventHook(3, 3, 0, handler, 0, 0, 0);
                uint thread = GetWindowThreadProcessId(target, out _);
                if (thread != 0) focusHook = SetWinEventHook(0x8005, 0x8005, 0, handler, 0, thread, 0);
                if (foregroundHook == 0 || focusHook == 0) { Stop(); return; }
                draft = OutlookDraft.Bind(target);
                if (draft?.Current is not { } scope || foregroundHook == 0) { Stop(); return; }
                observation = new Observation(draft);
                status.Text = $"관찰 중 · 창 {scope.Window} · 계정 {scope.Account}\n입력: {scope.Input} · 제어: 사용자";
                stop.IsEnabled = true;
                var selectedSession = observation;
                Dispatcher.BeginInvoke(DispatcherPriority.Background, () =>
                {
                    if (observation == selectedSession) Check(start: scope);
                });
                return;
            }
            if (start != null) observation?.Select(start);
            else observation?.Refresh();
            if (observation?.Active == null) { Stop(); return; }
            status.Text = observation.Status;
            stop.IsEnabled = true;
            timer.Start();
        }
        catch (Exception error) when (error is COMException or InvalidOperationException or
                                       ElementNotAvailableException or RuntimeBinderException or UnauthorizedAccessException)
        {
            Stop();
        }
        finally { busy = false; }
    }

    private void Changed(nint hook, uint kind, nint window, int obj, int child, uint thread, uint timestamp)
    {
        if (hook == foregroundHook || hook == focusHook) Stop();
    }

    private void Stop()
    {
        timer.Stop();
        draft?.Close();
        draft = null;
        observation?.Stop();
        observation = null;
        if (foregroundHook != 0) UnhookWinEvent(foregroundHook);
        if (focusHook != 0) UnhookWinEvent(focusHook);
        foregroundHook = focusHook = 0;
        stop.IsEnabled = false;
        status.Text = "관찰 중지 · 제어: 사용자\n대상을 확인할 수 없다면 관찰하지 않아요.";
    }

    protected override void OnClosed(EventArgs e)
    {
        Stop();
        UnregisterHotKey(hwnd, 1);
        UnregisterHotKey(hwnd, 2);
        WTSUnRegisterSessionNotification(hwnd);
        base.OnClosed(e);
    }

    private delegate void WinEvent(nint hook, uint kind, nint window, int obj, int child, uint thread, uint timestamp);
    [DllImport("user32.dll")] private static extern nint SetWinEventHook(uint first, uint last, nint module, WinEvent callback, uint process, uint thread, uint flags);
    [DllImport("user32.dll")] private static extern bool UnhookWinEvent(nint hook);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint window, out uint process);
    [DllImport("user32.dll")] private static extern bool RegisterHotKey(nint hwnd, int id, uint modifiers, uint key);
    [DllImport("user32.dll")] private static extern bool UnregisterHotKey(nint hwnd, int id);
    [DllImport("wtsapi32.dll")] private static extern bool WTSRegisterSessionNotification(nint hwnd, uint flags);
    [DllImport("wtsapi32.dll")] private static extern bool WTSUnRegisterSessionNotification(nint hwnd);
}
