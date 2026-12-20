using System.Text.Json;
using Hearts.Windows;

var selected = new DraftScope(42, "업무", "본문", "draft-A");
var window = new Desktop(selected);
var observation = new Observation(window);
var now = DateTimeOffset.Parse(Environment.GetEnvironmentVariable("HEARTS_NOW")!);
var permission = new DesktopPermission(selected, "demo-user", "career", "web-1", "demo-personal",
    "selected", "draft", "draft-1", 1, now.AddMinutes(-10), now.AddHours(24).AddMinutes(-10));
var receipt = new List<byte[]>();
void Publish(DesktopPermission? consent) => observation.Publish(consent, now, 7, receipt.Add);
using var control = JsonDocument.Parse(Console.In.ReadToEnd());
var step = new ControlStep("demo-user", "career", "web-1", "work-42", "move", "move-42", "career");
var initial = control.RootElement[0];
if (!observation.CheckControl(initial, step, now) || window.Reads.Count > 0)
    throw new Exception("Valid progress must not enable capture by itself.");
if (args.Single() == "negative")
{
    window.Current = selected with { Window = 99 };
    // A selection request made in A was delivered only after B came forward.
    // Neither that request nor an already queued confirmation may open B.
    var delayed = new SelectionPrompt(window.Current.Window, shownAt: 200);
    if (delayed.Confirm(99, postedAt: 150) != 0 ||
        new SelectionPrompt(42, 200).Confirm(99, 220) != 0)
        throw new Exception("An unconfirmed window reached the draft reader.");
    var cancelled = new SelectionPrompt(42, 200);
    cancelled.Cancel();
    if (cancelled.Confirm(42, 220) != 0)
        throw new Exception("A pending confirmation was revived after a switch.");
    Console.WriteLine("Queued selection, switched window and cancelled return denied before binding");
    observation.Select(selected);
    if (observation.Active != null || window.Reads.Count != 0)
        throw new Exception("Selection raced a window change and collected another draft.");
    Console.WriteLine("Stale selection denied before read");
    DraftScope?[] changes = [
        selected with { Window = 99 }, selected with { Account = "다른 계정" },
        selected with { Input = "받는 사람" }, selected with { DraftId = "draft-B" },
        selected with { Sensitive = true }, null
    ];
    foreach (var changed in changes)
    {
        window.Current = selected;
        observation.Select(selected);
        if (observation.Active != selected) throw new Exception("Missing positive control");
        window.Reads.Clear();
        window.Current = changed;
        observation.Refresh();
        window.Current = selected;
        observation.Refresh();
        AssertStopped();
    }
    observation.Select(selected);
    window.Reads.Clear();
    observation.Stop();
    observation.Refresh();
    AssertStopped();
    void AssertStopped()
    {
        if (observation.Active != null || observation.MissingAttachment || window.Reads.Count != 0 ||
            observation.Status.Contains("업무") || observation.Status.Contains("첨부"))
            throw new Exception("Observation must stop, discard evidence and not rearm on return");
    }
    Console.WriteLine("6 switched or unavailable surfaces and explicit stop blocked; 0 late reads");
    foreach (var invalid in new[] { selected with { Sensitive = true }, selected with { Account = "" },
                                    selected with { Window = 0 }, selected with { DraftId = "" },
                                    selected with { Input = "" } })
    {
        window.Current = invalid;
        observation.Select(invalid);
        AssertStopped();
    }
    window.Current = selected;
    window.DuringRead = observation.Stop;
    observation.Select(selected);
    if (observation.MissingAttachment || observation.Active != null)
        throw new Exception("A late read cannot restore a warning after a withdrawal.");
    window.DuringRead = () => window.Current = selected with { Account = "다른 계정" };
    observation.Select(selected);
    if (observation.MissingAttachment || observation.Active != null)
        throw new Exception("Discard a read that raced an account change.");
    Console.WriteLine("5 unverifiable scopes and 2 interrupted reads denied");
    window.DuringRead = null;
    window.Current = selected;
    foreach (var text in new[] { "No attachments are required.", "첨부하지 않습니다.", "첨부된 파일은 없습니다.",
                                "Please do not attach the document.", "첨부 파일이 필요하지 않습니다." })
    {
        window.Draft = new Draft(text, 0);
        observation.Select(selected);
        if (observation.Active == null || observation.MissingAttachment)
            throw new Exception("A no-attachment statement must stay silent.");
    }
    Console.WriteLine("5 explicit no-attachment statements suppressed");
    window.Draft = Draft.FromAttachments([new AttachmentInfo(1, null, 0)], () => "자료를 첨부합니다.");
    observation.Select(selected);
    if (observation.MissingAttachment || !observation.Status.Contains("확인할 수 없"))
        throw new Exception("An unknown attachment list cannot prove an omission.");
    Console.WriteLine("Unknown attachment list distinguished");
    Publish(permission);
    window.Draft = new Draft("증빙 파일을 첨부합니다.", 0);
    observation.Refresh();
    Publish(null);
    Publish(permission);
    if (receipt.Count != 0) throw new Exception("A later grant disclosed a device-only read.");
    Publish(permission with { ValidUntil = now });
    Publish(permission with { Selected = selected with { Window = 13 } });
    var expired = permission with { ValidUntil = now };
    observation.Select(selected, expired);
    Publish(expired);
    observation.Select(selected, permission);
    Publish(permission with { AccountId = "wrong-account" });
    window.Current = selected with { Account = "다른 계정" };
    Publish(permission);
    if (receipt.Count != 0) throw new Exception("Denied content reached the control receiver");
    Console.WriteLine("Unknown, device-only, expired, mismatched or switched: 0 disclosures");
    window.Current = selected;
    foreach (var change in control.RootElement.EnumerateArray().Skip(1))
    {
        observation.Select(selected);
        if (!observation.CheckControl(initial, step, now) || observation.Active == null)
            throw new Exception("Valid Control status unexpectedly stopped capture");
        window.Reads.Clear();
        if (observation.CheckControl(change, step, now))
            throw new Exception("Wrong, unsupported or stopped progress retained capture");
        observation.Refresh();
        AssertStopped();
    }
    Console.WriteLine("Rejected K01, incompatible scope, stop and takeover halted observation");
    return;
}
var prompt = new SelectionPrompt(42, shownAt: 200);
if (prompt.Confirm(42, postedAt: 220) != selected.Window || prompt.Confirm(42, postedAt: 240) != 0)
    throw new Exception("Confirmation must bind exactly one selection after the prompt is shown.");
