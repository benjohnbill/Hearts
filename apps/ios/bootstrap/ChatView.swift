import SwiftUI

private enum ChatMode { case home, conversation, editor }

struct ChatView: View {
    let session: HeartsSession
    @State private var keyboard = ChatKeyboardTravel()
    @AppStorage("chat.assistantBubbles") private var assistantBubbles = true
    @AppStorage("chat.bubbleStyle") private var bubbleStyle = ChatBubbleStyle.graphite
    @AppStorage("chat.pinkGradient") private var pinkGradient = false
    @AppStorage("chat.summaryStyle") private var summaryStyle = ChatSummaryStyle.focus
    @FocusState private var composing: Bool
    @State private var menuOpen = false
    @State private var dragRegions = ChatDragRegions()
    @State private var composerHeight: CGFloat = 44
    @AppStorage("chat.character.v1") private var savedCharacter = Data()
    @State private var draft = CharacterLook()
    @State private var mode = ChatMode.home
    @AppStorage("chat.character.openedConversation") private var openedConversation = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var editing: Bool { mode == .editor }
    private var characterMotion: Animation? {
        reduceMotion ? nil : .timingCurve(0.25, 0.75, 0.25, 1, duration: 0.45)
    }

    var body: some View {
        GeometryReader { screen in
            let insets = screen.safeAreaInsets
            let progress = keyboard.progress(at: insets.bottom)
            // The card owns the full screen. Only its contents avoid the sensors
            // and home indicator. iOS still manages the keyboard safe area.
            ChatDrawer(isOpen: $menuOpen, regions: dragRegions, locked: mode != .home,
                       dismissKeyboard: { composing = false }, reply: replyAction) {
                ChatSettings(assistantBubbles: $assistantBubbles,
                             pinkGradient: $pinkGradient, bubbleStyle: $bubbleStyle,
                             summaryStyle: $summaryStyle, regions: dragRegions,
                             customize: customize, logout: logout)
                    .padding(.top, insets.top)
                    .padding(.leading, insets.leading)
                    .padding(.bottom, min(34, insets.bottom) * (1 - progress))
            } chat: {
                chat(insets: insets, keyboardProgress: progress)
                    .environment(\.colorScheme, .light)
            }
            .ignoresSafeArea(editing ? .all : .container)
            .onChange(of: session.member?.id) { _, _ in
                mode = .home
                menuOpen = false
                dragRegions.swipe.reset(reduceMotion: true)
            }
            .onChange(of: insets.bottom, initial: true) { _, inset in
                keyboard.observe(inset)
            }
        }
        .preferredColorScheme(menuOpen ? .dark : .light)
    }

    private var replyAction: ((ChatMessage.ID) -> Void)? {
        guard session.canReply, mode == .home, !menuOpen else { return nil }
        return { id in
            if session.selectReply(id) { composing = true }
        }
    }

    private func customize() {
        guard mode == .home else { return }
        composing = false
        menuOpen = false
        draft = CharacterLook(saved: savedCharacter)
        withAnimation(characterMotion) { mode = .editor }
    }

    private func finish(save: Bool) {
        if save { savedCharacter = draft.saved }
        withAnimation(characterMotion) { mode = .home }
    }

    private func talk() {
        guard mode == .home, !menuOpen else { return }
        composing = false
        // Give the invitation a moment to fold before the face moves past it.
        withAnimation(characterMotion?.delay(0.08)) {
            mode = .conversation
            openedConversation = true
        }
    }

    private func closeConversation() {
        composing = false
        withAnimation(characterMotion) { mode = .home }
    }

