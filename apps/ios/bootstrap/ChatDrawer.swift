import SwiftUI

/// Read only at touch-down. Measuring the switch or a growing composer must
/// not invalidate the rest of the screen.
@MainActor
final class ChatDragRegions {
    var settings = CGRect.null
    var dockHeight: CGFloat = 0
    var transcript = CGRect.null
    var rowsOrigin = CGPoint.zero
    var bubbles: [ChatMessage.ID: CGRect] = [:]
    let swipe = ChatSwipe()

    func assistant(at point: CGPoint) -> ChatMessage.ID? {
        let local = CGPoint(x: point.x - rowsOrigin.x, y: point.y - rowsOrigin.y)
        return bubbles.first { $0.value.contains(local) }?.key
    }
}

/// Keep the transcript and its players mounted while the whole chat slides.
struct ChatDrawer<Menu: View, Chat: View>: View {
    @Binding var isOpen: Bool
    let regions: ChatDragRegions
    var locked = false
    let dismissKeyboard: () -> Void
    let reply: ((ChatMessage.ID) -> Void)?
    @ViewBuilder let menu: Menu
    @ViewBuilder let chat: Chat
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var progress: CGFloat = 0
    @State private var visibleProgress: CGFloat = 0
    @State private var drag: Drag = .idle
    @GestureState private var touching = false

    private enum Drag {
        case idle, ignored, tracking(CGFloat), times, reply(ChatMessage.ID)
    }

    var body: some View {
        GeometryReader { screen in
            let motion = ChatDrawerMotion(availableWidth: screen.size.width)
            ZStack(alignment: .leading) {
                Color.black.ignoresSafeArea()
                menu
                    .frame(width: motion.width)
                    .scaleEffect(reduceMotion ? 1 : 0.97 + 0.03 * progress)
                    .opacity(min(1, max(0, (progress - 0.05) / 0.60)))
                    .allowsHitTesting(isOpen)
                    .accessibilityElement(children: .contain)
                    .accessibilityHidden(!isOpen)
                    .accessibilityAction(.escape) { isOpen = false }
                chat
                    .accessibilityElement(children: .contain)
                    .accessibilityHidden(isOpen)
                    .overlay {
                        Color.black.opacity(0.4 * progress).allowsHitTesting(false)
                        if isOpen {
                            Color.clear
                                .contentShape(Rectangle())
                                .onTapGesture { isOpen = false }
                                .accessibilityHidden(true)
                        }
                    }
                    // Clip once, including the status bar background. Dragging
                    // translates the same rounded card at every position.
                    .compositingGroup()
                    .clipShape(RoundedRectangle(cornerRadius: ChatDrawerMotion.cornerRadius, style: .continuous))
                    .onGeometryChange(for: CGFloat.self) { proxy in
                        proxy.frame(in: .named("chat.drawer")).minX / motion.width
                    } action: { visibleProgress = $0 }
                    .offset(x: progress * motion.width)
            }
            .coordinateSpace(name: "chat.drawer")
            .simultaneousGesture(pan(motion, height: screen.size.height))
            .onChange(of: touching) { _, active in
                guard !active else { return }
                // A system interruption can cancel a drag without calling onEnded.
                switch drag {
                case .tracking: settle(open: isOpen, velocity: 0, motion: motion)
                case .times, .reply: regions.swipe.reset(reduceMotion: reduceMotion)
                default: break
                }
                drag = .idle
            }
            .onChange(of: isOpen) { _, open in
                guard progress != (open ? 1 : 0) else { return }
                if open { dismissKeyboard() }
                settle(open: open, velocity: 0, motion: motion)
            }
        }
    }

    private func pan(_ motion: ChatDrawerMotion, height: CGFloat) -> some Gesture {
        DragGesture(minimumDistance: 10, coordinateSpace: .named("chat.drawer"))
            .updating($touching) { _, active, _ in active = true }
            .onChanged { value in
                if case .idle = drag {
                    // Decide once. A vertical scroll that later bends sideways
                    // must keep scrolling, and the composer owns text selection.
                    let reserved = isOpen ? regions.settings.contains(value.startLocation)
                                          : value.startLocation.y >= height - regions.dockHeight
                    guard !locked, !reserved, abs(value.translation.width) > abs(value.translation.height) else {
                        drag = .ignored
                        return
                    }
                    let inChat = !isOpen && visibleProgress <= 0.001 && regions.transcript.contains(value.startLocation)
                    if inChat, value.translation.width < 0 {
                        drag = .times
                    } else if inChat, let id = regions.assistant(at: value.startLocation) {
                        guard reply != nil else {
                            drag = .ignored
                            return
                        }
                        drag = .reply(id)
                        regions.swipe.target = id
                    } else if motion.accepts(value.translation, from: visibleProgress) {
                        drag = .tracking(visibleProgress)
                        if !isOpen { dismissKeyboard() }
                    } else {
                        drag = .ignored
                    }
                }
                let dx = value.translation.width
                switch drag {
                case .times: regions.swipe.times = ChatSwipeMotion.timeOffset(dx)
                case .reply: regions.swipe.distance = ChatSwipeMotion.replyOffset(dx)
                case .tracking(let start): progress = motion.progress(from: start, dx: dx)
                default: break
                }
            }
            .onEnded { value in
                defer { drag = .idle }
                switch drag {
                case .times, .reply:
                    regions.swipe.reset(reduceMotion: reduceMotion)
                    if case .reply(let id) = drag, value.translation.width >= ChatSwipeMotion.replyThreshold {
                        reply?(id)
                    }
                case .tracking(let start):
                    let end = motion.progress(from: start, dx: value.translation.width)
                    let velocity = value.velocity.width
                    let open = motion.shouldOpen(at: end, velocity: velocity)
                    settle(open: open, velocity: velocity, motion: motion)
                    isOpen = open
                default: break
                }
            }
    }

