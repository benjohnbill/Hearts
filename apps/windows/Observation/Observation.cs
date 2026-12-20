using System.Text.Json;
using System.Text.RegularExpressions;

namespace Hearts.Windows;

// The queued request only opens the prompt. A separate, later hotkey
// confirms that same foreground window once. Both times are Win32 ticks.
public sealed class SelectionPrompt(nint candidate, int shownAt)
{
    private bool cancelled;

    public void Cancel() => cancelled = true;

    public nint Confirm(nint foreground, int postedAt)
    {
        if (cancelled) return 0;
        Cancel();
        return candidate == foreground && unchecked(postedAt - shownAt) > 0 ? candidate : 0;
    }
}

public sealed record DraftScope(nint Window, string Account, string Input, string DraftId, bool Sensitive = false);
public readonly record struct AttachmentInfo(int Type, bool? Hidden, int? Flags);

public sealed record Draft(string Text, int? AttachmentCount)
{
    private static readonly Regex Promise = new(
        @"첨부\s*(?:합니다|드립니다|했습니다|했어요?|해요|해\s*드립니다|하겠습니다|할게요?|하였습니다|하니)\b" +
        @"|\b(?:(?:I|we)(?:'ve|’ve|'m|’m|\s+(?:have|am|are|will))?\s+attach(?:ed|ing)?|" +
        @"(?:find|see|is|are)\s+(?:the\s+)?attached|attached\s+(?:is|are))\b",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.NonBacktracking);

    public static Draft FromAttachments(IEnumerable<AttachmentInfo> items, Func<string?> readBody)
    {
        const int inlineReference = 4; // PR_ATTACH_FLAGS: ATT_MHTML_REF
        var unknown = false;
        foreach (var item in items)
        {
            if (item.Hidden == true || (item.Flags & inlineReference) == inlineReference) continue;
            if (item is { Type: 1 or 5, Hidden: false, Flags: 0 }) return new Draft("", 1);
            unknown = true;
        }
        return !unknown && readBody() is { } body ? new Draft(body, 0) : new Draft("", null);
    }

    public bool? MissingAttachment
    {
        get
        {
            if (AttachmentCount is null) return null;
            if (AttachmentCount > 0) return false;
            foreach (var line in Text.AsSpan().EnumerateLines())
            {
                var text = line.TrimStart();
                if (text.StartsWith('>')) continue;
                if (text.StartsWith("-----Original Message-----") || text.StartsWith("보낸 사람:") ||
                    text.StartsWith("From:", StringComparison.OrdinalIgnoreCase)) break;
                if (Promise.IsMatch(text)) return true;
            }
            return false;
        }
    }
}

public interface IDraftWindow
{
    DraftScope? Current { get; }
    Draft Read(DraftScope selected);
}

// Supplied only by a trusted host with a current desktop_observation grant for
// control. Local window titles, addresses and native handles are not wire IDs.
public sealed record DesktopPermission(DraftScope Selected, string OwnerId, string AgentId,
    string SessionId, string AccountId, string WindowId, string InputId, string SourceRef,
    long ConsentVersion, DateTimeOffset ValidFrom, DateTimeOffset ValidUntil);

public sealed record ControlStep(string OwnerId, string AgentId, string SessionId, string TaskId,
    string StepId, string OperationKey, string Holder);

public sealed class Observation(IDraftWindow window)
{
    public DraftScope? Active { get; private set; }
    private bool? missing;
    private DesktopPermission? disclosure;
    public bool MissingAttachment => missing == true;
    public string Status => Active is { } scope
        ? $"관찰 중 · 창 {scope.Window} · 계정 {scope.Account}\n입력: {scope.Input} · 제어: 사용자 · " +
          (disclosure == null ? "이 기기에서만 확인" : "첨부 여부를 서버와 공유") +
          (missing switch { true => "\n첨부할 파일이 빠졌어요.", null => "\n첨부 여부를 확인할 수 없어요.", _ => "" })
        : "관찰 중지 · 제어: 사용자";

    public void Select(DraftScope selected, DesktopPermission? permission = null)
    {
        Stop();
        Active = selected;
        disclosure = permission?.Selected == selected ? permission : null;
        Refresh();
    }

