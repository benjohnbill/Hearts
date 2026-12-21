import Network
import MetalKit
import XCTest
@testable import Hearts

/// Only test targets use this host. Every request is intercepted before DNS.
private final class LabStub: URLProtocol, @unchecked Sendable {
    enum Response {
        case http(Int, String = "", [String: String] = [:])
        case failure(URLError.Code)
        case pending
    }

    struct Call {
        let route: String
        let fields: [String: String]?
    }

    final class Script: @unchecked Sendable {
        private let lock = NSLock()
        private var responses: [Response] = []
        private var history: [Call] = []
        var calls: [Call] { lock.withLock { history } }

        func reset(_ steps: [Response]) {
            lock.withLock {
                history = []
                responses = steps
            }
        }

        func next(_ call: Call) -> Response {
            lock.withLock {
                history.append(call)
                return responses.isEmpty ? .failure(.badServerResponse) : responses.removeFirst()
            }
        }
    }

    static let script = Script()
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let url = request.url!
        XCTAssertEqual(url.host, "hearts.invalid")
        for key in ["Origin", "Sec-Fetch-Site", "Authorization", "X-Device-Session"] {
            XCTAssertNil(request.value(forHTTPHeaderField: key))
        }
        var data = request.httpBody ?? Data()
        if let stream = request.httpBodyStream {
            stream.open()
            defer { stream.close() }
            var block = [UInt8](repeating: 0, count: 1024)
            while stream.hasBytesAvailable {
                let n = stream.read(&block, maxLength: block.count)
                guard n > 0 else { break }
                data.append(contentsOf: block.prefix(n))
            }
        }
        if !data.isEmpty {
            XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Type"), "application/json")
            XCTAssertLessThanOrEqual(data.count, 8192)
        }
        let call = Call(
            route: "\(request.httpMethod!) \(url.path)",
            fields: try? JSONDecoder().decode([String: String].self, from: data)
        )
        switch Self.script.next(call) {
        case .http(let status, let body, let headers):
            let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: headers)!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            if !body.isEmpty { client?.urlProtocol(self, didLoad: Data(body.utf8)) }
            client?.urlProtocolDidFinishLoading(self)
        case .failure(let code):
            client?.urlProtocol(self, didFailWithError: URLError(code))
        case .pending: break
        }
    }

    override func stopLoading() {}
}

@MainActor
final class HeartsTests: XCTestCase {
    private let member = #"{"id":"00000000-0000-4000-8000-000000000001","email":"a@example.invalid","created_at":"2026-12-20T08:17:01.123456Z"}"#
    private let second = #"{"id":"00000000-0000-4000-8000-000000000002","email":"b@example.invalid","created_at":"2026-12-20T08:17:01Z"}"#
    private let script = LabStub.script

    private func makeAPI(expiry: Date = .distantFuture) -> HeartsAPI {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [LabStub.self]
        return HeartsAPI(environment: .init(baseURL: URL(string: "https://hearts.invalid")!,
                                             expiresAt: expiry), configuration: configuration)
    }

