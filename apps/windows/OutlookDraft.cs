using System.Runtime.InteropServices;
using System.Windows.Automation;

namespace Hearts.Windows;

// Bind only the running classic Outlook inspector selected by the user. No mailbox
// enumeration, screenshots, writes, input injection or startup of another application.
internal sealed class OutlookDraft : IDraftWindow
{
    private static readonly Guid Outlook = new("0006F03A-0000-0000-C000-000000000046");
    private readonly nint handle;
    private readonly dynamic inspector;
    private readonly dynamic mail;
    private readonly dynamic account;
    private readonly string input;
    private bool closed;

    private OutlookDraft(nint handle, object inspector, object mail, object account, string input)
    {
        this.handle = handle;
        this.inspector = inspector;
        this.mail = mail;
        this.account = account;
        this.input = input;
    }

    public static OutlookDraft? Bind(nint selected)
    {
        if (BodyInput(selected) is not { } input) return null;
        GetActiveObject(in Outlook, 0, out object application);
        dynamic? inspector = ((dynamic)application).ActiveInspector();
        if (inspector is not IOleWindow window || window.GetWindow(out var hwnd) != 0 || hwnd != selected ||
            BodyInput(selected) != input) return null;
        object? current = inspector.CurrentItem;
        if (current == null) return null;
        dynamic item = current;
        if ((int)item.Class != 43 || (bool)item.Sent || string.IsNullOrWhiteSpace((string?)item.EntryID)) return null;
        object? account = item.SendUsingAccount;
        return account == null ? null : new OutlookDraft(selected, inspector, item, account, input);
    }

    public void Close() => closed = true;

    public DraftScope? Current
    {
        get
        {
            if (closed || BodyInput(handle) != input || !ReferenceEquals(mail, inspector.CurrentItem) ||
                mail.Sent || !ReferenceEquals(account, mail.SendUsingAccount) || closed) return null;
            return new DraftScope(handle, account.DisplayName, input, mail.EntryID);
        }
    }

    public Draft Read(DraftScope selected)
    {
        if (Current != selected || closed) return new Draft("", null);
        int count;
        try { count = mail.Attachments.Count; }
        catch (COMException) { return new Draft("", null); }
        // A signature image can also appear in Attachments. Never claim a file
        // is missing on ambiguous evidence, or fetch its name or contents.
        if (count != 0) return new Draft("", count);
        if (Current != selected || closed) return new Draft("", null);
        return new Draft(mail.Body, count);
    }

    private static string? BodyInput(nint selected)
    {
        if (selected == 0 || GetForegroundWindow() != selected) return null;
        var focus = AutomationElement.FocusedElement;
        if (focus == null || focus.Current.ControlType != ControlType.Document ||
            focus.GetCurrentPropertyValue(AutomationElement.IsPasswordProperty, true) is not false ||
            !focus.Current.HasKeyboardFocus || focus.Current.IsOffscreen) return null;
        var identity = focus.GetRuntimeId();
        for (var element = focus; element != null; element = TreeWalker.RawViewWalker.GetParent(element))
        {
            if (element.Current.NativeWindowHandle == selected && GetForegroundWindow() == selected)
                return "본문 · " + string.Join('.', identity);
            if (element.Current.ControlType == ControlType.Window) break;
        }
        return null;
    }

    [ComImport, Guid("00000114-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IOleWindow
    {
        [PreserveSig] int GetWindow(out nint window);
        [PreserveSig] int ContextSensitiveHelp(bool enter);
    }

    [DllImport("oleaut32.dll", PreserveSig = false)]
    private static extern void GetActiveObject(in Guid id, nint reserved, [MarshalAs(UnmanagedType.IUnknown)] out object instance);

    [DllImport("user32.dll")]
    internal static extern nint GetForegroundWindow();
}
