import AppKit
import ApplicationServices
import Carbon.HIToolbox

// TextEdit has a local login session, not a switchable mail account. Never
// enumerate windows or their contents, or follow focus into a new one.
enum TextEdit {
    private static func attribute(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
        var result: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, name as CFString, &result) == .success else { return nil }
        return result
    }

    private static func element(_ source: AXUIElement, _ key: String) -> AXUIElement? {
        guard let value = attribute(source, key), CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
        return (value as! AXUIElement)
    }

    private static func permitted() -> NSRunningApplication? {
        guard !Task.isCancelled, AXIsProcessTrusted(), !IsSecureEventInputEnabled(),
              let login = CGSessionCopyCurrentDictionary() as? [String: Any],
              login[kCGSessionOnConsoleKey] as? Bool == true,
              login[kCGSessionUserIDKey] as? UInt32 == getuid(),
              login["CGSSessionScreenIsLocked"] as? Bool != true,
              let app = NSWorkspace.shared.frontmostApplication,
              app.bundleURL?.path == "/System/Applications/TextEdit.app" else { return nil }
        return app
    }

    // TextEdit can show RTF directives as plain text even for an .rtf URL.
    // Only the formatted editor offers Format > Make Plain Text. Inspect
    // command metadata without opening a menu or invoking a command.
    private static func formatCommands(_ process: AXUIElement) -> [String]? {
        guard let bar = element(process, kAXMenuBarAttribute),
              let menus = attribute(bar, kAXChildrenAttribute) as? [AXUIElement],
              let format = menus.first(where: {
                  guard let title = attribute($0, kAXTitleAttribute) as? String else { return false }
                  return title == "Format" || title == "포맷"
              }),
              let children = attribute(format, kAXChildrenAttribute) as? [AXUIElement],
              let menu = children.first, let items = attribute(menu, kAXChildrenAttribute) as? [AXUIElement]
        else { return nil }
        return items.compactMap { item in
            guard attribute(item, kAXEnabledAttribute) as? Bool == true else { return nil }
            return attribute(item, kAXTitleAttribute) as? String
        }
    }

    private static func formatted(_ commands: [String]?) -> Bool {
        guard let commands else { return false }
        return commands.contains { $0 == "Make Plain Text" || $0 == "일반 텍스트 만들기" }
            && !commands.contains { $0 == "Make Rich Text" || $0 == "리치 텍스트 만들기" }
    }
    static func draft(scope: DraftScope, document: @escaping () -> String?,
                      formatCommands: @escaping () -> [String]?, current: @escaping () -> DraftScope?,
                      read: @escaping (DraftScope) -> NSAttributedString?) -> DraftObserver? {
        guard current() == scope, let selected = document(), let url = URL(string: selected),
              url.isFileURL, ["rtf", "rtfd"].contains(url.pathExtension.lowercased()),
              formatted(formatCommands()) else { return nil }
        return DraftObserver(current: {
            guard current() == scope, document() == selected, formatted(formatCommands()) else { return nil }
            return scope
        }, read: read)
    }

    static func select() -> (String, DraftObserver)? {
        guard let app = permitted() else { return nil }
        let process = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(process, 0.25)
        guard let window = element(process, kAXFocusedWindowAttribute),
              let field = element(process, kAXFocusedUIElementAttribute),
              element(field, kAXWindowAttribute) == window,
              attribute(field, kAXRoleAttribute) as? String == kAXTextAreaRole,
              let title = attribute(window, kAXTitleAttribute) as? String, !title.isEmpty,
              let watch = FocusWatch(app.processIdentifier, process) else { return nil }
        let scope = DraftScope(window: UUID().uuidString, account: String(getuid()), input: UUID().uuidString)
        func current() -> DraftScope? {
            guard watch.unchanged, permitted() == app,
                  element(process, kAXFocusedWindowAttribute) == window,
                  element(process, kAXFocusedUIElementAttribute) == field,
                  attribute(field, kAXRoleAttribute) as? String == kAXTextAreaRole,
                  attribute(window, kAXTitleAttribute) as? String == title else { return nil }
            return scope
        }
        func document() -> String? { attribute(window, kAXDocumentAttribute) as? String }
        let observer = draft(scope: scope, document: document,
                             formatCommands: { formatCommands(process) }, current: current) { selected in
            guard selected == scope,
                  let count = attribute(field, kAXNumberOfCharactersAttribute) as? Int, count >= 0 else { return nil }
            var range = CFRange(location: 0, length: count)
            guard let parameter = AXValueCreate(.cfRange, &range), current() == selected,
                  formatted(formatCommands(process)), watch.unchanged, !Task.isCancelled else { return nil }
            var result: CFTypeRef?
            let key = kAXAttributedStringForRangeParameterizedAttribute as CFString
            guard AXUIElementCopyParameterizedAttributeValue(field, key, parameter, &result) == .success,
                  let text = result as? NSAttributedString, text.length == count else { return nil }
            return text
        }
        guard let observer else { return nil }
        return ("텍스트 편집기 · \(title) · 본문 · 현재 Mac 계정", observer)
    }
}

// Remember even a short switch away and back between refreshes. If the app
// cannot notify us about both boundaries, do not begin observation.
private final class FocusWatch {
    private var observer: AXObserver?
    private static let changed = Notification.Name("Hearts.textEditFocusChanged")
    private let lock = NSLock()
    private var switched = false
    private var listener: NSObjectProtocol?
    var unchanged: Bool { lock.withLock { !switched } }

    init?(_ pid: pid_t, _ process: AXUIElement) {
        let status = AXObserverCreate(pid, { source, _, _, _ in
            NotificationCenter.default.post(name: FocusWatch.changed, object: source)
        }, &observer)
        guard status == .success, let observer else { return nil }
        // The main run loop can be delivering a change as the worker exits.
        // Do not pass an unretained Swift object through the C callback.
        listener = NotificationCenter.default.addObserver(forName: Self.changed, object: observer, queue: nil) {
            [weak self] _ in
            guard let self else { return }
            self.lock.withLock { self.switched = true }
        }
        for name in [kAXFocusedWindowChangedNotification, kAXFocusedUIElementChangedNotification] {
            guard AXObserverAddNotification(observer, process, name as CFString, nil) == .success else { return nil }
        }
        CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .commonModes)
    }

    deinit {
        if let listener { NotificationCenter.default.removeObserver(listener) }
        if let observer {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .commonModes)
        }
    }
}