observation.Select(selected);
if (observation.Active != selected || !observation.MissingAttachment ||
    !observation.Status.Contains("42") || !observation.Status.Contains("업무") ||
    !observation.Status.Contains("본문") || !observation.Status.Contains("첨부") ||
    !observation.Status.Contains("사용자") || !window.Reads.SequenceEqual(["deadline"]))
    throw new Exception("The selected deadline draft needs a visible local attachment warning.");
Console.WriteLine("Selected window, account, input, control and missing attachment: passed");
Publish(null);
if (receipt.Count != 0) throw new Exception("Default selection is device only");
observation.Select(selected, permission);
if (observation.Status.Contains("이 기기에서만")) throw new Exception("Misleading destination indicator");
Publish(permission);
var signature = new AttachmentInfo(1, false, 4);
window.Draft = Draft.FromAttachments([signature, new AttachmentInfo(1, true, 0)], () => "증빙 파일을 첨부합니다.");
observation.Refresh();
if (!observation.MissingAttachment)
    throw new Exception("An inline signature must not satisfy the requested file.");
window.Draft = Draft.FromAttachments([signature, new AttachmentInfo(1, false, 0)], () => "파일을 첨부합니다.");
observation.Refresh();
if (observation.Active == null || observation.MissingAttachment)
    throw new Exception("Manual attachment should clear the warning.");
Publish(permission);
if (receipt.Count != 2) throw new Exception("Missing authorized changes");
foreach (var wire in receipt)
    Console.WriteLine("REPORT " + System.Text.Encoding.UTF8.GetString(wire));
window.Draft = new Draft("제출 일정은 다음 주입니다.", 0);
observation.Refresh();
if (observation.MissingAttachment) throw new Exception("No missing attachment was implied.");
Console.WriteLine("Manual repair and unrelated draft suppressed");
window.Draft = new Draft("I've attached the requested evidence.", 0);
observation.Refresh();
if (!observation.MissingAttachment) throw new Exception("An affirmative attachment statement was missed.");
window.Draft = new Draft("참고용 원문입니다.\n> 증빙을 첨부합니다.", 0);
observation.Refresh();
if (observation.MissingAttachment) throw new Exception("A quotation is not a promise to attach.");

sealed class Desktop(DraftScope current) : IDraftWindow
{
    private readonly DraftScope original = current;
    public DraftScope? Current { get; set; } = current;
    public List<string> Reads { get; } = [];
    public Draft Draft { get; set; } = new("마감 전에 증빙을 첨부합니다.", 0);
    public Action? DuringRead { get; set; }

    public Draft Read(DraftScope selected)
    {
        var local = Current == original && selected == original;
        Reads.Add(local ? "deadline" : "other");
        DuringRead?.Invoke();
        return local ? Draft : new Draft("다른 창의 표식", 0);
    }
}
