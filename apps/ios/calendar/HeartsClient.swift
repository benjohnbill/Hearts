import Foundation

struct Proposal: Decodable {
    struct Grant: Codable {
        let consentVersion: Int
        let purpose, audience, channel: String
        let allowedFields: [String]
        let destination, validFrom, validUntil: String
    }

    struct Change: Decodable {
        struct Interval: Decodable {
            let start: String
            let end: String?
        }
        let action: String
        let before, after: Interval
    }

    let handoff, contractVersion: String
    let requiredExtensions: [String]
    let requesterId, ownerId, agentId, deviceSession: String
    let roles: [String]
    let grant: Grant
    let proposalId: String
    let proposalRevision: Int
    let reason: String
    let change: Change
}

private struct EndCorrection: Encodable {
    let contractVersion = "1.1.0"
    let requiredExtensions: [String] = []
    let handoff = "H04"
    let response = "edit"
    let scope = "displayed_change"
    let responseId = UUID().uuidString
    let respondentId, requesterId, ownerId, agentId, deviceSession: String
    let roles: [String]
    let grant: Proposal.Grant
    let proposalId: String
    let proposalRevision: Int
    let respondedAt: String
    let correction: [String: String]
}

private struct Receipt: Decodable {
    let responseId: String
    let outcome: HeartsClient.Outcome
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? {
        nil
    }
}

struct HeartsClient {
    enum Failure: Error { case http(Int), unexpectedRecord }
    enum Outcome: String, Decodable { case received, duplicate }

    let baseURL: URL
    let credential: String
    private let session = URLSession(configuration: .ephemeral)

    func proposal(id: String) async throws -> Proposal {
        let item: Proposal = try await request(path: "v1/proposals/\(id)")
        guard item.handoff == "H03", item.proposalId == id,
              item.contractVersion.hasPrefix("1."), item.requiredExtensions.isEmpty,
              item.change.action == "calendar.change" else { throw Failure.unexpectedRecord }
        return item
    }

    func correctEnd(of item: Proposal, end: String, respondedAt: String) async throws -> Outcome {
        let response = EndCorrection(
            respondentId: item.requesterId, requesterId: item.requesterId,
            ownerId: item.ownerId, agentId: item.agentId, deviceSession: item.deviceSession,
            roles: item.roles, grant: item.grant, proposalId: item.proposalId,
            proposalRevision: item.proposalRevision, respondedAt: respondedAt,
            correction: ["end": end]
        )
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        let receipt: Receipt = try await request(
            path: "v1/proposals/\(item.proposalId)/responses", body: encoder.encode(response)
        )
        guard receipt.responseId == response.responseId else { throw Failure.unexpectedRecord }
        return receipt.outcome
    }

    private func request<T: Decodable>(path: String, body: Data? = nil) async throws -> T {
        var request = URLRequest(url: baseURL.appendingPathComponent(path),
                                 cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 5)
        request.httpShouldHandleCookies = false
        request.setValue(credential, forHTTPHeaderField: "X-Device-Session")
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = body
        }
        let (data, response) = try await session.data(for: request, delegate: NoRedirect())
        guard let http = response as? HTTPURLResponse else { throw Failure.unexpectedRecord }
        guard http.statusCode == 200 else { throw Failure.http(http.statusCode) }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(T.self, from: data)
    }
}
