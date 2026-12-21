import Foundation
import Observation

struct ChatMessage: Identifiable {
    enum Author { case user, assistant }
    struct Quote: Identifiable, Equatable {
        let id: UUID
        let text: String
    }
    let id = UUID()
    let sentAt = Date()
    let author: Author
    let text: String
    var quote: Quote?

    // The chat endpoint accepts one string. Keep the user's text intact and
    // spend only the remaining part of the 1,000-scalar limit on context.
    var requestText: String? {
        guard text.unicodeScalars.count <= 1_000 else { return nil }
        guard let quote else { return text }
        let prefix = "Hearts의 이전 메시지\n> "
        let suffix = "\n\n" + text
        let available = 1_000 - prefix.unicodeScalars.count - suffix.unicodeScalars.count
        let source = quote.text.split(whereSeparator: \.isNewline).joined(separator: " ")
        if source.unicodeScalars.count <= available { return prefix + source + suffix }
        guard available >= 32 else { return nil }
        return prefix + String(source.unicodeScalars.prefix(available - 1)) + "…" + suffix
    }
}

@MainActor @Observable
final class HeartsSession {
    enum Screen: Equatable {
        case checking, unavailable(String), login, signup, chat
    }

    private let api: HeartsAPI
    private(set) var screen: Screen = .checking
    private(set) var member: Member?
    private(set) var isBusy = false
    private(set) var errorMessage: String?
    private(set) var notice: String?
    var email = ""
    var passphrase = ""

    private(set) var messages: [ChatMessage] = []
    // Only a successful insertion should trigger entry motion and auto-scroll.
    // Removing a failed send exposes an older ID at the end of the array.
    private(set) var insertedMessageID: ChatMessage.ID?
    private(set) var replyTo: ChatMessage.Quote?
    var draft = ""
    var logoutFailure: String?
    private var chatTask: Task<Void, Never>?
    @ObservationIgnored private var refreshTask: Task<Void, Never>?
    var isSending: Bool { chatTask != nil }
    var canReply: Bool { screen == .chat && !isBusy && !isSending }
    var canSend: Bool { canReply && !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    init(api: HeartsAPI = HeartsAPI()) {
        self.api = api
    }

    func restore() async {
        guard !isBusy else { return }
        cancelRefresh()
        isBusy = true
        screen = .checking
        defer { isBusy = false }
        await checkMembership(keepingChat: false)
    }

    /// Returning from the background must not tear down the conversation.
    @discardableResult
    func refreshOnReturn() -> Task<Void, Never>? {
        guard screen == .chat, member != nil, !isBusy else { return nil }
        if let refreshTask { return refreshTask }
        let task = Task {
            await checkMembership(keepingChat: true)
            if !Task.isCancelled { refreshTask = nil }
        }
        refreshTask = task
        return task
    }

    private func cancelRefresh() {
        refreshTask?.cancel()
        refreshTask = nil
    }

    private func checkMembership(keepingChat: Bool) async {
        do {
            let current = try await api.me()
            guard !Task.isCancelled else { return }
            if current.id != member?.id { clearSession() }
            member = current
            screen = .chat
        } catch where Task.isCancelled {
            return
        } catch HeartsError.http(401, _) {
            signOutLocally(expired: member != nil)
        } catch {
            if !keepingChat { screen = .unavailable(HeartsError.message(for: error)) }
        }
    }

    func toggleAuthMode() {
        guard !isBusy else { return }
        screen = screen == .login ? .signup : .login
        resetAuthEntry()
    }

    /// Switching steps keeps the address, never a previous password or error.
    func resetAuthEntry() {
        guard !isBusy else { return }
        passphrase = ""
        errorMessage = nil
        notice = nil
    }

    func preparePasswordEntry() -> Bool {
        guard !isBusy else { return false }
        resetAuthEntry()
        email = email.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !email.isEmpty else {
            errorMessage = "이메일 주소를 입력해 주세요."
            return false
        }
        return true
    }

    func authenticate() async {
        guard !isBusy, screen == .login || screen == .signup else { return }
        isBusy = true
        errorMessage = nil
        notice = nil
        defer { isBusy = false }
        let credentials = Credentials(
            email: email.trimmingCharacters(in: .whitespacesAndNewlines),
            passphrase: passphrase
        )
        do {
            if screen == .signup {
                let created = try await api.signUp(credentials)
                email = created.email
                passphrase = ""
                notice = "가입이 완료됐어요. 로그인해 주세요."
                screen = .login
            } else {
                let current = try await api.login(credentials)
                clearSession()
                member = current
                screen = .chat
            }
        } catch {
            errorMessage = HeartsError.message(for: error)
        }
    }

    @discardableResult
    func selectReply(_ id: ChatMessage.ID) -> Bool {
        guard canReply,
              let source = messages.first(where: { $0.id == id && $0.author == .assistant }) else { return false }
        replyTo = .init(id: source.id, text: source.text)
        return true
    }

    func cancelReply() { replyTo = nil }

    @discardableResult
    func send() -> Task<Void, Never>? {
        guard canSend, let memberID = member?.id else { return nil }
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        let message = ChatMessage(author: .user, text: text, quote: replyTo)
        guard let requestText = message.requestText else {
            errorMessage = replyTo == nil ? "메시지는 1,000자까지 보낼 수 있어요."
                : "인용을 포함해 1,000자까지 보낼 수 있어요. 답장을 조금 줄여 주세요."
            return nil
        }
        errorMessage = nil
        let original = draft
        draft = ""
        replyTo = nil
        append(message)
        chatTask = Task { [refreshTask] in
            // Show the bubble immediately, but don't send a previous member's
            // draft if the shared session changed in the background.
            await refreshTask?.value
            guard !Task.isCancelled, member?.id == memberID else { return }
            let result: Result<String, Error>
            do {
                result = .success(try await api.chat(requestText))
            } catch {
                result = .failure(error)
            }
            guard !Task.isCancelled, member?.id == memberID else { return }
            chatTask = nil
            switch result {
            case .success(let reply):
                append(ChatMessage(author: .assistant, text: reply))
            case .failure(HeartsError.http(401, _)):
                signOutLocally(expired: true)
            case .failure(let error):
                insertedMessageID = nil
                messages.removeLast()
                draft = original
                replyTo = message.quote
                errorMessage = HeartsError.message(for: error)
            }
        }
        return chatTask
    }

    private func append(_ message: ChatMessage) {
        messages.append(message)
        insertedMessageID = message.id
    }

    func logout() async {
        guard !isBusy, member != nil else { return }
        cancelRefresh()
        isBusy = true
        logoutFailure = nil
        if isSending {
            chatTask?.cancel()
            chatTask = nil
            insertedMessageID = nil
            let pending = messages.removeLast()
            draft = pending.text
            replyTo = pending.quote
        }
        defer { isBusy = false }
        do {
            try await api.logout()
            signOutLocally(expired: false)
        } catch {
            logoutFailure = HeartsError.message(for: error)
        }
    }

    private func signOutLocally(expired: Bool) {
        clearSession()
        screen = .login
        if expired { errorMessage = "세션이 만료됐어요. 다시 로그인해 주세요." }
    }

    private func clearSession() {
        cancelRefresh()
        chatTask?.cancel()
        chatTask = nil
        member = nil
        insertedMessageID = nil
        messages = []
        replyTo = nil
        draft = ""
        email = ""
        passphrase = ""
        errorMessage = nil
        notice = nil
        logoutFailure = nil
    }
}
