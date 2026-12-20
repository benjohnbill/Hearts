import AppKit
import ApplicationServices
import Carbon.HIToolbox

// TextEdit has a local login session, not a switchable mail account. Never
// enumerate running apps, windows or controls, or follow focus into a new one.
@MainActor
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
        guard AXIsProcessTrusted(), !IsSecureEventInputEnabled(),
              let login = CGSessionCopyCurrentDictionary() as? [String: Any],
              login[kCGSessionOnConsoleKey] as? Bool == true,
              login[kCGSessionUserIDKey] as? UInt32 == getuid(),
              login["CGSSessionScreenIsLocked"] as? Bool != true,
              let app = NSWorkspace.shared.frontmostApplication,
              app.bundleURL?.path == "/System/Applications/TextEdit.app" else { return nil }
        return app
    }

    // AXTextArea is shared with plain text. Bind the selected document URL
    // too; an unknown or unsaved format does not authorize a body read.
    static func draft(scope: DraftScope, document: @escaping () -> String?,
                      current: @escaping () -> DraftScope?,
                      read: @escaping (DraftScope) -> NSAttributedString?) -> DraftObserver? {
        guard current() == scope, let selected = document(), let url = URL(string: selected),
              url.isFileURL, ["rtf", "rtfd"].contains(url.pathExtension.lowercased()) else { return nil }
        return DraftObserver(current: {
            guard current() == scope, document() == selected else { return nil }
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
        let observer = draft(scope: scope, document: document, current: current) { selected in
            guard selected == scope,
                  let count = attribute(field, kAXNumberOfCharactersAttribute) as? Int, count >= 0 else { return nil }
            var range = CFRange(location: 0, length: count)
            guard let parameter = AXValueCreate(.cfRange, &range), current() == selected else { return nil }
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
    private(set) var unchanged = true

    init?(_ pid: pid_t, _ process: AXUIElement) {
        let status = AXObserverCreate(pid, { _, _, _, context in
            guard let context else { return }
            Unmanaged<FocusWatch>.fromOpaque(context).takeUnretainedValue().unchanged = false
        }, &observer)
        guard status == .success, let observer else { return nil }
        let context = Unmanaged.passUnretained(self).toOpaque()
        for name in [kAXFocusedWindowChangedNotification, kAXFocusedUIElementChangedNotification] {
            guard AXObserverAddNotification(observer, process, name as CFString, context) == .success else { return nil }
        }
        CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .commonModes)
    }

    deinit {
        if let observer {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .commonModes)
        }
    }
}