    private func chat(insets: EdgeInsets, keyboardProgress: CGFloat) -> some View {
        let homeIndicator = min(13, insets.bottom) * (1 - keyboardProgress)
        let gap = Composer.spacing
        let replyHeight: CGFloat = session.replyTo == nil ? 0 : ReplyPreview.height
        let dockHeight = composerHeight + replyHeight + 2 * gap + homeIndicator
        let toolsHeight: CGFloat = 208
        let toolsInset = max(12, min(34, insets.bottom))
        let editorHeight = toolsHeight + toolsInset
        let reserved = editing ? editorHeight : dockHeight
        let radius = ChatDrawerMotion.cornerRadius
        let panel = UnevenRoundedRectangle(bottomLeadingRadius: radius, bottomTrailingRadius: radius,
                                           style: .continuous)
        // The canvas stays the same size. The card edge, character transform
        // and tools all animate to their endpoints in one transaction.
        return ZStack(alignment: .bottom) {
            VStack(spacing: 0) {
                ZStack {
                    if editing {
                        editorHeader.transition(.opacity)
                    } else if mode == .conversation {
                        conversationHeader.transition(.opacity)
                    } else {
                        header.transition(.opacity)
                    }
                }
                Transcript(messages: session.messages, regions: dragRegions, reply: replyAction,
                           insertedID: session.insertedMessageID,
                           waiting: session.isSending, showingError: session.errorMessage != nil, paused: menuOpen,
                           assistantBubbles: assistantBubbles, bubbleStyle: bubbleStyle,
                           summaryStyle: summaryStyle, keyboardProgress: keyboardProgress,
                           look: editing ? draft : CharacterLook(saved: savedCharacter),
                           mode: mode, wantsTalkHint: !openedConversation, talk: talk, customize: customize,
                           dockHeight: dockHeight, editorHeight: editorHeight,
                           bottomInset: gap, dismissKeyboard: { composing = false })
                    .frame(maxWidth: 640)
                    .frame(maxWidth: .infinity)
            }
            .padding(.top, insets.top)
            .padding(.leading, insets.leading)
            .padding(.trailing, insets.trailing)
            .background { SoftEdge(pinkGradient: pinkGradient).padding(.bottom, reserved) }
            .mask { panel.padding(.bottom, reserved) }

            ComposerDock(session: session, composing: $composing, replyHeight: replyHeight)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: 616)
                // The preview and panel edge must start moving together. Only
                // the multiline field and errors need to be measured.
                .onGeometryChange(for: CGFloat.self) { $0.size.height - replyHeight } action: { composerHeight = $0 }
                .padding(.leading, insets.leading + gap)
                .padding(.trailing, insets.trailing + gap)
                .padding(.top, gap)
                .padding(.bottom, gap + homeIndicator)
                .frame(maxWidth: .infinity)
                .background {
                    Color.black.contentShape(Rectangle())
                        .onTapGesture { if !session.isBusy { composing = true } }
                        .accessibilityHidden(true)
                }
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { dragRegions.dockHeight = $0 }
                .opacity(editing ? 0 : 1)
                .allowsHitTesting(!editing)
                .accessibilityHidden(editing)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.12).delay(editing ? 0 : 0.2), value: editing)
        }
        .overlay(alignment: .bottom) {
            CharacterTools(look: $draft)
                .frame(height: toolsHeight)
                .padding(.bottom, toolsInset)
                .padding(.leading, insets.leading)
                .padding(.trailing, insets.trailing)
                .offset(y: editing ? 0 : editorHeight)
                .allowsHitTesting(editing)
                .accessibilityHidden(!editing)
        }
        .animation(reduceMotion ? nil : .timingCurve(0.2, 0, 0, 1, duration: 0.28), value: session.replyTo?.id)
        .foregroundStyle(Color.ink)
        .tint(.ink)
        .background(Color.black)
        .alert("로그아웃을 확인할 수 없어요", isPresented: Binding(
            get: { session.logoutFailure != nil },
            set: { if !$0 { session.logoutFailure = nil } }
        )) {
            Button("취소", role: .cancel) {}
            Button("다시 시도") { Task { await session.logout() } }
        } message: {
            Text(session.logoutFailure ?? "")
        }
    }

    private var conversationHeader: some View {
        Text("Hearts")
            .font(.headline)
            .frame(maxWidth: .infinity, minHeight: 44)
            .overlay(alignment: .leading) {
                Button(action: closeConversation) {
                    Image(systemName: "chevron.down")
                        .font(.system(size: 17, weight: .semibold))
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .accessibilityLabel("대화 접기")
                .accessibilityIdentifier("character.close")
                .padding(.leading, 10)
            }
            .accessibilityAction(.escape, closeConversation)
    }

    private var editorHeader: some View {
        HStack {
            Button { finish(save: false) } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 17, weight: .semibold))
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel("꾸미기 취소")
            .accessibilityIdentifier("character.cancel")
            Spacer()
            Button { finish(save: true) } label: {
                Text("완료")
                    .font(.callout.bold())
                    .foregroundStyle(.white)
                    .padding(.horizontal, 17)
                    .frame(height: 36)
                    .background(Color.ink, in: Capsule())
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityIdentifier("character.save")
        }
        .buttonStyle(.plain)
        .padding(.leading, 10)
        .padding(.trailing, 18)
        .accessibilityAction(.escape) { finish(save: false) }
    }

    private var header: some View {
        HStack {
            Button { menuOpen = true } label: {
                Image(systemName: "line.3.horizontal")
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel("메뉴")
            .accessibilityIdentifier("chat.menu")
            Spacer()
        }
        .buttonStyle(.plain)
        .font(.system(size: 16, weight: .medium))
        .foregroundStyle(Color.mutedInk)
        .padding(.horizontal, 10)
    }

    private func logout() {
        composing = false
        menuOpen = false
        Task { await session.logout() }
    }
}

