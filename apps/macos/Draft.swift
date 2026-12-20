import AppKit
import ApplicationServices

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

// The worker owns reads. Stop can arrive on the UI thread while AX is
// blocked, so only the selection and result share a lock, never an AX call.
final class DraftObserver {
    enum Destination { case deviceOnly, control }
    private let destination: Destination
    private let current: () -> DraftScope?
    private let read: (DraftScope) -> NSAttributedString?
    private let lock = NSLock()
    private var active: DraftScope?
    private var missing: Bool?
    var scope: DraftScope? { lock.withLock { active } }
    var attachmentMissing: Bool? { lock.withLock { missing } }

    init(destination: Destination = .deviceOnly, current: @escaping () -> DraftScope?,
         read: @escaping (DraftScope) -> NSAttributedString?) {
        self.destination = destination
        self.current = current
        self.read = read
    }

    var desktop: Desktop? {
        guard destination == .control, let scope, let attachmentMissing else { return nil }
        guard current() == scope else {
            stop()
            return nil
        }
        return Desktop(window_id: scope.window, input_id: scope.input, attachment_missing: attachmentMissing)
    }

    func start() {
        let selected = current()
        lock.withLock {
            active = Task.isCancelled ? nil : selected
            missing = nil
        }
        refresh()
    }

    func stop() {
        lock.withLock {
            active = nil
            missing = nil
        }
    }

    func refresh() {
        guard let scope, current() == scope, !Task.isCancelled, self.scope == scope,
              let draft = read(scope), self.scope == scope, current() == scope else {
            stop()
            return
        }
        var missing = true
        let attachment = NSAttributedString.Key(kAXAttachmentTextAttribute.takeUnretainedValue() as String)
        draft.enumerateAttributes(in: NSRange(location: 0, length: draft.length)) { attributes, _, stop in
            if attributes[.attachment] != nil || attributes[attachment] != nil {
                missing = false
                stop.pointee = true
            }
        }
        // An unannotated replacement character is not proof of absence.
        let finding = missing && draft.string.contains("\u{fffc}") ? nil : missing
        lock.withLock {
            if active == scope && !Task.isCancelled { self.missing = finding }
        }
    }
}
