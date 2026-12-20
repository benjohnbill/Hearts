import AppKit

@MainActor
final class ObservationPanel: NSPanel {
    let status = NSTextField(wrappingLabelWithString: "관찰 중지됨")
    let startButton = NSButton(title: "이 초안의 필수 첨부 확인 시작", target: nil, action: nil)
    let stopButton = NSButton(title: "관찰 중지", target: nil, action: nil)
    private let select: () -> (String, DraftObserver)?
    private var selection: (String, DraftObserver)?
    private var timer: Timer?

    init(select: @escaping () -> (String, DraftObserver)?) {
        self.select = select
        super.init(contentRect: NSRect(x: 0, y: 0, width: 440, height: 200),
                   styleMask: [.titled, .closable, .nonactivatingPanel], backing: .buffered, defer: false)
        title = "Hearts · 이 Mac에서만 확인"
        isFloatingPanel = true
        hidesOnDeactivate = false
        isReleasedWhenClosed = false
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        let instructions = NSTextField(wrappingLabelWithString:
            "텍스트 편집기에서 저장한 RTF 또는 RTFD 초안의 본문을 선택하세요. 이 Mac에서 첨부 유무만 확인합니다. 파일 추가와 제출은 직접 해 주세요.")
        startButton.target = self
        startButton.action = #selector(start)
        stopButton.target = self
        stopButton.action = #selector(stop)
        stopButton.isEnabled = false
        stopButton.keyEquivalent = "\u{1b}"
        let buttons = NSStackView(views: [startButton, stopButton])
        let stack = NSStackView(views: [instructions, status, buttons])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 14
        stack.edgeInsets = NSEdgeInsets(top: 16, left: 16, bottom: 16, right: 16)
        instructions.preferredMaxLayoutWidth = 405
        status.preferredMaxLayoutWidth = 405
        contentView = stack
        center()
    }

    @objc private func start() {
        guard let chosen = select() else {
            status.stringValue = "관찰하지 않아요. 손쉬운 사용 권한과 선택한 RTF 또는 RTFD 문서를 확인하세요."
            return
        }
        selection = chosen
        startButton.isEnabled = false
        stopButton.isEnabled = true
        status.stringValue = "관찰 중 · \(chosen.0)"
        chosen.1.start()
        render()
        if selection != nil {
            let tick = Timer(timeInterval: 0.5, target: self, selector: #selector(updateDraft), userInfo: nil, repeats: true)
            RunLoop.main.add(tick, forMode: .common)
            timer = tick
        }
    }

    @objc func stop() {
        timer?.invalidate()
        timer = nil
        selection?.1.stop()
        selection = nil
        status.stringValue = "관찰 중지됨"
        stopButton.isEnabled = false
        startButton.isEnabled = true
    }

    @objc private func updateDraft() {
        selection?.1.refresh()
        render()
    }

    private func render() {
        guard let (name, observer) = selection, observer.scope != nil,
              let missing = observer.attachmentMissing else {
            stop()
            status.stringValue = "관찰 중지됨 · 첨부 여부를 확인할 수 없어요. 다시 선택해 주세요."
            return
        }
        status.stringValue = "관찰 중 · \(name)" + (missing ? "\n첨부 파일이 없어요." : "")
    }

    override func close() {
        stop()
        super.close()
    }
}