private struct ComposerDock: View {
    let session: HeartsSession
    let composing: FocusState<Bool>.Binding
    let replyHeight: CGFloat

    var body: some View {
        VStack(spacing: 8) {
            if let error = session.errorMessage {
                Text(error)
                    .font(.subheadline)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 8)
                    .background(.white.opacity(0.9), in: RoundedRectangle(cornerRadius: 16))
            }

            Composer(session: session, composing: composing, replyHeight: replyHeight)
        }
    }
}

private struct Composer: View {
    static let spacing: CGFloat = 8
    let session: HeartsSession
    let composing: FocusState<Bool>.Binding
    let replyHeight: CGFloat
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var showPaste = false

    private var placeholder: String {
        typeSize.isAccessibilitySize ? "메시지" : "Hearts에게 말해보세요…"
    }

    var body: some View {
        HStack(alignment: .bottom, spacing: Self.spacing) {
            Button { showPaste = true } label: {
                Image(systemName: "plus")
                    .font(.system(size: 17, weight: .medium))
                    .foregroundStyle(Color.ink)
                    .frame(width: 44, height: 44)
            }
            .background(.white, in: Circle())
            .accessibilityLabel("텍스트 추가")
            .accessibilityIdentifier("chat.add")
            .disabled(session.isSending)
            .popover(isPresented: $showPaste, arrowEdge: .bottom) {
                PasteButton(payloadType: String.self) { strings in
                    guard !session.isSending else { return }
                    session.draft += strings.joined(separator: "\n")
                    showPaste = false
                    composing.wrappedValue = true
                }
                .buttonStyle(.bordered)
                .padding(12)
                .presentationCompactAdaptation(.popover)
            }

            HStack(alignment: .bottom, spacing: 0) {
                TextField("메시지 입력", text: Binding(get: { session.draft }, set: editDraft),
                          prompt: Text(placeholder).foregroundStyle(Color.mutedInk), axis: .vertical)
                    .textFieldStyle(.plain)
                    .modifier(ChatPrivacy(placeholder: Text(session.draft.isEmpty ? placeholder : session.draft)))
                    .font(.callout)
                    .lineLimit(1...(typeSize.isAccessibilitySize ? 3 : 5))
                    .padding(.vertical, 10)
                    .padding(.leading, 16)
                    .frame(minHeight: 44)
                    .focused(composing)
                    .submitLabel(.send)
                    .onSubmit(submit)
                    .accessibilityIdentifier("chat.input")
                    .contentShape(Rectangle())

                sendButton
            }
            .padding(.top, replyHeight)
            .overlay(alignment: .top) {
                // Keep the preview in the field's coordinate space even when
                // the system starts lifting the keyboard on the same frame.
                ZStack {
                    if let quote = session.replyTo {
                        ReplyPreview(text: quote.text, cancel: session.cancelReply)
                            .transition(.identity)
                    }
                }
                .animation(reduceMotion ? nil : .easeOut(duration: 0.14).delay(0.20)) {
                    $0.opacity(replyHeight > 0 ? 1 : 0)
                }
                .frame(height: replyHeight, alignment: .bottom)
                .clipped()
            }
            .background(.white, in: RoundedRectangle(cornerRadius: 22, style: .circular))
        }
        .buttonStyle(.plain)
        .foregroundStyle(Color.ink)
        .disabled(session.isBusy)
    }

    private var sendButton: some View {
        let enabled = session.canSend
        return Button(action: submit) {
            Image(systemName: "arrow.up")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(.white)
                .frame(width: 32, height: 32)
                .background(Color.ink.opacity(enabled ? 1 : 0.62), in: Circle())
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
                .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: enabled)
        }
        .accessibilityLabel("보내기")
        .accessibilityIdentifier("chat.send")
        .disabled(!enabled)
    }

    private func submit() {
        session.send()
    }

    private func editDraft(_ update: String) {
        guard !session.isSending else { return }
        // A newline from the Return key submits, but pasted paragraphs stay editable.
        if composing.wrappedValue, update == session.draft + "\n" {
            submit()
        } else {
            session.draft = update
        }
    }
}