    private func settle(open: Bool, velocity: CGFloat, motion: ChatDrawerMotion) {
        let target: CGFloat = open ? 1 : 0
        let remaining = (target - progress) * motion.width
        guard !reduceMotion, abs(remaining) >= 0.5 else {
            progress = target
            return
        }
        let speed = min(29.9, max(0, velocity / remaining))
        withAnimation(.interpolatingSpring(duration: 0.21, bounce: 0, initialVelocity: speed)) {
            progress = target
        }
    }
}

struct ChatSettings: View {
    @Binding var assistantBubbles: Bool
    @Binding var pinkGradient: Bool
    @Binding var bubbleStyle: ChatBubbleStyle
    @Binding var summaryStyle: ChatSummaryStyle
    let regions: ChatDragRegions
    let customize: () -> Void
    let logout: () -> Void
    @State private var confirmingLogout = false
    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        GeometryReader { panel in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Text("Hearts")
                        .font(.system(.title, design: .rounded, weight: .bold))
                        .accessibilityAddTraits(.isHeader)
                        .frame(minHeight: 44)
                        .padding(.top, 8)
                        .padding(.bottom, 18)

                    Button(action: customize) {
                        HStack(spacing: 12) {
                            Image(systemName: "person.crop.circle").frame(width: 24)
                            Text("캐릭터 꾸미기").fontWeight(.semibold)
                            Spacer(minLength: 4)
                            Image(systemName: "chevron.right").font(.subheadline.bold())
                                .foregroundStyle(.secondary)
                        }
                        .frame(minHeight: 46)
                        .contentShape(Rectangle())
                    }
                    .accessibilityIdentifier("drawer.character")
                    Divider().padding(.vertical, 14)

                    HStack {
                        Text("상단 요약")
                        Spacer()
                        Text("예시").font(.caption)
                    }
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(.secondary)
                    .accessibilityAddTraits(.isHeader)
                    .padding(.bottom, 5)

                    ForEach(ChatSummaryStyle.allCases) { style in
                        Button { summaryStyle = style } label: {
                            HStack(spacing: 12) {
                                Image(systemName: style.symbol).frame(width: 24)
                                Text(style.title)
                                Spacer(minLength: 4)
                                if style == summaryStyle {
                                    Image(systemName: "checkmark")
                                        .font(.system(size: 15, weight: .semibold))
                                }
                            }
                            .frame(minHeight: 44)
                            .contentShape(Rectangle())
                        }
                        .accessibilityLabel(style.title)
                        .accessibilityAddTraits(style == summaryStyle ? .isSelected : [])
                        .accessibilityIdentifier("drawer.summary.\(style.rawValue)")
                    }
                    Divider().padding(.vertical, 12)

                    VStack(spacing: 0) {
                        Toggle(isOn: $assistantBubbles) {
                            Label("에이전트 말풍선", systemImage: "bubble.left")
                        }
                        .padding(.vertical, 12)
                        .accessibilityIdentifier("drawer.assistantBubbles")

                        Toggle(isOn: $pinkGradient) {
                            Label("핑크 그라데이션", systemImage: "circle.lefthalf.filled")
                        }
                        .padding(.vertical, 12)
                        .accessibilityIdentifier("drawer.pinkGradient")
                    }
                    .tint(Color(red: 0.84, green: 0.51, blue: 0.56))
                    .onGeometryChange(for: CGRect.self) { control in
                        control.frame(in: .named("chat.drawer"))
                    } action: { regions.settings = $0 }

                    Text("말풍선 색상")
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(.secondary)
                        .accessibilityAddTraits(.isHeader)
                        .padding(.top, 17)
                        .padding(.bottom, 8)

                    ForEach(ChatBubbleStyle.allCases) { style in
                        Button { bubbleStyle = style } label: {
                            HStack(spacing: 12) {
                                HStack(spacing: -4) {
                                    Circle().fill(style.incoming)
                                    Circle().fill(style.outgoing(contrast: contrast))
                                        .overlay(Circle().stroke(.black, lineWidth: 1.5))
                                }
                                .frame(width: 34, height: 19)
                                Text(style.title)
                                Spacer(minLength: 4)
                                if style == bubbleStyle {
                                    Image(systemName: "checkmark")
                                        .font(.system(size: 15, weight: .semibold))
                                }
                            }
                            .frame(minHeight: 48)
                            .contentShape(Rectangle())
                        }
                        .accessibilityLabel(style.title)
                        .accessibilityAddTraits(style == bubbleStyle ? .isSelected : [])
                        .accessibilityIdentifier("drawer.style.\(style.rawValue)")
                    }

                    Spacer(minLength: 40)
                    Divider().padding(.bottom, 12)
                    Button { confirmingLogout = true } label: {
                        Label("로그아웃", systemImage: "rectangle.portrait.and.arrow.right")
                            .foregroundStyle(.secondary)
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("drawer.logout")
                    .confirmationDialog("로그아웃할까요?", isPresented: $confirmingLogout, titleVisibility: .visible) {
                        Button("로그아웃", role: .destructive, action: logout)
                        Button("취소", role: .cancel) {}
                    }
                    .padding(.bottom, 16)
                }
                .padding(.horizontal, 22)
                .frame(minHeight: panel.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .buttonStyle(.plain)
        .foregroundStyle(.white)
        .environment(\.colorScheme, .dark)
    }
}