    func testHealthIsIndependentOfSessionRestore() async throws {
        script.reset([.http(200, #"{"status":"ok"}"#), .http(401)])
        let api = makeAPI()
        try await api.checkHealth()
        let session = HeartsSession(api: api)
        await session.restore()
        XCTAssertEqual(session.screen, .login)
        XCTAssertEqual(script.calls.map(\.route), ["GET /health", "GET /auth/me"])
        XCTAssertTrue(script.calls.allSatisfy { $0.fields == nil })
    }

    func testRollbackDoesNotPresentOldReplyAsANewMessage() async throws {
        script.reset([.http(200, member), .http(200, #"{"reply":"첫 답변"}"#), .http(503)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        XCTAssertNil(session.insertedMessageID)
        session.draft = "첫 메시지"
        let first = try XCTUnwrap(session.send())
        let sentID = try XCTUnwrap(session.insertedMessageID)
        XCTAssertEqual(sentID, session.messages.last?.id)
        await first.value
        let replyID = try XCTUnwrap(session.insertedMessageID)
        XCTAssertNotEqual(replyID, sentID)
        XCTAssertEqual(replyID, session.messages.last?.id)

        session.draft = "두 번째 메시지"
        let retry = try XCTUnwrap(session.send())
        XCTAssertNotEqual(session.insertedMessageID, replyID)
        await retry.value
        XCTAssertNil(session.insertedMessageID)
        XCTAssertEqual(session.messages.last?.id, replyID)
        XCTAssertEqual(session.draft, "두 번째 메시지")
    }

    func testCharacterKeepsItsColumnAndFitsDuringKeyboardTravel() {
        let size = CGSize(width: 402, height: 360)
        for peak: CGFloat in [180, 328, 400] {
            var keyboard = ChatKeyboardTravel()
            keyboard.observe(34)
            XCTAssertEqual(keyboard.progress(at: 34), 0)
            XCTAssertEqual(keyboard.progress(at: peak), 1)
            keyboard.observe(peak)
            for step in 0...50 {
                let inset = peak - (peak - 34) * CGFloat(step) / 50
                let fraction = keyboard.progress(at: inset)
                let layout = ChatCharacterLayout(viewport: size, largeText: false, keyboardProgress: fraction)
                XCTAssertEqual(layout.column, 136, accuracy: 0.001)
                XCTAssertEqual(layout.leading, 4, accuracy: 0.001)
                XCTAssertEqual(layout.width, 133 + 5 * fraction, accuracy: 0.001)
                let extent = layout.width * 2 - layout.offset
                XCTAssertGreaterThanOrEqual(extent, layout.width * 1.23 - 0.001)
                XCTAssertLessThanOrEqual(extent, layout.width * 2 + 18)
                if step == 50 { XCTAssertEqual(extent, 284, accuracy: 0.001) }
                if step == 25 { XCTAssertEqual(fraction, 0.5, accuracy: 0.001) }
                if step == 0 { XCTAssertEqual(extent, 169.74, accuracy: 0.001) }
                let short = ChatCharacterLayout(viewport: CGSize(width: 640, height: 90),
                                                largeText: true, keyboardProgress: fraction)
                XCTAssertLessThanOrEqual(short.width * 2 - short.offset, 90.001)
                keyboard.observe(inset)
            }
        }
    }

    func testPinnedSummaryAndFadeLeaveRoomForMessagesAndCharacter() {
        for height: CGFloat in [44, 60, 100, 180, 358, 542, 700, 920] {
            let size = CGSize(width: 402, height: height)
            for progress: CGFloat in [0, 0.5, 1] {
                for large in [false, true] {
                    let layout = ChatTranscriptLayout(viewport: size, showsSummary: true, largeText: large,
                                                      keyboardProgress: progress, bottomInset: 8)
                    let frame = layout.character.frame(in: size, editing: false)
                    XCTAssertGreaterThanOrEqual(frame.minY, layout.summaryHeight - 0.001)
                    XCTAssertGreaterThan(layout.scrollHeight, 0)
                    XCTAssertEqual(layout.summaryHeight + layout.fadeHeight + layout.scrollHeight + 8,
                                   height, accuracy: 0.001)
                    if height >= 700, progress == 0 {
                        XCTAssertEqual(layout.summaryHeight, 300)
                        XCTAssertEqual(layout.fadeHeight, 48)
                    } else if height < 160 {
                        XCTAssertTrue(layout.summaryInHeader)
                        XCTAssertEqual(layout.summaryHeight, 0)
                    } else if height <= 358 || progress == 1 {
                        XCTAssertTrue(layout.compactSummary)
                        XCTAssertEqual(layout.summaryHeight, 52)
                    }
                }
            }
        }
    }

    func testTalkHintStaysBetweenTheSummaryAndTheCharacter() {
        for size in [CGSize(width: 320, height: 440), CGSize(width: 375, height: 520),
                     CGSize(width: 402, height: 695), CGSize(width: 640, height: 870)] {
            for pinned in [true, false] {
                let normal = ChatTranscriptLayout(viewport: size, showsSummary: pinned, largeText: false,
                                                  keyboardProgress: 0, bottomInset: 8)
                let first = ChatTranscriptLayout(viewport: size, showsSummary: pinned, largeText: false,
                                                 keyboardProgress: 0, bottomInset: 8, wantsTalkHint: true)
                XCTAssertEqual(first.entryBadge, .hint)
                XCTAssertEqual(normal.entryBadge, .waveform)
                XCTAssertEqual(first.summaryHeight, normal.summaryHeight)
                XCTAssertEqual(first.scrollHeight, normal.scrollHeight)
                let head = first.character.frame(in: size, editing: false).minY
                XCTAssertGreaterThanOrEqual(head - first.summaryHeight, 55.9)
                let typing = ChatTranscriptLayout(viewport: size, showsSummary: pinned, largeText: false,
                                                  keyboardProgress: 1, bottomInset: 8, wantsTalkHint: true)
                XCTAssertNil(typing.entryBadge)
                let large = ChatTranscriptLayout(viewport: size, showsSummary: pinned, largeText: true,
                                                 keyboardProgress: 0, bottomInset: 8, wantsTalkHint: true)
                XCTAssertEqual(large.entryBadge, .hint)
            }
        }
    }

    func testPortraitKeepsTheFaceAboveTheCaption() {
        for height: CGFloat in [0, 160, 320, 500, 685, 960] {
            let size = CGSize(width: 402, height: height)
            let portrait = ChatCharacterLayout.portrait(in: size)
            XCTAssertEqual(portrait.midX, size.width / 2, accuracy: 0.001)
            XCTAssertLessThanOrEqual(portrait.width, size.width)
            XCTAssertGreaterThanOrEqual(portrait.minY, 0)
            XCTAssertLessThanOrEqual(portrait.minY + portrait.width * 0.77, height * 0.56)
        }
    }

    func testSummaryOffReclaimsAllWidgetSpace() {
        let size = CGSize(width: 375, height: 540)
        let layout = ChatTranscriptLayout(viewport: size, showsSummary: false, largeText: false,
                                          keyboardProgress: 0, bottomInset: 8)
        XCTAssertEqual(layout.summaryHeight, 0)
        XCTAssertFalse(layout.compactSummary)
        XCTAssertEqual(layout.scrollHeight + layout.fadeHeight, 532)
    }

    func testTimeAndReplyDragsHaveOppositeDirectionsAndFiniteTravel() {
        XCTAssertEqual(ChatSwipeMotion.timeOffset(50), 0)
        XCTAssertEqual(ChatSwipeMotion.timeOffset(-100), -59.54, accuracy: 0.1)
        XCTAssertGreaterThanOrEqual(ChatSwipeMotion.timeOffset(-1_000), -87.4)
        XCTAssertEqual(ChatSwipeMotion.replyOffset(-200), 0)
        XCTAssertEqual(ChatSwipeMotion.replyOffset(40), 40)
        XCTAssertEqual(ChatSwipeMotion.replyOffset(100), 63.61, accuracy: 0.01)
        XCTAssertLessThan(ChatSwipeMotion.replyOffset(1_000), 100)
        XCTAssertEqual([39, 41, 30].map { ChatSwipeMotion.replyOffset($0) >= ChatSwipeMotion.replyThreshold },
                       [false, true, false])
    }

    func testReplyTracksBubbleAfterScrollingAndLeavesBlankSpaceForDrawer() {
        let regions = ChatDragRegions()
        let id = UUID()
        regions.bubbles[id] = CGRect(x: 120, y: 480, width: 160, height: 60)
        regions.rowsOrigin = CGPoint(x: 20, y: -200)
        XCTAssertEqual(regions.assistant(at: CGPoint(x: 160, y: 300)), id)
        XCTAssertNil(regions.assistant(at: CGPoint(x: 100, y: 300)))
        regions.rowsOrigin.y -= 90
        XCTAssertNil(regions.assistant(at: CGPoint(x: 160, y: 300)))
        XCTAssertEqual(regions.assistant(at: CGPoint(x: 160, y: 210)), id)
    }

    func testReplySelectionCancellationAndRetry() async throws {
        script.reset([.http(200, member), .http(200, #"{"reply":"오전 열 시"}"#), .http(503),
                      .http(200, #"{"reply":"알겠어요"}"#), .http(200, second)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.draft = "언제 만나?"
        await session.send()?.value
        let source = try XCTUnwrap(session.messages.last)
        XCTAssertFalse(session.selectReply(session.messages[0].id))
        XCTAssertFalse(session.selectReply(UUID()))
        session.draft = "  좋아  "
        XCTAssertTrue(session.selectReply(source.id))
        session.cancelReply()
        XCTAssertNil(session.replyTo)
        XCTAssertEqual(session.draft, "  좋아  ")
        XCTAssertTrue(session.selectReply(source.id))
        let failed = try XCTUnwrap(session.send())
        XCTAssertNil(session.replyTo)
        XCTAssertFalse(session.selectReply(source.id))
        await failed.value
        XCTAssertEqual(session.replyTo?.id, source.id)
        XCTAssertEqual(session.draft, "  좋아  ")
        await session.send()?.value
        XCTAssertEqual(script.calls.last?.fields, ["message": "Hearts의 이전 메시지\n> 오전 열 시\n\n좋아"])
        XCTAssertEqual(session.messages[2].text, "좋아")
        XCTAssertEqual(session.messages[2].quote?.id, source.id)
        XCTAssertNil(session.replyTo)
        XCTAssertTrue(session.selectReply(source.id))
        await session.restore()
        XCTAssertNil(session.replyTo)
        XCTAssertFalse(session.selectReply(source.id))
    }

    func testLongQuoteLeavesUserTextIntact() throws {
        let quote = ChatMessage.Quote(id: UUID(), text: String(repeating: "가", count: 1_100))
        let text = try XCTUnwrap(ChatMessage(author: .user, text: "답장", quote: quote).requestText)
        XCTAssertEqual(text.unicodeScalars.count, 1_000)
        XCTAssertTrue(text.hasSuffix("…\n\n답장"))
        XCTAssertNil(ChatMessage(author: .user, text: String(repeating: "가", count: 1_000), quote: quote).requestText)
    }

    func testEditorKeepsTheCharacterCenteredAndFullyVisible() {
        for size in [CGSize(width: 320, height: 320), CGSize(width: 402, height: 540),
                     CGSize(width: 640, height: 152), CGSize(width: 640, height: 900)] {
            for fraction: CGFloat in [0, 0.5, 1] {
                let layout = ChatCharacterLayout(viewport: size, largeText: false, keyboardProgress: fraction)
                let frame = layout.frame(in: size, editing: true)
                XCTAssertTrue(CGRect(origin: .zero, size: size).contains(frame))
                XCTAssertEqual(frame.midX, size.width / 2, accuracy: 0.001)
                XCTAssertLessThan(frame.midY, size.height / 2)
                XCTAssertGreaterThan(frame.width, 0)
                XCTAssertEqual(frame.height, 2 * frame.width, accuracy: 0.001)
            }
        }
    }

    func testCharacterReturnsToIdleWithoutRestartingTheLoop() {
        var pose = CharacterPose()
        for _ in 0..<90 { pose.advance(dt: 1 / 30, speaking: false) }
        let start = pose.time
        pose.advance(dt: 1 / 30, speaking: true)
        XCTAssertGreaterThan(pose.speech, 0)
        XCTAssertLessThan(pose.speech, 1)
        for _ in 0..<14 { pose.advance(dt: 1 / 30, speaking: true) }
        XCTAssertGreaterThan(pose.speech, 0.99)
        for _ in 0..<15 { pose.advance(dt: 1 / 30, speaking: false) }
        XCTAssertLessThan(pose.speech, 0.01)
        XCTAssertEqual(pose.time, start + 1, accuracy: 0.001)
    }

    func testNaturalSpeechUsesLabTimingAndKoreanLipShapes() {
        let open = CharacterLine("아")
        XCTAssertEqual(CharacterLine.strength, 1.30)
        XCTAssertEqual(CharacterLine.rate, 0.75)
        XCTAssertEqual(open.duration, (146 * 1.19 + 110) / 750, accuracy: 0.0001)
        let nucleus: Float = (146 * 1.19 * 0.376 - 18) / 750
        var mouth = CharacterMouth()
        mouth.advance(open.sample(at: nucleus), dt: 0.25)
        XCTAssertEqual(mouth.shape.y, 0.108 * 1.19, accuracy: 0.0001)
        let openWidth = mouth.shape.x
        mouth.advance(CharacterLine("우").sample(at: nucleus), dt: 0.25)
        XCTAssertGreaterThan(mouth.shape.z, 0.99)
        XCTAssertLessThan(mouth.shape.x, openWidth)
        for syllable in ["마", "바", "파"] {
            mouth.advance(CharacterLine(syllable).sample(at: 0.01), dt: 1 / 30)
            XCTAssertEqual(mouth.shape.y, 0)
        }
        let phrase = CharacterLine("아! 아")
        XCTAssertEqual(phrase.sample(at: 0.43), .zero)
        XCTAssertEqual(phrase.sample(at: phrase.duration), .zero)
        XCTAssertEqual(CharacterLine("한").duration, CharacterLine("한").duration)
    }

    func testCalmIdleSpacesAccentsAndCancelsForSpeech() {
        var idle = CharacterIdle()
        var seen = [CharacterIdle.Accent]()
        var previous = 0
        for frame in 1...4800 {
            let last = idle.accent
            idle.advance(dt: 1 / 30, speaking: false)
            if let next = idle.accent, last == nil {
                let interval = Float(frame - previous) / 30
                XCTAssertTrue(seen.isEmpty ? (12...13).contains(interval) : (16...25).contains(interval))
                XCTAssertNotEqual(next, seen.last)
                previous = frame
                seen.append(next)
                if seen.count == 6 { break }
            }
        }
        XCTAssertEqual(seen.count, 6)
        XCTAssertEqual(Set(seen.prefix(3)), Set(CharacterIdle.Accent.allCases))
        XCTAssertEqual(Set(seen.suffix(3)), Set(CharacterIdle.Accent.allCases))
        idle.advance(dt: 1 / 30, speaking: true)
        XCTAssertNil(idle.accent)
        XCTAssertEqual(idle.thought, .zero)
        XCTAssertEqual(idle.gesture.arms, .zero)
    }

    func testTidyKeepsBothCuffsAtTheirWrist() {
        for side: Float in [-1, 1] {
            for frame in 0...30 {
                let g = CharacterGesture.sample(.tidy, at: Float(frame) / 30, side: side, twice: true, strength: 1)
                var data = Array(repeating: SIMD4<Float>.zero, count: CharacterPose.uniformCount)
                g.writeArms(to: &data, spine: matrix_identity_float4x4)
                func bone(_ index: Int) -> simd_float4x4 {
                    let i = 26 + (side < 0 ? 0 : 16) + index * 4
                    return simd_float4x4(data[i], data[i + 1], data[i + 2], data[i + 3])
                }
                let elbow = SIMD4<Float>(side * 0.686, 2.766, 0.043, 1)
                let wrist = SIMD4<Float>(side * 0.814, 2.18, 0.141, 1)
                XCTAssertLessThan(simd_distance(bone(0) * elbow, bone(2) * elbow), 0.0001)
                XCTAssertLessThan(simd_distance(bone(2) * wrist, bone(3) * wrist), 0.0001)
                if frame == 15 { XCTAssertGreaterThan((bone(3) * wrist).y, 2.8) }
                if frame == 0 || frame == 30 { XCTAssertEqual(bone(3) * wrist, wrist) }
            }
        }
    }

    func testHairCanExtendBeyondTheLayoutWithoutChangingCharacterScale() {
        // The double buns reach x = ±1.95 and y = 3.28 in the full listening tilt.
        XCTAssertGreaterThan(CharacterProjection.halfWidth, 1.95)
        XCTAssertGreaterThan(CharacterProjection.halfHeight, 3.28)
        let scale = CharacterProjection.scale
        XCTAssertEqual(CharacterProjection.halfWidth / Float(scale.width), 1.59, accuracy: 0.0001)
        XCTAssertEqual(CharacterProjection.halfHeight / Float(scale.height), 3.18, accuracy: 0.0001)

        let size = CGSize(width: 402, height: 695)
        let portrait = ChatCharacterLayout.portrait(in: size)
        let editor = ChatCharacterLayout(viewport: size, largeText: false, keyboardProgress: 0)
            .frame(in: size, editing: true)
        let full = CharacterProjection(frame: portrait, viewportWidth: size.width)
        let wide = CharacterProjection(frame: editor, viewportWidth: size.width)
        let limit = Float(size.width / portrait.width) * 1.59
        var look = CharacterLook()
        for side: Float in [-1, 1] {
            var head = simd_float4x4(simd_quatf(angle: -side * 0.25, axis: [0, 0, 1]))
            head.columns.3.x = side * 0.52 - head.columns.1.x * 4.92
            for (cut, reach) in [Float(1.72), 1.64, 1.95, 1.64].enumerated() {
                look.cut = cut
                XCTAssertEqual(wide.offset(head: head, look: look), 0)
                XCTAssertEqual(full.offset(head: matrix_identity_float4x4, look: look), 0)
                XCTAssertLessThan(reach + side * full.offset(head: head, look: look), limit)
            }
        }
    }

    func testCharacterLabGeometryAndPipeline() throws {
        let data = try XCTUnwrap(NSDataAsset(name: "CharacterMesh", bundle: .main)).data
        let device = try XCTUnwrap(MTLCreateSystemDefaultDevice())
        let resources = try CharacterResources(device: device, compressed: data)
        var look = CharacterLook()
        var masks = Set<UInt32>()
        for person in CharacterLook.Person.allCases {
            look.person = person
            for cut in person.cuts.indices {
                look.cut = cut
                for outfit in CharacterLook.Outfit.allCases {
                    look.outfit = outfit
                    XCTAssertTrue(masks.insert(look.mask).inserted)
                    let visible = resources.parts.filter { $0.mask & look.mask != 0 }
                    XCTAssertGreaterThan(visible.count, 3)
                    XCTAssertTrue(visible.contains { $0.mask == 3 << (look.hairIndex * 2) })
                }
            }
        }
        XCTAssertEqual(masks.count, 16)
    }

    func testCharacterEditsKeepIndependentStylesAndRoundTrip() throws {
        var look = CharacterLook()
        look.cut = 2
        look.person = .man
        look.cut = 3
        look.outfit = .knit
        look.clothColor = CharacterLook.knits[4]
        look.outfit = .suit
        XCTAssertEqual(look.clothColor, CharacterLook.suits[0])
        var restored = CharacterLook(saved: look.saved)
        XCTAssertEqual(look, restored)
        // Previously saved styles can include the retired filter setting.
        var legacy = try XCTUnwrap(JSONSerialization.jsonObject(with: look.saved) as? [String: Any])
        legacy["effect"] = "glass"
        XCTAssertEqual(CharacterLook(saved: try JSONSerialization.data(withJSONObject: legacy)), look)
        restored.outfit = .knit
        restored.person = .woman
        XCTAssertEqual(restored.clothColor, CharacterLook.knits[4])
        XCTAssertEqual(restored.cut, 2)
        XCTAssertEqual(CharacterLook(saved: Data([123])), CharacterLook())
    }

    func testSummarySampleTogglesOnlyTheChosenTask() {
        var sample = SampleDay()
        sample.toggle(.design)
        XCTAssertEqual(sample.remaining, 1)
        sample.toggle(.slides)
        XCTAssertEqual(sample.remaining, 0)
        sample.toggle(.design)
        XCTAssertEqual(sample.done, [.slides])
        XCTAssertEqual(ChatSummaryStyle.allCases, [.focus, .day, .work, .off])
    }

    func testDrawerFollowsFingerAndProjectsReleaseVelocity() {
        let drawer = ChatDrawerMotion(availableWidth: 402)
        XCTAssertEqual(drawer.width, 324)
        XCTAssertEqual(ChatDrawerMotion(availableWidth: 768).width, 328)
        XCTAssertFalse(drawer.accepts(CGSize(width: 8, height: 14), from: 0))
        XCTAssertFalse(drawer.accepts(CGSize(width: -18, height: 1), from: 0))
        XCTAssertTrue(drawer.accepts(CGSize(width: 18, height: -5), from: 0))
        XCTAssertTrue(drawer.accepts(CGSize(width: -18, height: 1), from: 1))
        XCTAssertEqual(drawer.progress(from: 0.7, dx: -81), 0.45, accuracy: 0.001)
        XCTAssertEqual(drawer.progress(from: 0.8, dx: 250), 1)
        XCTAssertEqual(drawer.progress(from: 0.2, dx: -250), 0)
        XCTAssertFalse(drawer.shouldOpen(at: 0.45, velocity: 0))
        XCTAssertTrue(drawer.shouldOpen(at: 0.50, velocity: 0))
        XCTAssertTrue(drawer.shouldOpen(at: 0.25, velocity: 200))
        XCTAssertFalse(drawer.shouldOpen(at: 0.75, velocity: -200))
    }

    func testTypingIndicatorWaitsAndStaggersThreeDots() {
        XCTAssertEqual(ChatTyping.delay, .milliseconds(500))
        for dot in 0..<3 {
            let start = Double(dot) * 0.12
            XCTAssertEqual(ChatTyping.offset(dot: dot, elapsed: start), 0)
            XCTAssertEqual(ChatTyping.offset(dot: dot, elapsed: start + 0.18), -3, accuracy: 0.001)
            XCTAssertEqual(ChatTyping.offset(dot: dot, elapsed: start + 0.46), 0)
            XCTAssertEqual(ChatTyping.offset(dot: dot, elapsed: start + 0.78), -3, accuracy: 0.001)
        }
    }

    func testReplyRespectsReadingAndDragBeforeShowingLatestButton() {
        var follow = ChatFollow()
        follow.observe(.init(points: 120))
        XCTAssertTrue(follow.shouldFollow(.assistant), "Content resizing is not user scrolling")
        follow.observe(.init(points: 2))
        XCTAssertTrue(follow.shouldFollow(.assistant))
        follow.interacting = true
        XCTAssertFalse(follow.shouldFollow(.user))
        XCTAssertFalse(follow.shouldFollow(.assistant))
        follow.observe(.init(points: 17))
        follow.interacting = false
        XCTAssertFalse(follow.shouldFollow(.assistant))
        XCTAssertFalse(follow.showLatest)
        XCTAssertTrue(follow.shouldFollow(.user))
        follow.observe(.init(points: 55))
        XCTAssertTrue(follow.showLatest)
        follow.observe(.init(points: 8))
        XCTAssertFalse(follow.showLatest)
        XCTAssertFalse(follow.shouldFollow(.assistant))
        follow.observe(.init(points: 4))
        XCTAssertTrue(follow.shouldFollow(.assistant))
    }

    func testEmailStepStaysLocalAndBackKeepsOnlyAddress() async {
        script.reset([.http(401), .http(401)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.email = "  "
        XCTAssertFalse(session.preparePasswordEntry())
        XCTAssertNotNil(session.errorMessage)

        session.email = " a@example.invalid "
        XCTAssertTrue(session.preparePasswordEntry())
        XCTAssertNil(session.errorMessage)
        XCTAssertEqual(script.calls.map(\.route), ["GET /auth/me"])
        session.passphrase = UUID().uuidString
        await session.authenticate()
        XCTAssertNotNil(session.errorMessage)

        session.resetAuthEntry()
        XCTAssertEqual(session.email, "a@example.invalid")
        XCTAssertTrue(session.passphrase.isEmpty)
        XCTAssertNil(session.errorMessage)
        session.toggleAuthMode()
        XCTAssertTrue(session.preparePasswordEntry())
        XCTAssertEqual(session.screen, .signup)
        XCTAssertEqual(script.calls.map(\.route), ["GET /auth/me", "POST /auth/login"])
    }

    func testSignUpDuplicateAndCredentialErrors() async {
        script.reset([.http(401), .http(409, #"{"detail":"이미 가입한 이메일입니다."}"#),
                      .http(422), .http(201, member), .http(401), .http(200, member)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.toggleAuthMode()
        session.email = "A@example.invalid"
        let input = " " + UUID().uuidString + " "
        session.passphrase = input
        await session.authenticate()
        XCTAssertEqual(session.screen, .signup)
        XCTAssertEqual(session.errorMessage, "이미 가입한 이메일입니다.")
        await session.authenticate()
        XCTAssertNotNil(session.errorMessage)
        XCTAssertTrue(session.passphrase == input)
        await session.authenticate()
        XCTAssertEqual(session.screen, .login)
        XCTAssertNil(session.member)
        XCTAssertNotNil(session.notice)
        XCTAssertEqual(session.email, "a@example.invalid")
        XCTAssertTrue(session.passphrase.isEmpty)
        session.passphrase = input
        await session.authenticate()
        XCTAssertEqual(session.screen, .login)
        XCTAssertNotNil(session.errorMessage)
        await session.authenticate()
        XCTAssertEqual(session.screen, .chat)
        XCTAssertTrue(session.passphrase.isEmpty)
        XCTAssertEqual(script.calls.map(\.route), ["GET /auth/me", "POST /auth/signup", "POST /auth/signup",
                                                    "POST /auth/signup", "POST /auth/login", "POST /auth/login"])
        for call in script.calls.dropFirst() {
            XCTAssertTrue(call.fields?["password"] == input)
            XCTAssertEqual(call.fields?.count, 2)
            XCTAssertNotNil(call.fields?["email"])
        }
    }

    func testChatPayloadDuplicateSubmitAndLogout() async throws {
        script.reset([.http(401), .http(200, member), .http(200, member),
                      .http(200, #"{"reply":"반가워요!"}"#), .http(204), .http(401)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.email = "a@example.invalid"
        session.passphrase = UUID().uuidString
        await session.authenticate()
        await session.restore()
        XCTAssertEqual(session.screen, .chat)
        session.draft = "  안녕\n"
        let sent = try XCTUnwrap(session.send())
        XCTAssertNil(session.send())
        XCTAssertTrue(session.isSending)
        await sent.value
        XCTAssertEqual(session.messages.map(\.text), ["안녕", "반가워요!"])
        XCTAssertFalse(session.isSending)
        await session.logout()
        XCTAssertEqual(session.screen, .login)
        XCTAssertNil(session.member)
        XCTAssertTrue(session.messages.isEmpty && session.draft.isEmpty)
        await session.restore()
        XCTAssertEqual(session.screen, .login)
        let calls = script.calls
        XCTAssertEqual(calls.map(\.route), ["GET /auth/me", "POST /auth/login", "GET /auth/me",
                                            "POST /chat", "POST /auth/logout", "GET /auth/me"])
        XCTAssertEqual(calls.first(where: { $0.route == "POST /chat" })?.fields, ["message": "안녕"])
        XCTAssertTrue(calls.filter { $0.route != "POST /chat" && $0.route != "POST /auth/login" }
            .allSatisfy { $0.fields == nil })
    }

    // URLProtocol replaces Foundation's HTTP handler. Exercise the real cookie
    // machinery separately, using only a temporary listener on simulator loopback.
    func testLoginCookieChatAndLogout() async throws {
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any)
        let listener = try NWListener(using: parameters)
        defer { listener.cancel() }
        let queue = DispatchQueue(label: "HeartsTests.loopback")
        let fixture = member
        // __Host- and Secure require HTTPS. Use a test-only cookie on HTTP loopback.
        let cookie = "loopback_session=\(UUID().uuidString)"
        let attributes = "Path=/; HttpOnly; SameSite=Strict"
        listener.newConnectionHandler = { connection in
            connection.start(queue: queue)
            connection.receive(minimumIncompleteLength: 1, maximumLength: 16384) { data, _, _, _ in
                let headers = String(decoding: data ?? Data(), as: UTF8.self).components(separatedBy: "\r\n")
                let request = headers.first ?? ""
                let authenticated = headers.contains { $0.lowercased().hasPrefix("cookie:") && $0.contains(cookie) }
                var body = fixture
                var status = "200 OK"
                var extra = ""
                if request.hasPrefix("POST /auth/login ") {
                    extra = "Set-Cookie: \(cookie); Max-Age=43200; \(attributes)\r\n"
                } else if !authenticated {
                    status = "401 Unauthorized"
                    body = ""
                } else if request.hasPrefix("POST /auth/logout ") {
                    status = "204 No Content"
                    extra = "Set-Cookie: \(cookie); Max-Age=0; \(attributes)\r\n"
                    body = ""
                } else if request.hasPrefix("POST /chat ") {
                    body = #"{"reply":"확인"}"#
                }
                let packet = "HTTP/1.1 \(status)\r\n\(extra)Content-Length: \(body.utf8.count)\r\nConnection: close\r\n\r\n\(body)"
                connection.send(content: Data(packet.utf8), completion: .contentProcessed { _ in connection.cancel() })
            }
        }
        let port: NWEndpoint.Port = try await withCheckedThrowingContinuation { continuation in
            listener.stateUpdateHandler = { state in
                switch state {
                case .ready:
                    listener.stateUpdateHandler = nil
                    continuation.resume(returning: listener.port!)
                case .failed(let error):
                    listener.stateUpdateHandler = nil
                    continuation.resume(throwing: error)
                default: break
                }
            }
            listener.start(queue: queue)
        }
        let address = URL(string: "http://127.0.0.1:\(port)")!
        let api = HeartsAPI(environment: .init(baseURL: address, expiresAt: .distantFuture),
                            configuration: .ephemeral)
        let credentials = Credentials(email: "a@example.invalid", passphrase: UUID().uuidString)
        let signedIn = try await api.login(credentials)
        let current = try await api.me()
        XCTAssertEqual(current, signedIn)
        let reply = try await api.chat("안녕")
        XCTAssertFalse(reply.isEmpty)
        try await api.logout()
        do {
            _ = try await api.me()
            XCTFail("Logout did not clear the cookie")
        } catch HeartsError.http(401, _) {}
    }

    func testChatFailuresKeepDraftWithoutRetries() async {
        let failures: [LabStub.Response] = [
            .http(422), .http(429, #"{"detail":"오늘 한도를 초과했어요."}"#),
            .http(500), .http(502, "<html>bad gateway</html>"), .http(503), .http(504),
            .failure(.timedOut), .failure(.notConnectedToInternet), .http(200, #"{"reply":"  "}"#)
        ]
        script.reset([.http(200, member)] + failures)
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        let text = "  다시 보내기  "
        session.draft = text
        for i in failures.indices {
            await session.send()?.value
            XCTAssertFalse(session.isSending)
            XCTAssertEqual(session.draft, text)
            XCTAssertTrue(session.messages.isEmpty)
            XCTAssertEqual(session.screen, .chat)
            XCTAssertNotNil(session.errorMessage)
            XCTAssertEqual(script.calls.count, i + 2)
            if i == 1 { XCTAssertEqual(session.errorMessage, "오늘 한도를 초과했어요.") }
            if i == 3 { XCTAssertTrue(session.errorMessage?.contains("502") == true) }
        }
    }

    func testRestoreRetryAndExpiredSession() async {
        script.reset([.failure(.notConnectedToInternet), .http(200, member),
                      .http(503), .http(200, member), .http(401)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        guard case .unavailable = session.screen else { return XCTFail("Expected retry") }
        await session.restore()
        session.draft = "임시 입력"
        await session.restore()
        guard case .unavailable = session.screen else { return XCTFail("Expected retry") }
        XCTAssertNotNil(session.member)
        await session.restore()
        XCTAssertEqual(session.draft, "임시 입력")
        await session.restore()
        XCTAssertEqual(session.screen, .login)
        XCTAssertTrue(session.draft.isEmpty)
        XCTAssertNil(session.member)
    }

    func testReturnRefreshKeepsChatMountedAndCoalescesDuplicateRequests() async throws {
        script.reset([.http(200, member), .http(200, #"{"reply":"응답"}"#),
                      .http(200, member), .failure(.notConnectedToInternet), .http(401)])
        let session = HeartsSession(api: makeAPI())
        XCTAssertNil(session.refreshOnReturn())
        await session.restore()
        session.draft = "이전 대화"
        await session.send()?.value
        let ids = session.messages.map(\.id)
        session.draft = "쓰고 있던 내용"
        let refresh = try XCTUnwrap(session.refreshOnReturn())
        let duplicate = try XCTUnwrap(session.refreshOnReturn())
        XCTAssertEqual(refresh, duplicate)
        XCTAssertEqual(session.screen, .chat)
        XCTAssertFalse(session.isBusy)
        XCTAssertTrue(session.canSend)
        await refresh.value
        XCTAssertEqual(script.calls.count, 3)
        await session.refreshOnReturn()?.value
        XCTAssertEqual(session.screen, .chat)
        XCTAssertEqual(session.messages.map(\.id), ids)
        XCTAssertEqual(session.draft, "쓰고 있던 내용")
        await session.refreshOnReturn()?.value
        XCTAssertEqual(session.screen, .login)
        XCTAssertNil(session.member)
        XCTAssertTrue(session.draft.isEmpty && session.messages.isEmpty)
    }

    func testReturnValidatesMemberBeforeSendingDraft() async throws {
        script.reset([.http(200, member), .http(200, second)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.draft = "이전 계정의 초안"
        let refresh = try XCTUnwrap(session.refreshOnReturn())
        let send = try XCTUnwrap(session.send())
        XCTAssertTrue(session.isSending)
        await refresh.value
        await send.value
        XCTAssertEqual(script.calls.map(\.route), ["GET /auth/me", "GET /auth/me"])
        XCTAssertEqual(session.screen, .chat)
        XCTAssertTrue(session.messages.isEmpty && session.draft.isEmpty)
        XCTAssertFalse(session.isSending)
    }

    func testReturnDoesNotSupersedeLogout() async throws {
        script.reset([.http(200, member), .http(204)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        let refresh = try XCTUnwrap(session.refreshOnReturn())
        await session.logout()
        await refresh.value
        XCTAssertEqual(session.screen, .login)
        XCTAssertTrue(refresh.isCancelled)
        XCTAssertEqual(script.calls.map(\.route), ["GET /auth/me", "POST /auth/logout"])
    }

    func testChatUnauthorizedAndAccountReplacement() async {
        script.reset([.http(200, member), .http(200, #"{"reply":"확인"}"#), .http(200, second), .http(401)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.draft = "첫 계정"
        await session.send()?.value
        XCTAssertEqual(session.messages.count, 2)
        session.draft = "임시"
        await session.restore()
        XCTAssertTrue(session.draft.isEmpty && session.messages.isEmpty)
        session.draft = "두 번째 계정"
        await session.send()?.value
        XCTAssertEqual(session.screen, .login)
        XCTAssertNil(session.member)
        XCTAssertTrue(session.messages.isEmpty && session.draft.isEmpty)
    }

    func testLogoutCancelsChatAndAllowsManualRetry() async throws {
        script.reset([.http(200, member), .pending, .failure(.timedOut), .http(204), .http(200, second)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.draft = "응답 대기"
        let pending = try XCTUnwrap(session.send())
        for _ in 0..<100 where script.calls.count < 2 {
            try await Task.sleep(for: .milliseconds(10))
        }
        XCTAssertEqual(script.calls.last?.route, "POST /chat")
        await session.logout()
        XCTAssertTrue(pending.isCancelled)
        XCTAssertNil(session.insertedMessageID)
        XCTAssertNotNil(session.logoutFailure)
        XCTAssertEqual(session.screen, .chat)
        await session.logout()
        XCTAssertNil(session.logoutFailure)
        XCTAssertEqual(session.screen, .login)
        session.email = "b@example.invalid"
        session.passphrase = UUID().uuidString
        await session.authenticate()
        await pending.value
        XCTAssertEqual(session.member?.email, "b@example.invalid")
        XCTAssertTrue(session.messages.isEmpty && session.draft.isEmpty)
    }

    func testInputLimitsAndRetiredServerPreventRequests() async {
        script.reset([.http(200, member)])
        let session = HeartsSession(api: makeAPI())
        await session.restore()
        session.draft = " \n  "
        XCTAssertNil(session.send())
        session.draft = String(repeating: "가", count: 1_001)
        XCTAssertNil(session.send())
        let api = makeAPI()
        for credentials in [
            Credentials(email: "a@example.invalid", passphrase: "short"),
            Credentials(email: "a@example.invalid", passphrase: String(repeating: "a", count: 129)),
            Credentials(email: String(repeating: "a", count: 8192), passphrase: UUID().uuidString)
        ] {
            do { _ = try await api.signUp(credentials); XCTFail("Unexpected request") } catch {}
        }
        let closed = HeartsSession(api: makeAPI(expiry: .distantPast))
        await closed.restore()
        guard case .unavailable = closed.screen else { return XCTFail("Retired server is blocked") }
        XCTAssertEqual(script.calls.count, 1)
    }
}

final class CharacterPlaybackTests: XCTestCase {
    private func turn(_ message: ChatMessage, toward: SIMD2<Float> = [1, 0.8]) -> CharacterTurn {
        CharacterTurn(last: message, insertedID: message.id, waiting: message.author == .user, toward: toward)
    }

    private func sample(_ playback: inout CharacterPlayback, frames: Int = 1, fps: Int = 30) -> [SIMD4<Float>] {
        for _ in 0..<frames { playback.advance(dt: 1 / Float(fps)) }
        var data = Array(repeating: SIMD4<Float>.zero, count: CharacterPose.uniformCount)
        playback.pose.write(to: &data, male: false)
        return data
    }

    func testEyesLeadHeadThenTorsoAndArmJoints() {
        for fps in [15, 24, 30, 60] {
            let halfway = halfwayFrames(fps: fps)
            XCTAssertTrue(halfway.allSatisfy { $0 > 0 }, "\(fps) fps \(halfway)")
            XCTAssertTrue(zip(halfway, halfway.dropFirst()).allSatisfy { $0 < $1 }, "\(fps) fps \(halfway)")
        }
    }

    func testVariableFrameIntervalsKeepTheSameHeadHandsAndMouth() {
        var display = CharacterPlayback(), reference = CharacterPlayback()
        for message in [ChatMessage(author: .user, text: "알려 줘"),
                        ChatMessage(author: .assistant, text: "몇 분 전에 알려 드릴까요?")] {
            display.update(turn(message), still: false)
            reference.update(turn(message), still: false)
            // The same elapsed time with a mix of 60, 30, 24, 15 fps and a 100 ms hitch.
            for ticks in [2, 4, 5, 8, 12, 4, 2, 8, 12, 4, 5, 12, 8, 4, 2, 12] {
                let actual = sample(&display, fps: 120 / ticks)
                let expected = sample(&reference, frames: ticks, fps: 120)
                for slot in [0, 2, 4, 6, 9, 22, 23, 24, 42, 50, 54] {
                    XCTAssertLessThan(simd_distance(actual[slot], expected[slot]), 0.0001, "slot \(slot)")
                }
            }
        }
    }

    func testReadingToReplyDoesNotSnapTheHeadToCenter() {
        var player = CharacterPlayback()
        player.update(turn(ChatMessage(author: .user, text: "언제야?")), still: false)
        var yaw = sample(&player, frames: 10)[6].x
        XCTAssertGreaterThan(yaw, 0.17)
        player.update(turn(ChatMessage(author: .assistant, text: "네 시예요.")), still: false)
        for _ in 0..<12 {
            let next = sample(&player)[6].x
            XCTAssertLessThan(abs(next - yaw), 0.055)
            yaw = next
        }
        XCTAssertLessThan(abs(yaw), 0.07)
    }

    func testBothHandsLowerGraduallyWhenInterruptedMidBrush() {
        for side: Float in [-1, 1] {
            var pose = CharacterPose()
            var u = Array(repeating: SIMD4<Float>.zero, count: CharacterPose.uniformCount)
            func hand() -> SIMD4<Float> {
                pose.write(to: &u, male: false)
                let i = u[25].x == 0 ? 0 : (side < 0 ? 38 : 54)
                return simd_float4x4(u[i], u[i+1], u[i+2], u[i+3]) * SIMD4(side * 0.86, 2, 0.156, 1)
            }
            let brush = CharacterGesture.sample(.tidy, at: 0.5, side: side, twice: true, strength: 1)
            for _ in 0..<30 { pose.advance(dt: 1 / 30, speaking: false, reaction: brush) }
            var last = hand()
            XCTAssertGreaterThan(last.y, 2.8)
            pose.beginTurn()
            for frame in 1...30 {
                let reading = CharacterGesture.waiting(at: Float(frame) / 30, toward: [1, 0.8])
                pose.advance(dt: 1 / 30, speaking: false, reaction: reading)
                let next = hand()
                XCTAssertLessThan(simd_distance(next, last), 0.29)
                last = next
            }
            XCTAssertLessThan(last.y, 2.2)
        }
    }

    func testFrameRateFollowsGestureBlinkAndLongWait() {
        var player = CharacterPlayback()
        XCTAssertEqual(player.frameRate, 15)
        player.update(turn(ChatMessage(author: .user, text: "확인해 줘")), still: false)
        XCTAssertEqual(player.frameRate, 60)
        _ = sample(&player, frames: 30)
        XCTAssertEqual(player.frameRate, 30)
        _ = sample(&player, frames: 30)
        XCTAssertEqual(player.frameRate, 15)
        _ = sample(&player, frames: 23)
        XCTAssertEqual(player.frameRate, 60)
        _ = sample(&player, frames: 10)
        XCTAssertEqual(player.frameRate, 15)
        player.update(turn(ChatMessage(author: .assistant, text: "확인 중이에요.")), still: false)
        XCTAssertEqual(player.frameRate, 60)
    }

    func testPowerAndThermalLimitsCapEvenFastReactions() {
        XCTAssertEqual(CharacterPlayback.frameLimit(lowPower: false, thermal: .nominal), 60)
        XCTAssertEqual(CharacterPlayback.frameLimit(lowPower: true, thermal: .fair), 30)
        XCTAssertEqual(CharacterPlayback.frameLimit(lowPower: false, thermal: .serious), 30)
        XCTAssertEqual(CharacterPlayback.frameLimit(lowPower: false, thermal: .critical), 15)
    }

    func testOpeningEmptyConversationEasesOutOfNodsAndKeepsTheSleeveBrush() {
        let open = CharacterTurn(last: nil, insertedID: nil, waiting: false, toward: .zero, engaged: true)
        var home = CharacterPlayback()
        var tested = Set<CharacterIdle.Accent>()
        // A shuffled group contains exactly one of each accent. Open a copy
        // mid-gesture so the original group can continue in any order.
        for _ in 0..<(90 * 30) {
            home.advance(dt: 1 / 30)
            guard let accent = home.pose.idle.accent, home.pose.idle.elapsed > 0.52,
                  tested.insert(accent).inserted else { continue }
            var zoom = home
            zoom.update(open, still: false)
            zoom.advance(dt: 0.1)
            if accent == .tidy {
                XCTAssertEqual(zoom.pose.idle.accent, .tidy)
            } else {
                XCTAssertNil(zoom.pose.idle.accent)
                XCTAssertEqual(zoom.frameRate, 60)
            }
            if tested.count == 3 { break }
        }
        XCTAssertEqual(tested, Set(CharacterIdle.Accent.allCases))
    }

    private func halfwayFrames(fps: Int) -> [Int] {
        var player = CharacterPlayback()
        let sent = turn(ChatMessage(author: .user, text: "확인해 줘"))
        // Half the initial gaze and yaw targets, then each joint's own bend.
        let half: [Float] = [0.50, 0.095, 0.038, 0.047, 0.099, 0.023]
        var halfway = Array(repeating: 0, count: 6)
        for frame in 1...fps {
            player.update(sent, still: false) // SwiftUI may update at every frame.
            let u = sample(&player, fps: fps)
            func bone(_ i: Int) -> simd_float4x4 { simd_float4x4(u[i], u[i + 1], u[i + 2], u[i + 3]) }
            let torso = bone(0)
            let upper = torso.inverse * bone(42)
            let lower = torso.inverse * bone(50)
            let hand = bone(50).inverse * bone(54)
            let positions = [u[9].x, u[6].x, u[2].x, upper.columns.2.y, lower.columns.2.y, -hand.columns.0.y]
            for i in halfway.indices where halfway[i] == 0 && positions[i] >= half[i] { halfway[i] = frame }
            XCTAssertEqual(u[22].y, 0)
        }
        return halfway
    }

    func testWaitingLooksAtCaptionOnlyOnceAndSettlesWithoutNodding() {
        let message = ChatMessage(author: .user, text: "확인해 줘")
        var player = CharacterPlayback()
        player.update(turn(message), still: false)
        XCTAssertGreaterThan(sample(&player, frames: 6)[9].x, 0.85)
        player.update(turn(message, toward: [0, 0.95]), still: false)
        XCTAssertGreaterThan(sample(&player, fps: 60)[9].x, 0.70)
        let portrait = sample(&player, frames: 9, fps: 60)
        XCTAssertEqual(portrait[9].x, 0, accuracy: 0.01)
        XCTAssertGreaterThan(portrait[9].y, 0.9)
        XCTAssertLessThan(sample(&player, frames: 19)[9].y, -0.7)
        for _ in 0..<24 {
            player.update(turn(message), still: false)
            let rest = sample(&player, frames: 30)
            XCTAssertEqual(rest[9].y, 0, accuracy: 0.001)
            XCTAssertEqual(rest[24].x, 0)
            XCTAssertLessThan(abs(rest[6].y), 0.015)
            XCTAssertEqual(rest[22].y, 0)
        }
    }

    func testQuestionHoldsAfterLipClosureAndReturnsWithoutReplay() {
        let question = ChatMessage(author: .assistant, text: "네 시로 옮길까요?")
        let line = CharacterLine(question.text)
        let statement = CharacterLine("네 시로 옮길까요.")
        XCTAssertTrue(line.isQuestion)
        XCTAssertTrue(CharacterLine("  괜찮아요？  ").isQuestion)
        for text in ["네 시로 옮겼어요.", "“언제?”", "‘지금’이 맞아요?", "첫 문장. 다음?", "???", "🙂?"] {
            XCTAssertFalse(CharacterLine(text).isQuestion, text)
        }
        var player = CharacterPlayback()
        let reply = turn(question)
        player.update(reply, still: false)
        let end = Int(ceil(line.speechEnd * 30))
        for frame in 1...end {
            let t = Float(frame) / 30
            XCTAssertEqual(line.sample(at: t), statement.sample(at: t))
        }
        let held = sample(&player, frames: end + 15)
        XCTAssertGreaterThan(abs(held[4].y), 0.15)
        XCTAssertGreaterThan(abs(held[24].z), 0.03)
        XCTAssertLessThan(held[22].y, 0.0071)
        let rest = sample(&player, frames: 39)
        XCTAssertLessThan(abs(rest[4].y), 0.015)
        XCTAssertEqual(rest[24].z, 0, accuracy: 0.001)
        player.update(reply, still: false)
        XCTAssertEqual(sample(&player, frames: 9)[9].z, 0, accuracy: 0.001)
        player.update(turn(ChatMessage(author: .assistant, text: question.text)), still: false)
        XCTAssertGreaterThan(sample(&player, frames: 9)[9].z, 0.8)
    }

    func testInterruptAndRollbackDoNotResumeTheOldReply() {
        let previous = ChatMessage(author: .assistant, text: "네 시로 옮길까요?")
        var player = CharacterPlayback()
        player.update(turn(previous), still: false)
        XCTAssertGreaterThan(sample(&player, frames: 45)[9].z, 0.8)
        player.update(turn(ChatMessage(author: .user, text: "그대로 둬")), still: false)
        let redirected = sample(&player, frames: 5)
        XCTAssertLessThan(redirected[22].y, 0.0071)
        XCTAssertGreaterThan(redirected[9].x, 0.9)
        let rollback = CharacterTurn(last: previous, insertedID: nil, waiting: false, toward: .zero)
        XCTAssertNil(rollback.reply)
        XCTAssertTrue(rollback.inConversation)
        player.update(rollback, still: false)
        let rest = sample(&player, frames: 24)
        XCTAssertEqual(rest[9].z, 0, accuracy: 0.001)
        XCTAssertEqual(rest[24].z, 0, accuracy: 0.001)
        XCTAssertLessThan(abs(rest[4].y), 0.015)
    }

    func testNoRandomAcknowledgementInAnOpenConversationOrAfterAnError() {
        let empty = CharacterTurn(last: nil, insertedID: nil, waiting: false, toward: .zero, engaged: true)
        XCTAssertTrue(empty.inConversation)
        var idle = CharacterIdle()
        var tidied = false
        for _ in 0..<3600 {
            idle.advance(dt: 1 / 30, speaking: false, inConversation: empty.inConversation)
            if let accent = idle.accent {
                XCTAssertEqual(accent, .tidy)
                tidied = true
            }
        }
        XCTAssertTrue(tidied)
    }

    func testSuccessTextAloneDoesNotTriggerANodOrSmile() {
        let answer = ChatMessage(author: .assistant, text: "네 시로 옮겼어요.")
        var player = CharacterPlayback()
        player.update(turn(answer), still: false)
        for _ in 0..<90 {
            let u = sample(&player)
            XCTAssertEqual(u[24].x, 0)
            XCTAssertLessThan(abs(u[6].y), 0.06)
            XCTAssertLessThan(abs(u[4].y), 0.06)
        }
    }

    func testStillModeConsumesNewTurnsAndClearsThePose() {
        var player = CharacterPlayback()
        let answer = turn(ChatMessage(author: .assistant, text: "어때요?"))
        player.update(answer, still: false)
        _ = sample(&player, frames: 20)
        player.update(answer, still: true)
        XCTAssertEqual(player.pose.time, 0)
        let sent = turn(ChatMessage(author: .user, text: "괜찮아"))
        for current in [sent, answer] {
            player.update(current, still: true)
            player.update(current, still: false)
            let pose = sample(&player, frames: 9)
            XCTAssertEqual(pose[9], .zero)
            XCTAssertEqual(pose[25].x, 0)
            if current.reading != nil {
                XCTAssertEqual(sample(&player, frames: 90)[9], .zero)
            }
        }
    }

    func testBubbleGazeUsesVisibleRowsAndKeyboardCrop() {
        let size = CGSize(width: 402, height: 334)
        let layout = ChatTranscriptLayout(viewport: size, showsSummary: true, largeText: false,
                                          keyboardProgress: 1, bottomInset: 8)
        let frame = layout.character.frame(in: size, editing: false)
        func direction(y: CGFloat) -> SIMD2<Float> {
            layout.readingDirection(from: frame, to: CGRect(x: 204, y: y, width: 169, height: 46))
        }
        XCTAssertEqual(direction(y: 0), .zero)
        XCTAssertLessThan(direction(y: layout.summaryHeight).y, 0)
        XCTAssertGreaterThan(direction(y: size.height - 60).y, 0)
        XCTAssertGreaterThan(direction(y: size.height - 60).x, 0.9)
        XCTAssertGreaterThan(direction(y: size.height - 30).x, 0.9)
        XCTAssertEqual(direction(y: size.height), .zero)
    }
}
