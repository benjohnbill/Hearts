import SwiftUI

@main
struct HeartsApp: App {
    var body: some Scene {
        WindowGroup {
            Color.clear
                #if DEBUG && targetEnvironment(simulator)
                .task { await LocalConnectionCheck.runIfRequested() }
                #endif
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