private struct ReplyPreview: View {
    static let height: CGFloat = 56
    let text: String
    let cancel: () -> Void

    var body: some View {
        HStack(spacing: 9) {
            Capsule().fill(Color.mutedInk).frame(width: 3, height: 32)
            VStack(alignment: .leading, spacing: 2) {
                Label("Hearts", systemImage: "arrowshape.turn.up.left.fill")
                    .font(.caption.bold())
                let source = Text(text)
                source.modifier(ChatPrivacy(placeholder: source))
                    .font(.subheadline)
                    .foregroundStyle(Color.mutedInk)
                    .lineLimit(1)
                    .accessibilityIdentifier("chat.reply.preview")
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Button(action: cancel) {
                Image(systemName: "xmark.circle.fill")
                    .font(.system(size: 18))
                    .foregroundStyle(Color.mutedInk)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel("답장 취소")
            .accessibilityIdentifier("chat.reply.cancel")
        }
        .padding(.leading, 16)
        .frame(height: Self.height)
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .overlay(alignment: .bottom) { Divider().padding(.horizontal, 16) }
    }
}

private struct PendingBubble: PreferenceKey {
    static var defaultValue: Anchor<CGRect>? { nil }
    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        if let next = nextValue() { value = next }
    }
}

private struct Transcript: View {
    private enum Anchor { case bottom }

    let messages: [ChatMessage]
    var regions = ChatDragRegions()
    var reply: ((ChatMessage.ID) -> Void)?
    var insertedID: ChatMessage.ID?
    var waiting = false
    var showingError = false
    var paused = false
    var assistantBubbles = true
    var bubbleStyle = ChatBubbleStyle.graphite
    var summaryStyle: ChatSummaryStyle = .focus
    var keyboardProgress: CGFloat = 0
    var look = CharacterLook()
    var mode = ChatMode.home
    var wantsTalkHint = true
    var talk: () -> Void = {}
    var customize: () -> Void = {}
    var dockHeight: CGFloat = 0
    var editorHeight: CGFloat = 0
    var bottomInset: CGFloat = 0
    var dismissKeyboard: () -> Void = {}
    @State private var follow = ChatFollow()
    @State private var day = SampleDay()
    @State private var waitingID: ChatMessage.ID?
    @State private var settledAwayFromBottom = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize

    private var pendingID: ChatMessage.ID? { waiting ? insertedID : nil }

    private var showingDots: Bool { waitingID != nil && waitingID == pendingID }
    private var arrival: Animation? {
        reduceMotion ? nil : .timingCurve(0.22, 0.76, 0.28, 1, duration: 0.28)
    }

