import SwiftUI

struct AuthView: View {
    @Bindable var session: HeartsSession
    @Environment(\.scenePhase) private var phase
    @Environment(\.colorSchemeContrast) private var contrast
    private enum Field { case email, password, revealedPassword }
    @State private var field: Field = .email
    @FocusState private var focus: Field?

    private var signingUp: Bool { session.screen == .signup }
    private var isEmail: Bool { field == .email }
    private var actionTitle: String {
        if isEmail { return "계속하기" }
        return signingUp ? "회원가입" : "로그인"
    }

    var body: some View {
        GeometryReader { viewport in
            let height = viewport.size.height
            ScrollView {
                VStack(spacing: 0) {
                    header(size: viewport.size)
                    input
                    if let message = session.errorMessage ?? session.notice {
                        Text(message)
                            .font(.subheadline)
                            .multilineTextAlignment(.center)
                            .foregroundStyle(session.errorMessage == nil ? Color.mutedInk : Color(rgb: 0x992f40))
                            .padding(.top, 12)
                    }
                    actions
                }
                .disabled(session.isBusy)
                .frame(maxWidth: 360)
                .padding(.horizontal, 30)
                .padding(.top, max(12, (height - 494) * 0.28))
                .padding(.bottom, 12)
                .frame(maxWidth: .infinity)
            }
            .scrollBounceBehavior(.basedOnSize)
            .scrollDismissesKeyboard(.interactively)
        }
        .background(Color.chatSurface.ignoresSafeArea())
        .buttonStyle(.plain)
        .onChange(of: session.screen) {
            // Also reset after sign-up returns a prefilled address for login.
            field = .email
            focus = nil
        }
        .onChange(of: phase) {
            if phase != .active { concealPassword() }
        }
        .onChange(of: session.passphrase.isEmpty) {
            if session.passphrase.isEmpty { concealPassword() }
        }
    }

    private func header(size: CGSize) -> some View {
        // Keep the portrait seated on the input as the keyboard reduces the viewport.
        let width = max(0, min(248, size.width * 0.62, size.height - 304))
        return VStack(spacing: min(26, size.height / 30)) {
            Text("Hearts")
                .font(.system(size: 42, weight: .bold, design: .rounded))
                .tracking(-0.5)
                .foregroundStyle(Color(rgb: 0x29282c))
                .accessibilityAddTraits(.isHeader)
            if width > 0 {
                Image(isEmail ? "AuthPortrait" : "AuthPortraitClosed")
                    .resizable()
                    .scaledToFill()
                    .frame(width: width, height: width * 233 / 248, alignment: .top)
                    .clipped()
                    .offset(x: width * 3 / 248)
                    .accessibilityHidden(true)
            }
        }
    }

    private var input: some View {
        ZStack {
            if isEmail {
                TextField("이메일 주소", text: $session.email,
                          prompt: Text("이메일 주소").foregroundStyle(Color.mutedInk))
                    .keyboardType(.emailAddress)
                    .textContentType(signingUp ? .emailAddress : .username)
                    .submitLabel(.next)
                    .focused($focus, equals: .email)
                    .accessibilityIdentifier("auth.email")
                    .padding(.horizontal, 20)
            } else {
                passwordInput
            }
        }
        .textFieldStyle(.plain)
        .font(.body)
        .multilineTextAlignment(.center)
        .textInputAutocapitalization(.never)
        .autocorrectionDisabled()
        .onSubmit(submit)
        .padding(.vertical, 8)
        .frame(maxWidth: .infinity, minHeight: 60)
        .background {
            Capsule().fill(.white)
                .contentShape(Capsule())
                .onTapGesture { focus = field }
                .accessibilityHidden(true)
        }
        .overlay {
            if focus != nil {
                Capsule().strokeBorder(Color.ink.opacity(0.23), lineWidth: 1)
                    .allowsHitTesting(false)
            }
        }
    }

    private var passwordInput: some View {
        let title = signingUp ? "비밀번호 (12~128자)" : "비밀번호"
        let prompt = Text(title).foregroundStyle(Color.mutedInk)
        return HStack(spacing: 0) {
            Button {
                session.resetAuthEntry()
                field = .email
                focus = .email
            } label: {
                Image(systemName: "chevron.left")
                    .font(.system(size: 15, weight: .semibold))
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel("이메일로 돌아가기")
            .accessibilityIdentifier("auth.back")

            Group {
                if field == .revealedPassword {
                    TextField(title, text: $session.passphrase, prompt: prompt)
                        .focused($focus, equals: .revealedPassword)
                } else {
                    SecureField(title, text: $session.passphrase, prompt: prompt)
                        .focused($focus, equals: .password)
                }
            }
            .textContentType(signingUp ? nil : .password)
            .privacySensitive()
            .submitLabel(.go)
            .accessibilityIdentifier("auth.password")

            Button {
                if field == .password {
                    field = .revealedPassword
                } else {
                    field = .password
                }
                focus = field
            } label: {
                Image(systemName: field == .password ? "eye" : "eye.slash")
                    .font(.system(size: 16))
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel(field == .password ? "비밀번호 보기" : "비밀번호 가리기")
            .accessibilityIdentifier("auth.reveal")
            .opacity(session.passphrase.isEmpty ? 0 : 1)
            .disabled(session.passphrase.isEmpty)
            .accessibilityHidden(session.passphrase.isEmpty)
        }
        .padding(.horizontal, 7)
    }

    private var actions: some View {
        VStack(spacing: 11) {
            Button(action: submit) {
                HStack(spacing: 9) {
                    Text(actionTitle)
                    if isEmail {
                        Image(systemName: "arrow.right").font(.system(size: 15, weight: .semibold))
                    }
                }
                .font(.body.weight(.semibold))
                .foregroundStyle(.white)
                .opacity(session.isBusy ? 0 : 1)
                .overlay {
                    if session.isBusy { ProgressView().tint(.white) }
                }
                .padding(.vertical, 14)
                .frame(maxWidth: .infinity, minHeight: 56)
                .background(ChatBubbleStyle.graphite.outgoing(contrast: contrast), in: Capsule())
                .contentShape(Capsule())
            }
            .accessibilityLabel(actionTitle)
            .accessibilityIdentifier("auth.submit")

            Button {
                focus = nil
                session.toggleAuthMode()
            } label: {
                Text(signingUp ? "로그인" : "회원가입")
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(Color(rgb: 0x57565b))
                    .padding(.horizontal, 12)
                    .frame(minHeight: 46)
                    .contentShape(Rectangle())
            }
            .accessibilityIdentifier("auth.switch")
        }
        .padding(.top, 12)
    }

    private func concealPassword() {
        guard field == .revealedPassword else { return }
        field = .password
        if focus == .revealedPassword { focus = .password }
    }

    private func submit() {
        guard !session.isBusy else { return }
        if isEmail {
            if session.preparePasswordEntry() { field = .password }
            focus = field
        } else {
            focus = nil
            concealPassword()
            Task { await session.authenticate() }
        }
    }
}

#Preview("로그인") {
    AuthView(session: HeartsSession())
        .preferredColorScheme(.light)
}
