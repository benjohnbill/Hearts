import AppKit

@main
struct Negative {
    @MainActor static func main() throws {
        let selected = DraftScope(window: "selected", account: "demo-personal", input: "draft")
        var document: String?
        var commands: [String]? = ["Make Plain Text"]
        var accesses = 0
        func selectDraft() -> DraftObserver? {
            TextEdit.draft(scope: selected, document: { document }, formatCommands: { commands },
                           current: { selected }) { _ in
                accesses += 1
                return NSAttributedString(string: "Synthetic deadline draft")
            }
        }
        for unsupported in [nil, "file:///synthetic/plain.txt", "https://example.invalid/draft.rtf"] {
            document = unsupported
            precondition(selectDraft() == nil && accesses == 0)
        }
        document = "file:///synthetic/draft.rtf"
        for mode in [nil, [], ["Make Rich Text"], ["리치 텍스트 만들기"], ["Make Plain Text", "Make Rich Text"]] as [[String]?] {
            commands = mode
            precondition(selectDraft() == nil && accesses == 0)
        }
        commands = ["일반 텍스트 만들기"]
        let formatted = selectDraft()!
        formatted.start()
        precondition(formatted.attachmentMissing == true && accesses == 1)
        commands = ["리치 텍스트 만들기"]
        formatted.refresh()
        precondition(formatted.scope == nil && formatted.attachmentMissing == nil && accesses == 1)
        accesses = 0
        commands = ["Make Plain Text"]
        document = "file:///synthetic/draft.rtfd"
        let converted = selectDraft()!
        converted.start()
        precondition(converted.attachmentMissing == true && accesses == 1)
        document = "file:///synthetic/draft.txt"
        converted.refresh()
        precondition(converted.scope == nil && converted.attachmentMissing == nil && accesses == 1)
        let changed: [DraftScope?] = [
            DraftScope(window: "other", account: selected.account, input: selected.input),
            DraftScope(window: selected.window, account: "other", input: selected.input),
            DraftScope(window: selected.window, account: selected.account, input: "other"),
            nil, // Permission withdrawn; no current surface.
        ]
        for next in changed {
            var current: DraftScope? = selected
            var reads: [DraftScope] = []
            let observer = DraftObserver(current: { current }, read: { scope in
                reads.append(scope)
                return NSAttributedString(string: current == selected ? "Deadline" : "Unselected marker")
            })
            observer.start()
            precondition(observer.attachmentMissing == true)
            current = next
            observer.refresh()
            current = selected
            observer.refresh()
            guard reads == [selected], observer.scope == nil, observer.desktop == nil,
                  observer.attachmentMissing == nil else {
                print("Capture continued or retained a result after a scope change")
                exit(1)
            }
        }
        let denied = DraftObserver(current: { nil }, read: { _ in fatalError("Unauthorized read") })
        denied.start()
        precondition(denied.scope == nil && denied.desktop == nil)

        var content: NSAttributedString? = NSAttributedString(string: "Deadline")
        let observer = DraftObserver(current: { selected }, read: { _ in content })
        observer.start()
        content = nil
        observer.refresh()
        precondition(observer.attachmentMissing == nil && observer.desktop == nil)
        var stillPermitted = true
        let interrupted = DraftObserver(destination: .control, current: { stillPermitted ? selected : nil }, read: { _ in
            stillPermitted = false
            return NSAttributedString(string: "Read interrupted")
        })
        interrupted.start()
        precondition(interrupted.attachmentMissing == nil && interrupted.desktop == nil)

        var permission = true
        let late = DraftObserver(destination: .control, current: { permission ? selected : nil },
                                 read: { _ in NSAttributedString(string: "Deadline") })
        late.start()
        precondition(late.desktop != nil)
        permission = false
        precondition(late.desktop == nil)
        permission = true
        guard late.scope == nil, late.attachmentMissing == nil, late.desktop == nil else {
            print("A withdrawn observation became available again")
            exit(1)
        }

        let uncertain = DraftObserver(current: { selected }, read: { _ in NSAttributedString(string: "\u{fffc}") })
        uncertain.start()
        precondition(uncertain.attachmentMissing == nil)
        _ = NSApplication.shared
        let stalled = DispatchSemaphore(value: 0)
        let resume = DispatchSemaphore(value: 0)
        let returned = DispatchSemaphore(value: 0)
        let slow = DraftObserver(current: { selected }, read: { _ in
            guard !Thread.isMainThread else {
                print("Stop stalled: body read on the main thread")
                exit(1)
            }
            stalled.signal()
            precondition(resume.wait(timeout: .now() + 3) == .success)
            returned.signal()
            return NSAttributedString(string: "Late content")
        })
        let panel = ObservationPanel(select: { ("Slow draft", slow) })
        panel.startButton.performClick(nil)
        let deadline = Date().addingTimeInterval(3)
        while !panel.status.stringValue.contains("Slow draft") {
            precondition(Date() < deadline)
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        panel.confirmButton.performClick(nil)
        while stalled.wait(timeout: .now()) != .success {
            precondition(Date() < deadline)
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        panel.stopButton.performClick(nil)
        precondition(slow.scope == nil && !panel.stopButton.isEnabled)
        resume.signal()
        precondition(returned.wait(timeout: .now() + 3) == .success)
        RunLoop.main.run(until: Date().addingTimeInterval(0.1))
        precondition(slow.attachmentMissing == nil && panel.status.stringValue == "관찰 중지됨")

        let switched = DispatchSemaphore(value: 0)
        let pinned = TextEdit.draft(scope: selected, document: { "file:///synthetic/pinned.rtf" },
                                    formatCommands: { ["Make Plain Text"] }, current: {
            if switched.wait(timeout: .now()) == .success {
                return DraftScope(window: "other", account: selected.account, input: selected.input)
            }
            return selected
        }, read: { _ in fatalError("Read after switching targets before confirmation") })!
        let pending = ObservationPanel(select: { ("Pinned A · 본문", pinned) })
        pending.startButton.performClick(nil)
        let until = Date().addingTimeInterval(3)
        while !pending.confirmButton.isEnabled {
            precondition(Date() < until)
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        switched.signal()
        pending.confirmButton.performClick(nil)
        while pending.stopButton.isEnabled {
            precondition(Date() < until)
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        precondition(pinned.scope == nil && pinned.attachmentMissing == nil)
        FileHandle.standardOutput.write(try JSONEncoder().encode(observer.desktop))
    }
}
