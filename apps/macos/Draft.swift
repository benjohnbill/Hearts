import AppKit

struct DraftScope: Equatable {
    let window: String
    let account: String
    let input: String
}

// Only this projection belongs in a K09 DesktopObservation, never the draft.
struct Desktop: Encodable {
    let platform = "macos"
    let window_id: String
    let input_id: String
    let sensitive = false
    let attachment_missing: Bool
}

@MainActor
final class DraftObserver {
    private let current: () -> DraftScope?
    private let read: (DraftScope) -> NSAttributedString?
    private(set) var scope: DraftScope?
    private(set) var attachmentMissing: Bool?

    init(current: @escaping () -> DraftScope?, read: @escaping (DraftScope) -> NSAttributedString?) {
        self.current = current
        self.read = read
    }

    var desktop: Desktop? {
        guard let scope, let attachmentMissing else { return nil }
        return Desktop(window_id: scope.window, input_id: scope.input, attachment_missing: attachmentMissing)
    }

    func start() {
        scope = current()
        refresh()
    }

    func stop() {
        scope = nil
        attachmentMissing = nil
    }

    func refresh() {
        guard let scope, current() == scope, let draft = read(scope),
              self.scope == scope, current() == scope else {
            stop()
            return
        }
        var missing = true
        draft.enumerateAttribute(.attachment, in: NSRange(location: 0, length: draft.length)) { value, _, stop in
            if value != nil {
                missing = false
                stop.pointee = true
            }
        }
        attachmentMissing = missing
    }
}
