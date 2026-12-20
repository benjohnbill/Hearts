import AppKit
import ApplicationServices

@main
struct Positive {
    @MainActor static func main() throws {
        _ = NSApplication.shared
        let selected = DraftScope(window: "selected", account: "demo-personal", input: "draft")
        let view = NSTextView()
        view.string = "Synthetic deadline notice"
        var reads: [DraftScope] = []
        let observer = DraftObserver(destination: .control, current: { selected }, read: { scope in
            reads.append(scope)
            return scope == selected ? view.textStorage : nil
        })
        observer.start()
        precondition(observer.scope == selected && observer.attachmentMissing == true)
        let payload = try JSONEncoder().encode(observer.desktop)
        let file = FileWrapper(regularFileWithContents: Data([1, 2]))
        file.preferredFilename = "synthetic.txt"
        view.textStorage!.append(NSAttributedString(attachment: NSTextAttachment(fileWrapper: file)))
        observer.refresh()
        precondition(observer.attachmentMissing == false && observer.scope == selected)
        precondition(reads == [selected, selected])
        let axAttachment = NSAttributedString.Key(kAXAttachmentTextAttribute.takeUnretainedValue() as String)
        let attached = NSAttributedString(string: "\u{fffc}", attributes: [axAttachment: AXUIElementCreateApplication(getpid())])
        let richText = DraftObserver(current: { selected }, read: { _ in attached })
        richText.start()
        precondition(richText.attachmentMissing == false)
        let bodyRead = DispatchSemaphore(value: 0)
        let local = DraftObserver(current: { selected }, read: { _ in
            bodyRead.signal()
            return NSAttributedString(string: "Deadline")
        })
        let panel = ObservationPanel(select: { ("Draft A · 본문", local) })
        panel.startButton.performClick(nil)
        let deadline = Date().addingTimeInterval(3)
        while !panel.status.stringValue.contains("Draft A · 본문") {
            precondition(Date() < deadline)
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        if bodyRead.wait(timeout: .now() + 0.1) == .success {
            print("Discovery read the draft before confirmation")
            exit(1)
        }
        precondition(panel.confirmButton.isEnabled && local.scope == nil)
        panel.confirmButton.performClick(nil)
        while !panel.status.stringValue.contains("첨부 파일이 없어요") {
            precondition(Date() < deadline)
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
        precondition(local.attachmentMissing == true && local.desktop == nil)
        precondition(panel.status.stringValue.contains("첨부 파일이 없어요"))
        precondition(panel.status.stringValue.contains("Draft A") && panel.stopButton.isEnabled)
        panel.stopButton.performClick(nil)
        local.refresh()
        precondition(local.scope == nil && local.attachmentMissing == nil)
        precondition(!panel.status.stringValue.contains("Draft A") && !panel.stopButton.isEnabled)
        FileHandle.standardOutput.write(payload)
    }
}
