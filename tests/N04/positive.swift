import AppKit

@main
struct Positive {
    @MainActor static func main() throws {
        let selected = DraftScope(window: "selected", account: "demo-personal", input: "draft")
        let view = NSTextView()
        view.string = "Synthetic deadline notice"
        var reads: [DraftScope] = []
        let observer = DraftObserver(current: { selected }, read: { scope in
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
        FileHandle.standardOutput.write(payload)
    }
}