    var body: some View {
        ScrollViewReader { reader in
            GeometryReader { viewport in
                let chatSize = CGSize(width: viewport.size.width, height: max(0, viewport.size.height - dockHeight))
                let editorSize = CGSize(width: viewport.size.width, height: max(0, viewport.size.height - editorHeight))
                let layout = ChatTranscriptLayout(viewport: chatSize, showsSummary: summaryStyle != .off,
                                                  largeText: typeSize.isAccessibilitySize,
                                                  keyboardProgress: keyboardProgress, bottomInset: bottomInset,
                                                  wantsTalkHint: wantsTalkHint)
                let conversationInset = max(0, layout.character.column - 10)
                // Take the decision before the new row changes the measured distance.
                let shouldFollow = messages.last.map { follow.shouldFollow($0.author) } ?? false
                ScrollView {
                    // Measure the new row before applying bottom alignment. An
                    // estimated height can push existing bubbles down for a frame.
                    VStack(alignment: .leading, spacing: 0) {
                        if let first = messages.first {
                            let timestamp = Text(first.sentAt, format: .dateTime.month().day().weekday().hour().minute())
                            timestamp
                                .modifier(ChatPrivacy(placeholder: timestamp))
                                .font(.caption)
                                .foregroundStyle(Color.mutedInk)
                                .multilineTextAlignment(.center)
                                .frame(maxWidth: .infinity)
                                .padding(.leading, conversationInset)
                                .padding(.vertical, 11)
                        }
                        ForEach(messages) { message in
                            MessageRow(message: message, assistantBubbles: assistantBubbles, style: bubbleStyle,
                                       regions: regions, reply: reply, pending: message.id == pendingID)
                                .transition(message.id == insertedID && !reduceMotion
                                            ? .chatArrival(sent: message.author == .user) : .identity)
                                .padding(.leading, conversationInset)
                                .padding(.vertical, 11)
                        }
                        if showingDots {
                            ChatTypingIndicator(bubble: assistantBubbles ? bubbleStyle : nil, paused: paused || mode != .home)
                                .padding(.leading, conversationInset)
                                .padding(.vertical, 11)
                                .transition(reduceMotion ? .identity : .chatArrival(sent: false))
                                .zIndex(-1)
                        }
                        Color.clear.frame(height: 6).id(Anchor.bottom)
                    }
                    .coordinateSpace(name: "chat.rows")
                    .onGeometryChange(for: CGPoint.self) { $0.frame(in: .named("chat.drawer")).origin } action: {
                        regions.rowsOrigin = $0
                    }
                    .animation(insertedID == nil ? nil : arrival, value: insertedID)
                    .textSelection(.enabled)
                    .padding(.top, 5)
                    .frame(maxWidth: 600)
                    .padding(.horizontal, 20)
                    .frame(maxWidth: .infinity, minHeight: layout.scrollHeight, alignment: .bottom)
                    .modifier(LegacyScrollDistance(follow: $follow, height: layout.scrollHeight))
                }
                .coordinateSpace(name: "transcript")
                .scrollIndicators(.hidden)
                .modifier(TranscriptScrolling(follow: $follow))
                .scrollDismissesKeyboard(.interactively)
                .contentShape(Rectangle())
                .onTapGesture(perform: dismissKeyboard)
                .frame(height: layout.scrollHeight)
                .modifier(TranscriptEdge(height: layout.fadeHeight))
                .onGeometryChange(for: CGRect.self) { $0.frame(in: .named("chat.drawer")) } action: {
                    regions.transcript = $0
                }
                .task(id: follow.showLatest) {
                    // Scrolling to a new row can briefly increase the distance.
                    // Manual scrolls show the button immediately, long replies
                    // show it once the automatic scroll has settled.
                    settledAwayFromBottom = false
                    guard follow.showLatest else { return }
                    do { try await Task.sleep(for: .milliseconds(300)) } catch { return }
                    settledAwayFromBottom = true
                }
                .task(id: pendingID) {
                    // Cancel the reveal automatically on reply, failure or retry.
                    guard let id = pendingID else { waitingID = nil; return }
                    do { try await Task.sleep(for: ChatTyping.delay) } catch { return }
                    guard !Task.isCancelled else { return }
                    withAnimation(arrival) { waitingID = id }
                }
                .onChange(of: insertedID) { _, id in
                    guard shouldFollow, let last = messages.last, last.id == id else { return }
                    withAnimation(arrival) {
                        if last.author == .assistant {
                            reader.scrollTo(last.id, anchor: .top)
                        } else if follow.reading || follow.showLatest {
                            reader.scrollTo(Anchor.bottom, anchor: .bottom)
                        }
                    }
                }
                .padding(.top, layout.summaryHeight)
                .overlay(alignment: .top) {
                    if summaryStyle != .off {
                        ChatSummary(style: summaryStyle, bubbleStyle: bubbleStyle, day: $day,
                                    compact: layout.compactSummary)
                            .padding(.leading, layout.summaryInHeader ? 54 : 0)
                            .frame(height: layout.summaryInHeader ? 44 : layout.summaryHeight)
                            .offset(y: layout.summaryInHeader ? -44 : 0)
                    }
                }
                .padding(.bottom, bottomInset)
                .opacity(mode == .home ? 1 : 0)
                .allowsHitTesting(mode == .home)
                .accessibilityHidden(mode != .home)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.16).delay(mode == .home ? 0.13 : 0), value: mode)
                .overlay(alignment: .bottom) {
                    if mode == .home, layout.scrollHeight >= 44, follow.showLatest,
                       (follow.reading || settledAwayFromBottom), !messages.isEmpty {
                        Button {
                            withAnimation(reduceMotion ? nil : .easeOut(duration: 0.2)) {
                                reader.scrollTo(Anchor.bottom, anchor: .bottom)
                            }
                        } label: {
                            Image(systemName: "arrow.down")
                                .font(.system(size: 15, weight: .medium))
                                .frame(width: 34, height: 34)
                                .background(.thinMaterial, in: Circle())
                                .frame(width: 44, height: 44)
                                .contentShape(Rectangle())
                        }
                        .accessibilityLabel("최신 메시지로 이동")
                        .accessibilityIdentifier("chat.latest")
                        .buttonStyle(.plain)
                        .padding(.bottom, bottomInset)
                    }
                }
                .frame(width: viewport.size.width, height: viewport.size.height, alignment: .top)
                .overlayPreferenceValue(PendingBubble.self) { anchor in
                    character(in: chatSize, editorSize: editorSize, layout: layout,
                              bubble: anchor.map { viewport[$0] })
                        .modifier(TimeReveal(swipe: regions.swipe))
                }
            }
        }
    }

    private func character(in viewport: CGSize, editorSize: CGSize, layout: ChatTranscriptLayout,
                           bubble: CGRect?) -> some View {
        let home = layout.character.frame(in: viewport, editing: false)
        let hit = home.intersection(CGRect(origin: .zero, size: viewport))
        let rect = switch mode {
        case .home: home
        case .conversation: ChatCharacterLayout.portrait(in: viewport)
        case .editor: layout.character.frame(in: editorSize, editing: true)
        }
        // The keyboard can crop the portrait without changing its render target.
        let renderWidth = mode == .conversation ? ChatCharacterLayout.portraitWidth(in: viewport.width) : rect.width
        let gaze = mode == .conversation ? SIMD2<Float>(0, 0.95) : layout.readingDirection(from: home, to: bubble)
        let turn = CharacterTurn(last: messages.last, insertedID: insertedID, waiting: waiting, toward: gaze,
                                 engaged: mode == .conversation || showingError)
        return ZStack(alignment: .topLeading) {
            // The same view and playback clock move throughout the transition.
            // Restrict the tap target to the visible part above the keyboard.
            ChatCharacter(look: look, turn: turn, editing: mode == .editor, paused: paused,
                          placement: rect, viewportWidth: viewport.width, renderWidth: renderWidth)
                .frame(width: CharacterProjection.layout.width, height: CharacterProjection.layout.height)
                .scaleEffect(rect.width / CharacterProjection.layout.width)
                .position(x: rect.midX, y: rect.midY)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            CharacterEntry(hit: hit, column: layout.character.column, active: mode == .home,
                           entryBadge: layout.entryBadge, talk: talk, customize: customize)
                .zIndex(mode == .home ? 0 : -1)
            if mode == .conversation {
                CharacterCaption(messages: messages, waiting: waiting)
                    .frame(width: viewport.width, height: viewport.height)
                    .contentShape(Rectangle())
                    .onTapGesture(perform: dismissKeyboard)
                    .transition(.opacity)
                    .zIndex(1)
            }
        }
    }
}

