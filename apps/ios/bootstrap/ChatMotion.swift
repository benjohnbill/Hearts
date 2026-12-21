import SwiftUI

enum ChatTyping {
    static let delay: Duration = .milliseconds(500)

    static func offset(dot: Int, elapsed: TimeInterval) -> CGFloat {
        let time = elapsed - Double(dot) * 0.12
        guard time > 0 else { return 0 }
        let phase = time.truncatingRemainder(dividingBy: 0.6)
        guard phase < 0.36 else { return 0 }
        return -3 * sin(.pi * phase / 0.36)
    }
}

struct ChatTypingIndicator: View {
    let bubble: ChatBubbleStyle?
    let paused: Bool
    @Environment(\.scenePhase) private var phase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var start = Date()

    var body: some View {
        let still = paused || reduceMotion || phase != .active
        TimelineView(.animation(paused: still)) { frame in
            let elapsed = still ? 0 : frame.date.timeIntervalSince(start)
            HStack(spacing: 3) {
                ForEach(0..<3, id: \.self) { dot in
                    Circle()
                        .fill(.black.opacity(bubble != nil ? 0.30 : 0.52))
                        .frame(width: 6, height: 6)
                        .offset(y: ChatTyping.offset(dot: dot, elapsed: elapsed))
                }
            }
        }
        .frame(width: 48, height: 36)
        .background(bubble?.incoming ?? .clear, in: Capsule())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Hearts가 답변하는 중")
        .accessibilityIdentifier("chat.typing")
    }
}

extension AnyTransition {
    static func chatArrival(sent: Bool) -> AnyTransition {
        // The list owns vertical movement. Only the new row slides sideways.
        .asymmetric(insertion: .offset(x: sent ? 26 : -18).combined(with: .opacity)
                        .animation(.timingCurve(0.2, 0.7, 0.3, 1, duration: 0.245).delay(0.065)),
                    removal: .opacity)
    }
}

/// SwiftUI already lays the panel out against the docked keyboard. Remember
/// its raised position so interactive dismissal can retrace the same path.
struct ChatKeyboardTravel {
    private var restingInset: CGFloat = 0
    private var raisedInset: CGFloat = 0

    mutating func observe(_ inset: CGFloat) {
        if inset <= 44 {
            restingInset = inset
            raisedInset = 0
        } else if inset > raisedInset {
            raisedInset = inset
        }
    }

    func progress(at inset: CGFloat) -> CGFloat {
        guard inset > 44 else { return 0 } // Home indicator or hardware keyboard.
        return (inset - restingInset) / (max(inset, raisedInset) - restingInset)
    }
}

/// Hearts-02, on a 402 pt screen: x = 4, width = 133 → 138, footroom = 18 → 0.
/// The panel itself hides the lower body. Layout owns both size and position.
struct ChatCharacterLayout {
    let column: CGFloat
    let leading: CGFloat
    let width: CGFloat
    let offset: CGFloat

    static func portraitWidth(in viewportWidth: CGFloat) -> CGFloat {
        min(viewportWidth * 0.98, 490)
    }

    /// Keep the eyes and mouth above the caption as the keyboard travels.
    static func portrait(in viewport: CGSize) -> CGRect {
        let width = max(0, min(portraitWidth(in: viewport.width), viewport.height * 0.67))
        return CGRect(x: (viewport.width - width) / 2, y: max(0, (viewport.height * 0.65 - width) * 0.35),
                      width: width, height: width * 2)
    }

    func frame(in viewport: CGSize, editing: Bool) -> CGRect {
        if editing {
            let w = max(0, min(viewport.width * 0.74, viewport.height * 0.46, 296))
            return CGRect(x: (viewport.width - w) * 0.5, y: (viewport.height - w * 2) * 0.45,
                          width: w, height: w * 2)
        }
        return CGRect(x: leading, y: viewport.height - 2 * width + offset, width: width, height: width * 2)
    }

    init(viewport: CGSize, largeText: Bool, keyboardProgress: CGFloat) {
        column = min(140, viewport.width * (largeText ? 0.20 : 136 / 402))
        let unit = column / 136
        leading = 4 * unit
        let height = max(0, viewport.height)
        let footroom = min(height * 0.06, 18 * unit) * (1 - keyboardProgress)
        let crop = 0.77 * keyboardProgress
        width = min((133 + 5 * keyboardProgress) * unit, (height - footroom) / (2 - crop))
        offset = width * crop - footroom
    }
}

/// The widget and the fade own space above the scroll viewport, even for an
/// empty conversation. Never derive their sizes from the message count.
struct ChatTranscriptLayout {
    let summaryHeight: CGFloat
    let compactSummary: Bool
    let summaryInHeader: Bool
    let fadeHeight: CGFloat
    let scrollHeight: CGFloat
    let character: ChatCharacterLayout
    enum EntryBadge { case hint, waveform }
    let entryBadge: EntryBadge?