    public void Stop()
    {
        Active = null;
        missing = null;
        disclosure = null;
    }

    // A host may couple a selected surface to the current authenticated K01
    // step. Progress can invalidate selection; it never grants screen access.
    public bool CheckControl(JsonElement record, ControlStep expected, DateTimeOffset now)
    {
        string? Text(string name) => record.TryGetProperty(name, out var value) &&
            value.ValueKind == JsonValueKind.String ? value.GetString() : null;
        bool Revision(string name) => record.TryGetProperty(name, out var value) &&
            value.ValueKind == JsonValueKind.Number && value.TryGetInt64(out var number) && number > 0;
        if (record.ValueKind == JsonValueKind.Object && Text("handoff") == "H07" &&
            Regex.IsMatch(Text("contract_version") ?? "", @"\A1\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\z") &&
            record.TryGetProperty("required_extensions", out var extensions) &&
            extensions.ValueKind == JsonValueKind.Array && extensions.GetArrayLength() == 0 &&
            Text("requester_id") == expected.OwnerId && Text("owner_id") == expected.OwnerId &&
            Text("agent_id") == expected.AgentId && Text("device_session") == expected.SessionId &&
            Text("task_id") == expected.TaskId && Text("step_id") == expected.StepId &&
            Text("operation_key") == expected.OperationKey && Text("control_holder") == expected.Holder &&
            Text("state") is "running" or "pending" or "waiting" &&
            Revision("state_revision") && Revision("assignment_revision") &&
            record.TryGetProperty("grant", out var grant) && grant.ValueKind == JsonValueKind.Object &&
            grant.TryGetProperty("valid_from", out var start) && start.ValueKind == JsonValueKind.String &&
            start.TryGetDateTimeOffset(out var from) && now >= from &&
            grant.TryGetProperty("valid_until", out var end) && end.ValueKind == JsonValueKind.String &&
            end.TryGetDateTimeOffset(out var until) && now < until)
            return true;

        Stop();
        return false;
    }

    public void Refresh()
    {
        if (Active is not { } selected) return;
        if (selected.Sensitive || selected.Window == 0 || string.IsNullOrWhiteSpace(selected.Account) ||
            string.IsNullOrWhiteSpace(selected.Input) || string.IsNullOrWhiteSpace(selected.DraftId) ||
            selected != window.Current || Active != selected)
        {
            Stop();
            return;
        }
        var draft = window.Read(selected);
        if (Active != selected || selected != window.Current)
        {
            Stop();
            return;
        }
        missing = draft.MissingAttachment;
    }

    // The standalone helper has no control grant and no transport. A host can
    // release only this projection to its already authorized control receiver.
    public void Publish(DesktopPermission? grant, DateTimeOffset now, long revision, Action<byte[]> receive)
    {
        if (grant == null || grant != disclosure || grant.Selected != Active || missing == null ||
            now < grant.ValidFrom || now >= grant.ValidUntil) return;
        if (window.Current != Active || Active == null)
        {
            Stop();
            return;
        }
        string[] fields = ["attachment_missing"];
        receive(JsonSerializer.SerializeToUtf8Bytes(new
        {
            contract_version = "1.1.0", required_extensions = Array.Empty<string>(),
            requester_id = grant.OwnerId, owner_id = grant.OwnerId, agent_id = grant.AgentId,
            roles = new[] { "owner" }, device_session = grant.SessionId,
            grant = new
            {
                consent_version = grant.ConsentVersion, purpose = "desktop_observation",
                audience = grant.OwnerId, channel = "desktop", allowed_fields = fields,
                destination = "control", valid_from = grant.ValidFrom, valid_until = grant.ValidUntil
            },
            account_id = grant.AccountId, source_ref = grant.SourceRef, source_revision = revision,
            handoff = "H01", delivery_id = Guid.NewGuid(), kind = "update",
            occurred_at = now, received_at = now, read_id = Guid.NewGuid(),
            consent_version = grant.ConsentVersion, fields_read = fields, coverage = "selected_window",
            gaps = Array.Empty<string>(), correction_evidence = Array.Empty<string>(),
            desktop = new
            {
                platform = "windows", window_id = grant.WindowId, input_id = grant.InputId,
                sensitive = false, attachment_missing = missing
            }
        }));
    }
}