/// The conversation shares the transcript, composer and pending request with
/// the home screen. Only the current exchange is shown beside the portrait.
private struct CharacterCaption: View {
    let messages: [ChatMessage]
    let waiting: Bool
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceTransparency) private var opaque

    var body: some View {
        GeometryReader { proxy in
            let height = proxy.size.height
            VStack(spacing: 0) {
                Spacer(minLength: 0)
                ScrollView {
                    VStack(spacing: 10) {
                        if height >= 300, !typeSize.isAccessibilitySize,
                           let question = messages.suffix(2).last(where: { $0.author == .user }) {
                            let text = Text(question.text)
                            text.modifier(ChatPrivacy(placeholder: text))
                                .font(.subheadline)
                                .foregroundStyle(Color.mutedInk)
                                .lineLimit(2)
                        }
                        if waiting {
                            ChatTypingIndicator(bubble: nil, paused: false)
                        } else if let reply = messages.last, reply.author == .assistant {
                            let text = Text(reply.text)
                            text.modifier(ChatPrivacy(placeholder: text))
                                .accessibilityIdentifier("character.caption")
                        } else {
                            Text("무슨 얘기 할까요?")
                        }
                    }
                    .font(.title3.weight(.semibold))
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 20)
                    .padding(.vertical, 13)
                    .background(.white.opacity(opaque ? 1 : 0.94),
                                in: RoundedRectangle(cornerRadius: 24, style: .continuous))
                    .padding(.horizontal, 20)
                    .frame(maxWidth: .infinity, minHeight: height * 0.32, alignment: .bottom)
                }
                .scrollBounceBehavior(.basedOnSize)
                .scrollDismissesKeyboard(.interactively)
                .frame(height: height * 0.36)
                .id(messages.last?.id)
            }
        }
    }
}