    /// Aim at the visible part of the outgoing bubble, including when the
    /// keyboard crops the character. The eyes sit 29% down the full model.
    func readingDirection(from frame: CGRect, to bubble: CGRect?) -> SIMD2<Float> {
        guard frame.width > 0 else { return .zero }
        guard let bubble else { return [0.93, 0.8] } // Before the first layout pass.
        // TranscriptEdge adds the top fade outside the scroll frame.
        let clip = CGRect(x: bubble.minX, y: summaryHeight, width: bubble.width, height: fadeHeight + scrollHeight)
        let visible = bubble.intersection(clip)
        guard !visible.isEmpty else { return .zero }
        let dx = (visible.midX - frame.midX) / frame.width
        let dy = (visible.midY - (frame.minY + 0.29 * frame.height)) / frame.width
        return SIMD2(Float(min(1, max(-1, dx))), Float(min(1, max(-1, dy))))
    }

    init(viewport: CGSize, showsSummary: Bool, largeText: Bool, keyboardProgress: CGFloat,
         bottomInset: CGFloat, wantsTalkHint: Bool = false) {
        let actor = ChatCharacterLayout(viewport: viewport, largeText: largeText, keyboardProgress: keyboardProgress)
        let clearance = actor.frame(in: viewport, editing: false).minY
        summaryInHeader = showsSummary && viewport.height < 160
        // During interactive dismissal, interpolate the reserved space rather
        // than jumping from one row to the full widget at a height threshold.
        let expansion = max(0, min(1 - keyboardProgress, (clearance - 180) / 70, (viewport.height - 410) / 70))
        let expandedHeight = min(300, max(250, clearance))
        summaryHeight = showsSummary && !summaryInHeader ? 52 + expansion * (expandedHeight - 52) : 0
        compactSummary = showsSummary && summaryHeight < 240

        let remaining = max(0, viewport.height - summaryHeight)
        let available = max(0, remaining - bottomInset)
        fadeHeight = min(48, available * 0.2)
        scrollHeight = available - fadeHeight
        // A short phone can fit the tip by reducing only the character's height
        // budget. Don't displace messages, the pinned summary or the keyboard.
        let tipSpace: CGFloat = 56
        let canFit = wantsTalkHint && actor.column >= 60 && remaining >= 190
        let reserved = canFit ? tipSpace * (1 - keyboardProgress) : 0
        character = clearance < summaryHeight + reserved
            ? ChatCharacterLayout(viewport: CGSize(width: viewport.width, height: remaining - reserved),
                                  largeText: largeText, keyboardProgress: keyboardProgress)
            : actor
        if wantsTalkHint {
            // Temporarily hide the tip while typing. Only opening the
            // conversation should switch it to the persistent waveform.
            entryBadge = canFit && keyboardProgress < 0.05 ? .hint : nil
        } else {
            entryBadge = .waveform
        }
    }
}

/// Follow the finger up to the reply threshold, then apply resistance.
/// Selection depends on the distance at release, never the peak distance.
enum ChatSwipeMotion {
    static let timeWidth: CGFloat = 76
    static let replyThreshold: CGFloat = 40
    static let settle = Animation.timingCurve(0.2, 0, 0, 1, duration: 0.3)

    static func timeOffset(_ dx: CGFloat) -> CGFloat {
        let stretch = timeWidth * 1.15
        return stretch * expm1(min(0, dx) / stretch)
    }

    static func replyOffset(_ dx: CGFloat) -> CGFloat {
        let distance = max(0, dx)
        guard distance > replyThreshold else { return distance }
        return replyThreshold - 60 * expm1(-(distance - replyThreshold) / 120)
    }
}

@MainActor @Observable
final class ChatSwipe {
    var times: CGFloat = 0
    var target: ChatMessage.ID?
    var distance: CGFloat = 0

    func reset(reduceMotion: Bool) {
        withAnimation(reduceMotion ? nil : ChatSwipeMotion.settle) {
            times = 0
            distance = 0
            target = nil
        }
    }
}

struct ChatDrawerMotion {
    static let cornerRadius: CGFloat = 52
    let width: CGFloat

    init(availableWidth: CGFloat) {
        width = min(328, max(1, availableWidth - 78))
    }

    func accepts(_ delta: CGSize, from start: CGFloat) -> Bool {
        guard abs(delta.width) >= abs(delta.height) else { return false }
        return delta.width > 0 ? start < 1 : start > 0
    }

    func progress(from start: CGFloat, dx: CGFloat) -> CGFloat {
        min(1, max(0, start + dx / width))
    }

    func shouldOpen(at progress: CGFloat, velocity: CGFloat) -> Bool {
        progress + 0.499 * velocity / width >= 0.5
    }
}

/// Only publish a change when the reader crosses a threshold, not every pixel.
struct ChatFollow {
    enum Distance: Equatable {
        case bottom, margin, reading, distant

        init(points: CGFloat) {
            if points <= 4 { self = .bottom }
            else if points <= 16 { self = .margin }
            else if points <= 54 { self = .reading }
            else { self = .distant }
        }
    }

    private(set) var reading = false
    private(set) var showLatest = false
    var interacting = false

    mutating func observe(_ distance: Distance) {
        showLatest = distance == .distant
        switch distance {
        case .bottom: reading = false
        case .reading, .distant:
            // A new row or a keyboard resize can increase the distance, too.
            if interacting { reading = true }
        case .margin: break
        }
    }

    func shouldFollow(_ author: ChatMessage.Author) -> Bool {
        !interacting && (author == .user || !reading)
    }
}
