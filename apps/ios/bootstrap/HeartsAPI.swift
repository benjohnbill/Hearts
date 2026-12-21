import Foundation

struct Member: Decodable, Equatable, Sendable {
    let id: UUID
    let email: String
    let createdAt: String

    enum CodingKeys: String, CodingKey {
        case id, email
        case createdAt = "created_at"
    }
}

struct Credentials: Encodable, Sendable {
    let email: String
    let passphrase: String

    enum CodingKeys: String, CodingKey {
        case email
        case passphrase = "password"
    }
}

enum HeartsError: LocalizedError {
    case http(Int, String?)
    case invalid(String)
    case invalidResponse
    case labClosed

    var errorDescription: String? {
        switch self {
        case .http(let code, let detail):
            if let detail, !detail.isEmpty { return detail }
            let explanation = switch code {
            case 401: "이메일 또는 비밀번호를 확인해 주세요."
            case 403: "요청이 거부됐어요. 앱의 연결 설정을 확인해 주세요."
            case 409: "이미 가입한 이메일이에요. 로그인해 주세요."
            case 413: "입력 내용이 너무 커요. 길이를 줄여 주세요."
            case 422: "입력 형식과 길이를 확인해 주세요."
            case 429: "사용 한도에 도달했어요. 잠시 후 다시 시도해 주세요."
            case 502, 503: "지금은 서비스에 연결할 수 없어요."
            case 504: "응답이 지연되고 있어요. 잠시 후 다시 시도해 주세요."
            default: "요청을 완료하지 못했어요."
            }
            return "\(explanation) (HTTP \(code))"
        case .invalid(let message): return message
        case .invalidResponse: return "서버 응답을 확인할 수 없어요. 다시 시도해 주세요."
        case .labClosed: return "실습 서버 이용 기간이 끝났어요. 새 서버 주소가 필요합니다."
        }
    }

    static func message(for error: Error) -> String {
        if let failure = error as? HeartsError { return failure.localizedDescription }
        if (error as? URLError)?.code == .timedOut {
            return "응답 시간이 초과됐어요. 잠시 후 다시 시도해 주세요."
        }
        return "서버에 연결할 수 없어요. 네트워크를 확인해 주세요."
    }
}

/// The lab and the isolated K01 receiver use different authentication schemes.
struct HeartsAPI: Sendable {
    struct Environment: Sendable {
        let baseURL: URL
        let expiresAt: Date

        // Hearts 0.2.0. This IP may be reassigned after 2026-12-27 17:00 KST.
        static let lab = Environment(
            baseURL: URL(string: "https://15.164.103.145")!,
            expiresAt: try! Date("2026-12-27T08:00:00Z", strategy: .iso8601)
        )
    }

    private struct ChatRequest: Encodable { let message: String }
    private struct ChatResponse: Decodable { let reply: String }
    private struct APIError: Decodable { let detail: String }
    private struct Health: Decodable { let status: String }

    private let environment: Environment
    private let session: URLSession

    init(environment: Environment = .lab, configuration: URLSessionConfiguration = .default) {
        self.environment = environment
        configuration.httpShouldSetCookies = true
        configuration.httpCookieStorage = configuration.httpCookieStorage ?? .shared
        configuration.timeoutIntervalForRequest = 25
        configuration.timeoutIntervalForResource = 25
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        session = URLSession(configuration: configuration)
    }

    func signUp(_ credentials: Credentials) async throws -> Member {
        try await authenticate(credentials, path: "auth/signup", status: 201)
    }

    func login(_ credentials: Credentials) async throws -> Member {
        try await authenticate(credentials, path: "auth/login", status: 200)
    }

    private func authenticate(_ credentials: Credentials, path: String, status: Int) async throws -> Member {
        guard !credentials.email.isEmpty, (12...128).contains(credentials.passphrase.unicodeScalars.count) else {
            throw HeartsError.invalid("이메일을 입력하고 비밀번호를 12~128자로 설정해 주세요.")
        }
        let data = try await request("POST", path, body: JSONEncoder().encode(credentials), status: status)
        return try decode(Member.self, from: data)
    }

    func me() async throws -> Member {
        let data = try await request("GET", "auth/me")
        return try decode(Member.self, from: data)
    }

    func chat(_ text: String) async throws -> String {
        let message = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard (1...1_000).contains(message.unicodeScalars.count) else {
            throw HeartsError.invalid("메시지는 1~1,000자로 입력해 주세요.")
        }
        let body = try JSONEncoder().encode(ChatRequest(message: message))
        let data = try await request("POST", "chat", body: body)
        let reply = try decode(ChatResponse.self, from: data).reply
        guard !reply.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw HeartsError.invalidResponse
        }
        return reply
    }

    func logout() async throws {
        _ = try await request("POST", "auth/logout", status: 204)
    }

    func checkHealth() async throws {
        let data = try await request("GET", "health")
        guard try decode(Health.self, from: data).status == "ok" else {
            throw HeartsError.invalidResponse
        }
    }

    private func request(_ method: String, _ path: String, body: Data? = nil, status: Int = 200) async throws -> Data {
        guard Date() < environment.expiresAt else { throw HeartsError.labClosed }
        var request = URLRequest(url: environment.baseURL.appendingPathComponent(path))
        request.httpMethod = method
        if let body {
            guard body.count <= 8 * 1_024 else { throw HeartsError.http(413, nil) }
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        try Task.checkCancellation()
        let (data, response) = try await session.data(for: request, delegate: NoRedirect())
        guard let http = response as? HTTPURLResponse else { throw HeartsError.invalidResponse }
        guard http.statusCode == status else {
            let detail = try? JSONDecoder().decode(APIError.self, from: data).detail
            throw HeartsError.http(http.statusCode, detail?.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        return data
    }

    private func decode<T: Decodable>(_ type: T.Type, from data: Data) throws -> T {
        guard let value = try? JSONDecoder().decode(type, from: data) else {
            throw HeartsError.invalidResponse
        }
        return value
    }
}