private struct TranscriptEdge: ViewModifier {
    let height: CGFloat
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    func body(content: Content) -> some View {
        // Only overflow enters the blur. A scroll-to-top reply and the first
        // row at rest both start below it, with the widget outside the mask.
        content
            .scrollClipDisabled()
            .padding(.top, height)
            .clipped()
            .overlay(alignment: .top) {
                if !reduceTransparency {
                    Rectangle().fill(.ultraThinMaterial)
                        .frame(height: height)
                        .mask(LinearGradient(colors: [.white, .clear], startPoint: .top, endPoint: .bottom))
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
            }
            .mask {
                VStack(spacing: 0) {
                    LinearGradient(colors: [.clear, .white], startPoint: .top, endPoint: .bottom)
                        .frame(height: height)
                    Color.white
                }
            }
    }
}

private struct TranscriptScrolling: ViewModifier {
    @Binding var follow: ChatFollow
    @GestureState private var dragging = false

    func body(content: Content) -> some View {
        if #available(iOS 18, *) {
            content
                .defaultScrollAnchor(.bottom, for: .initialOffset)
                .defaultScrollAnchor(.bottom, for: .alignment)
                .defaultScrollAnchor(follow.reading || follow.interacting ? nil : .bottom, for: .sizeChanges)
                .onScrollGeometryChange(for: ChatFollow.Distance.self) { geometry in
                    ChatFollow.Distance(points: geometry.contentSize.height - geometry.visibleRect.maxY)
                } action: { _, distance in follow.observe(distance) }
                .onScrollPhaseChange { _, phase in
                    follow.interacting = phase == .tracking || phase == .interacting || phase == .decelerating
                }
        } else {
            content
                .defaultScrollAnchor(.bottom)
                .simultaneousGesture(DragGesture().updating($dragging) { value, active, _ in
                    active = abs(value.translation.height) > abs(value.translation.width)
                })
                .onChange(of: dragging) { _, active in follow.interacting = active }
        }
    }
}

private struct LegacyScrollDistance: ViewModifier {
    @Binding var follow: ChatFollow
    let height: CGFloat

    func body(content: Content) -> some View {
        if #available(iOS 18, *) {
            content
        } else {
            content.onGeometryChange(for: ChatFollow.Distance.self) { geometry in
                ChatFollow.Distance(points: geometry.frame(in: .named("transcript")).maxY - height)
            } action: { follow.observe($0) }
        }
    }
}

/// Crossfade only the text on return. The real field stays mounted, and the
/// outgoing placeholder stays redacted even when the scene removes .privacy.
private struct ChatPrivacy: ViewModifier {
    let placeholder: Text
    @Environment(\.redactionReasons) private var reasons
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        let covered = reasons.contains(.privacy)
        content
            .privacySensitive()
            .opacity(covered ? 0 : 1)
            .overlay(alignment: .leading) {
                if covered {
                    placeholder
                        .redacted(reason: .placeholder)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                        .transition(.opacity)
                }
            }
            .animation(covered || reduceMotion ? nil : .easeInOut(duration: 0.28), value: covered)
    }
}

private struct TimeReveal: ViewModifier {
    let swipe: ChatSwipe

    func body(content: Content) -> some View {
        content.offset(x: swipe.times)
    }
}

private struct ReplySwipe: ViewModifier {
    let id: ChatMessage.ID
    let regions: ChatDragRegions
    let reply: ((ChatMessage.ID) -> Void)?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        let swipe = regions.swipe
        let x = swipe.target == id ? swipe.distance : 0
        let t = min(1, x / ChatSwipeMotion.replyThreshold)
        let shown = min(1, max(0, (t - 0.15) / 0.65))
        let ready = t >= 1
        content
            .offset(x: x)
            .background(alignment: .leading) {
                Image(systemName: "arrowshape.turn.up.left.fill")
                    .font(.system(size: 15, weight: .medium))
                    .foregroundStyle(Color.mutedInk)
                    .frame(width: 30, height: 30)
                    .background(.white.opacity(0.78), in: Circle())
                    .scaleEffect(ready && !reduceMotion ? 1.28 : 1)
                    .animation(reduceMotion ? nil : .interpolatingSpring(mass: 0.5, stiffness: 420, damping: 12),
                               value: ready)
                    .scaleEffect(reduceMotion ? 1 : 0.4 + 0.5 * t)
                    .blur(radius: reduceMotion ? 0 : 4 * (1 - shown))
                    .opacity(shown)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .sensoryFeedback(.impact(weight: .light), trigger: ready) { !$0 && $1 }
            .onGeometryChange(for: CGRect.self) { $0.frame(in: .named("chat.rows")) } action: {
                regions.bubbles[id] = $0
            }
            .onDisappear { regions.bubbles.removeValue(forKey: id) }
            .accessibilityActions {
                if let reply { Button("답장") { reply(id) } }
            }
    }
}

