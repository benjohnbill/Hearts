import SwiftUI

@main
struct HeartsApp: App {
    @State private var session = HeartsSession()

    var body: some Scene {
        WindowGroup {
            #if DEBUG && targetEnvironment(simulator)
            if ProcessInfo.processInfo.environment["HEARTS_K01_PORT"] != nil {
                Color.clear.task { await LocalConnectionCheck.runIfRequested() }
            } else if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil {
                HeartsRoot(session: session)
            }
            #else
            HeartsRoot(session: session)
            #endif
        }
    }
}

struct HeartsRoot: View {
    let session: HeartsSession
    @Environment(\.scenePhase) private var phase
    @State private var needsRefresh = false

    var body: some View {
        ZStack {
            Color.white.ignoresSafeArea()
            switch session.screen {
            case .checking:
                ProgressView("로그인 확인 중")
            case .unavailable(let message):
                VStack(spacing: 16) {
                    Text(message).multilineTextAlignment(.center)
                    Button("다시 시도") { Task { await session.restore() } }
                        .buttonStyle(.bordered)
                }
                .padding(28)
            case .login, .signup:
                AuthView(session: session)
            case .chat:
                ChatView(session: session)
                    // Keep the app-switcher snapshot covered through .inactive.
                    // The chat reveals its text once the scene is active again.
                    .redacted(reason: phase == .background || needsRefresh ? .privacy : [])
            }
        }
        .preferredColorScheme(session.screen == .chat ? nil : .light)
        .foregroundStyle(Color.ink)
        .tint(.ink)
        .task {
            ChatCharacter.prepare()
            if session.screen == .checking { await session.restore() }
        }
        .onChange(of: phase) { _, newPhase in
            if newPhase == .background, session.screen == .chat {
                needsRefresh = true
            } else if newPhase == .active, needsRefresh {
                needsRefresh = false
                session.refreshOnReturn()
            }
        }
    }
}

#if DEBUG && targetEnvironment(simulator)
/// Only the K01 harness opts in. An ordinary launch never submits a decision.
private enum LocalConnectionCheck {
    static func runIfRequested() async {
        let env = ProcessInfo.processInfo.environment
        guard let port = env["HEARTS_K01_PORT"].flatMap(UInt16.init), port > 0,
              let base = URL(string: "http://127.0.0.1:\(port)"),
              let credential = env["HEARTS_K01_SESSION"], !credential.isEmpty else { return }

        let client = HeartsClient(baseURL: base, credential: credential)
        do {
            let proposal = try await client.proposal(id: "p42")
            guard proposal.proposalRevision == 2, proposal.change.after.end == nil,
                  proposal.change.after.start == "2027-01-12T17:00:00+09:00" else {
                throw HeartsClient.Failure.unexpectedRecord
            }
            let result = try await client.correctEnd(
                of: proposal, end: "2027-01-12T18:00:00+09:00",
                respondedAt: "2027-01-11T11:02:00+09:00"
            )
            report(result.rawValue)
        } catch HeartsClient.Failure.http(let status) {
            report("HTTP \(status)")
        } catch {
            report("failed")
        }
    }

    static func report(_ status: String) {
        FileHandle.standardOutput.write(Data("Hearts K01: \(status)\n".utf8))
    }
}
#endif