private struct MessageRow: View {
    let message: ChatMessage
    let assistantBubbles: Bool
    let style: ChatBubbleStyle
    let regions: ChatDragRegions
    let reply: ((ChatMessage.ID) -> Void)?
    let pending: Bool
    @Environment(\.colorSchemeContrast) private var contrast

    private var sent: Bool { message.author == .user }
    private var fill: Color {
        sent ? style.outgoing(contrast: contrast) : style.incoming
    }

    var body: some View {
        Group {
            if sent {
                bubble
                    .anchorPreference(key: PendingBubble.self, value: .bounds) { pending ? $0 : nil }
            } else {
                bubble.modifier(ReplySwipe(id: message.id, regions: regions, reply: reply))
            }
        }
        .padding(sent ? .leading : .trailing, 12)
        .frame(maxWidth: .infinity, alignment: sent ? .trailing : .leading)
        .overlay(alignment: .trailing) {
            let time = Text(message.sentAt, style: .time)
            time.modifier(ChatPrivacy(placeholder: time))
                .font(.caption.monospacedDigit())
                .foregroundStyle(Color.mutedInk)
                .lineLimit(1)
                .minimumScaleFactor(0.72)
                .frame(width: ChatSwipeMotion.timeWidth - 20, alignment: .trailing)
                .offset(x: ChatSwipeMotion.timeWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .modifier(TimeReveal(swipe: regions.swipe))
        .accessibilityValue(Text(message.sentAt, style: .time))
    }

    @ViewBuilder private var bubble: some View {
        let text = Text(message.text)
        let messageText = text.modifier(ChatPrivacy(placeholder: text))
        if sent || assistantBubbles {
            VStack(alignment: .leading, spacing: 6) {
                if let quote = message.quote {
                    let source = Text(quote.text)
                    HStack(spacing: 6) {
                        Capsule().frame(width: 2)
                        source.modifier(ChatPrivacy(placeholder: source))
                            .font(.caption)
                            .lineLimit(2)
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .opacity(0.78)
                    .accessibilityLabel("Hearts에게 답장, \(quote.text)")
                }
                messageText
                    .accessibilityLabel(sent ? "나, \(message.text)" : "Hearts, \(message.text)")
            }
            .accessibilityElement(children: .combine)
            .font(.callout)
            .foregroundStyle(sent ? style.outgoingText : style.incomingText)
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .background(fill, in: RoundedRectangle(cornerRadius: 18, style: .circular))
            .background(alignment: sent ? .bottomTrailing : .bottomLeading) {
                BubbleTail()
                    .fill(fill)
                    .frame(width: 17, height: 14)
                    .scaleEffect(x: sent ? 1 : -1, y: 1)
                    .offset(x: sent ? 5 : -5, y: -1)
            }
        } else {
            messageText
                .font(.system(.body, design: .serif))
                .lineSpacing(3)
                .accessibilityLabel("Hearts, \(message.text)")
        }
    }
}

private struct BubbleTail: Shape {
    func path(in rect: CGRect) -> Path {
        Path { path in
            let w = rect.width, h = rect.height
            path.move(to: .zero)
            path.addLine(to: CGPoint(x: 0.68 * w, y: 0))
            path.addCurve(to: CGPoint(x: w, y: h),
                          control1: CGPoint(x: 0.65 * w, y: 0.52 * h),
                          control2: CGPoint(x: 0.83 * w, y: 0.84 * h))
            path.addQuadCurve(to: CGPoint(x: 0, y: 0.68 * h),
                              control: CGPoint(x: 0.45 * w, y: h))
            path.closeSubpath()
        }
    }
}

#Preview("채팅") {
    ChatView(session: HeartsSession())
        .preferredColorScheme(.light)
}

#Preview("대화") {
    Transcript(messages: [
        ChatMessage(author: .user, text: "안녕"),
        ChatMessage(author: .assistant, text: "안녕하세요! 오늘은 어떤 하루를 보내고 계세요?")
    ])
    .background { SoftEdge().ignoresSafeArea() }
}
