import MetalKit
import simd

/// The layout and touch target stay at 240 x 480. The transparent Metal
/// surface extends past them so tilted hair can draw outside that rectangle.
struct CharacterProjection: Equatable {
    static let layout = CGSize(width: 240, height: 480)
    static let drawable = CGSize(width: 608, height: 1_008)
    static let scale = CGSize(width: drawable.width / (2 * layout.width),
                              height: drawable.height / (2 * layout.height))
    static let halfWidth = Float(1.59 * scale.width)
    static let halfHeight = Float(3.18 * scale.height)

    /// The reference surface contains a 480 px wide model plus space for
    /// hair. Increase both dimensions together, keeping that framing intact.
    static func surfaceSize(width: CGFloat, displayScale: CGFloat) -> CGSize {
        let ratio = width * displayScale / (2 * layout.width)
        // Keep the small home surface, and bound the largest 4x MSAA target.
        let factor = min(2.75, max(1, (ratio * 4).rounded(.up) / 4))
        return CGSize(width: drawable.width * factor, height: drawable.height * factor)
    }

    private let left: Float
    private let right: Float

    init(frame: CGRect, viewportWidth: CGFloat) {
        let unitsPerPoint = 3.18 / max(1, frame.width)
        left = Float(frame.midX * unitsPerPoint)
        right = Float((viewportWidth - frame.midX) * unitsPerPoint)
    }

    /// Only the actual screen edge needs camera tracking. The buns sit above
    /// the crown and sweep a larger arc than the other three hairstyles.
    func offset(head: simd_float4x4, look: CharacterLook) -> Float {
        guard look.person == .woman, min(left, right) < Self.halfWidth else { return 0 }
        let buns = look.cut == 2
        let radius: Float = buns ? 1.33 : 1.24
        let center = head.columns.3.x + head.columns.1.x * (buns ? 5.55 : 4.92)
        return max(0, radius - left - center) - max(0, radius - right + center)
    }
}

/// A single immutable shared vertex/index buffer. Each set of indices names
/// the hair and outfit combinations in which that part is visible.
struct CharacterMesh: Sendable {
    struct Part: Sendable {
        let mask: UInt32
        let baseVertex: Int
        let indexOffset: Int
        let indexCount: Int
    }

    let bytes: Data
    let vertexOffset: Int
    let parts: [Part]

    init(compressed: Data) throws {
        let raw = try (compressed as NSData).decompressed(using: .zlib) as Data
        func field(_ n: Int) -> Int {
            raw.withUnsafeBytes { Int($0.loadUnaligned(fromByteOffset: n * 4, as: UInt32.self)) }
        }
        guard raw.count >= 8, field(0) == 2, (1...256).contains(field(1)) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let count = field(1)
        let header = 8 + count * 12
        guard raw.count >= header else { throw CocoaError(.fileReadCorruptFile) }
        var indexOffset = header
        for n in 0..<count { indexOffset += field(3 + n * 3) * 20 }
        var base = 0
        var parts = [Part]()
        for n in 0..<count {
            let mask = UInt32(field(2 + n * 3))
            let vertices = field(3 + n * 3)
            let indices = field(4 + n * 3)
            guard vertices > 0, vertices <= 65535, indices.isMultiple(of: 3),
                  indexOffset + 2 * indices <= raw.count else { throw CocoaError(.fileReadCorruptFile) }
            parts.append(Part(mask: mask, baseVertex: base, indexOffset: indexOffset, indexCount: indices))
            base += vertices
            indexOffset += 2 * indices
        }
        guard indexOffset == raw.count else { throw CocoaError(.fileReadCorruptFile) }
        self.parts = parts
        vertexOffset = header
        bytes = raw
    }
}

// MTLBuffer can be mutated through contents(). Keep it private to this file.
// It is populated once before publication and only bound for GPU reads.
struct CharacterResources: @unchecked Sendable {
    // The shader encodes sRGB before resolving transparent edge samples.
    static let colorFormat: MTLPixelFormat = .bgra8Unorm
    let pipeline: any MTLRenderPipelineState
    let depth: any MTLDepthStencilState
    fileprivate let buffer: any MTLBuffer
    let parts: [CharacterMesh.Part]
    let vertexOffset: Int
    let samples: Int

    init(device: any MTLDevice, compressed: Data) throws {
        let mesh = try CharacterMesh(compressed: compressed)
        let library = try device.makeLibrary(source: CharacterShader.source, options: nil)
        let info = MTLRenderPipelineDescriptor()
        info.vertexFunction = library.makeFunction(name: "characterVertex")
        info.fragmentFunction = library.makeFunction(name: "characterFragment")
        info.colorAttachments[0].pixelFormat = Self.colorFormat
        info.depthAttachmentPixelFormat = .depth32Float
        samples = [4, 2].first { device.supportsTextureSampleCount($0) } ?? 1
        info.rasterSampleCount = samples
        pipeline = try device.makeRenderPipelineState(descriptor: info)
        let depthConfiguration = MTLDepthStencilDescriptor()
        depthConfiguration.depthCompareFunction = .lessEqual
        depthConfiguration.isDepthWriteEnabled = true
        let buffer = mesh.bytes.withUnsafeBytes { bytes in
            device.makeBuffer(bytes: bytes.baseAddress!, length: bytes.count, options: .storageModeShared)
        }
        guard let buffer, let state = device.makeDepthStencilState(descriptor: depthConfiguration) else {
            throw CocoaError(.coderReadCorrupt)
        }
        self.buffer = buffer
        depth = state
        parts = mesh.parts
        vertexOffset = mesh.vertexOffset
    }
}

/// Only the newly inserted row can start a performance. Removing a failed
/// send may reveal an older reply at the end of the transcript.
struct CharacterTurn {
    let id: ChatMessage.ID?
    let reply: ChatMessage?
    let reading: SIMD2<Float>?
    let inConversation: Bool

    init(last: ChatMessage?, insertedID: ChatMessage.ID?, waiting: Bool, toward: SIMD2<Float>, engaged: Bool = false) {
        let current = last?.id == insertedID ? last : nil
        inConversation = last != nil || waiting || engaged
        reply = current?.author == .assistant && !waiting ? current : nil
        reading = current?.author == .user && waiting ? toward : nil
        id = reading == nil ? reply?.id : insertedID
    }
}

/// The Metal view drives a single clock for speech and gestures. No delayed
/// callback can outlive a turn or start a second performance after a resize.
struct CharacterPlayback {
    private(set) var pose = CharacterPose()
    private(set) var id: ChatMessage.ID?
    private var reading: SIMD2<Float>?
    private var focus = SIMD2<Float>.zero
    private var line: CharacterLine?
    private var elapsed: Float = 0
    private var side: Float = -1
    private var inConversation = false

    var frameRate: Int {
        if line != nil { return 60 }
        if reading != nil && elapsed < CharacterGesture.waitingDuration {
            // The initial saccade is faster than the subsequent thinking glance.
            return elapsed < 0.80 ? 60 : max(30, pose.frameRate)
        }
        return pose.frameRate
    }

    static func frameLimit(lowPower: Bool, thermal: ProcessInfo.ThermalState) -> Int {
        switch thermal {
        case .nominal, .fair: lowPower ? 30 : 60
        case .critical: 15
        default: 30
        }
    }

    mutating func update(_ turn: CharacterTurn, still: Bool) {
        // Opening an empty conversation can interrupt a nod even though both
        // message IDs are nil. A sleeve brush can continue through the zoom.
        let interruptIdle = !inConversation && turn.inConversation && pose.idle.isAcknowledging
        inConversation = turn.inConversation
        if still {
            // Consume the glance but remain quietly attentive while waiting.
            id = turn.id
            reading = turn.reading
            elapsed = CharacterGesture.waitingDuration
            line = nil
            if pose.time > 0 { pose = CharacterPose() }
        } else if id != turn.id || interruptIdle {
            pose.beginTurn()
            id = turn.id
            elapsed = 0
            reading = turn.reading
            focus = turn.reading ?? .zero
            line = turn.reply.map { CharacterLine($0.text) }
            if line?.isQuestion == true { side *= -1 }
        } else if reading != nil {
            // Follow the visible target through a home/portrait transition.
            reading = turn.reading
        }
    }

    mutating func advance(dt: Float) {
        guard dt > 0, dt.isFinite else { return }
        // Sample the same motion at different display rates. A missed frame
        // still crosses the short lip closures and intermediate joint poses.
        let steps = frameRate == 15 ? 1 : Int(min(12, max(1, (dt * 120).rounded())))
        let step = dt / Float(steps)
        for _ in 0..<steps { advanceStep(dt: step) }
    }

    private mutating func advanceStep(dt: Float) {
        elapsed += dt
        var reaction: CharacterGesture?
        var key: CharacterLine.Key?
        if let reading {
            // A layout change can move the same bubble from the side to
            // the caption below the face. Track it without replaying the turn.
            if focus != reading && elapsed < CharacterGesture.waitingDuration {
                focus += (reading - focus) * (1 - exp(-dt * 48))
            }
            reaction = .waiting(at: elapsed, toward: focus)
        } else if let line {
            if elapsed < line.duration { key = line.sample(at: elapsed) }
            let end = line.isQuestion ? max(line.duration, line.speechEnd + CharacterGesture.questionTail) : line.duration
            if elapsed < end {
                reaction = .reply(at: elapsed, line: line, side: side)
            } else {
                self.line = nil
            }
        }
        pose.advance(dt: dt, speaking: key != nil, key: key, reaction: reaction, inConversation: inConversation)
    }
}

@MainActor
final class CharacterCanvas: MTKView {
    private var projection: CharacterProjection?
    private var targetSurface = CharacterProjection.drawable
    private var movingUntil: CFTimeInterval = 0
    var firstFrame: (@MainActor @Sendable () -> Void)?
    private let resources: CharacterResources
    private let queue: any MTLCommandQueue
    private var uniforms = Array(repeating: SIMD4<Float>.zero, count: CharacterPose.uniformCount)
    private var look: CharacterLook?
    private var visibleParts: [CharacterMesh.Part] = []
    private var playback = CharacterPlayback()
    private var lastFrame: CFTimeInterval?
    private var checkPowerAt: CFTimeInterval = 0
    private var frameLimit = 60

    init(resources: CharacterResources, queue: any MTLCommandQueue) {
        self.resources = resources
        self.queue = queue
        super.init(frame: .zero, device: queue.device)
        isOpaque = false
        backgroundColor = .clear
        isUserInteractionEnabled = false
        colorPixelFormat = CharacterResources.colorFormat
        (layer as? CAMetalLayer)?.colorspace = CGColorSpace(name: CGColorSpace.sRGB)
        clearColor = MTLClearColorMake(0, 0, 0, 0)
        depthStencilPixelFormat = .depth32Float
        sampleCount = resources.samples
        #if !targetEnvironment(simulator)
        // Depth is cleared and discarded within this single render pass.
        if queue.device.supportsFamily(.apple2) { depthStencilStorageMode = .memoryless }
        #endif
        preferredFramesPerSecond = playback.frameRate
        autoResizeDrawable = false
        drawableSize = targetSurface
        isPaused = true
    }

    @available(*, unavailable)
    required init(coder: NSCoder) { fatalError() }

    func update(_ look: CharacterLook, projection: CharacterProjection, surfaceSize: CGSize,
                turn: CharacterTurn, playing: Bool, still: Bool) {
        let now = CACurrentMediaTime()
        let moving = (self.projection != nil && self.projection != projection) || targetSurface != surfaceSize
        self.projection = projection
        targetSurface = surfaceSize
        if moving { movingUntil = now + 0.10 }
        // Resolve at the destination resolution from the start of a zoom.
        // During a collapse keep the sharper surface until the camera settles.
        let resize = drawableSize != surfaceSize && (!playing || surfaceSize.width > drawableSize.width)
        if resize { drawableSize = surfaceSize }
        let returnToRest = still && playback.pose.time > 0
        let newTurn = playback.id != turn.id
        if newTurn && playing && !isPaused {
            // Finish the previous frame before replacing its targets. Otherwise
            // the first glance can inherit a quiet frame's entire 67 ms.
            advance(to: now)
        }
        playback.update(turn, still: still)
        let changed = self.look != look
        if changed {
            let mask = look.mask
            if self.look?.mask != mask { visibleParts = resources.parts.filter { $0.mask & mask != 0 } }
            self.look = look
            updateColors(look)
        }
        if playing && (isPaused || newTurn || moving) { updateFrameRate(at: now) }
        if playing == isPaused {
            lastFrame = nil
            isPaused = !playing
        }
        if changed || returnToRest || resize, isPaused, window != nil { draw() }
    }

    private func updateFrameRate(at now: CFTimeInterval) {
        if now >= checkPowerAt {
            let process = ProcessInfo.processInfo
            frameLimit = CharacterPlayback.frameLimit(lowPower: process.isLowPowerModeEnabled,
                                                       thermal: process.thermalState)
            checkPowerAt = now + 1
        }
        let rate = min(frameLimit, max(now < movingUntil ? 30 : 15, playback.frameRate))
        if preferredFramesPerSecond != rate { preferredFramesPerSecond = rate }
    }

    private func advance(to now: CFTimeInterval) {
        if let lastFrame, !isPaused {
            playback.advance(dt: min(0.1, Float(now - lastFrame)))
        }
        lastFrame = now
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window != nil && isPaused { draw() }
    }

    private func updateColors(_ look: CharacterLook) {
        func linear(_ rgb: UInt32) -> SIMD4<Float> {
            func channel(_ shift: Int) -> Float {
                let c = Float(rgb >> shift & 255) / 255
                return c < 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
            }
            return SIMD4(channel(16), channel(8), channel(0), 1)
        }
        let hair = linear(look.hairColor), cloth = linear(look.clothColor)
        let suit = look.outfit == .suit
        uniforms[10] = .one
        uniforms[11] = linear(look.tone)
        uniforms[12] = hair
        uniforms[13] = (hair + linear(0x392226)) * 0.36
        uniforms[14] = cloth
        uniforms[15] = cloth * 1.3257 + SIMD4(repeating: 0.018)
        uniforms[16] = suit ? cloth * 0.78 : linear(0x534c4a)
        uniforms[17] = suit ? cloth : linear(0x625957)
        uniforms[18] = linear(suit ? 0x30292a : 0xfaf7f3)
        uniforms[19] = linear(suit ? 0x241f21 : 0xeee4d8)
        uniforms[20] = cloth * 1.11
        uniforms[21] = cloth * 0.78
    }

    override func draw(_ rect: CGRect) {
        let now = CACurrentMediaTime()
        if now >= movingUntil, drawableSize != targetSurface { drawableSize = targetSurface }
        guard let look, let pass = currentRenderPassDescriptor, let surface = currentDrawable,
              let command = queue.makeCommandBuffer() else { return }
        pass.depthAttachment.storeAction = .dontCare
        guard let encoder = command.makeRenderCommandEncoder(descriptor: pass) else { return }
        advance(to: now)
        playback.pose.write(to: &uniforms, male: look.person == .man)
        let head = simd_float4x4(uniforms[4], uniforms[5], uniforms[6], uniforms[7])
        uniforms[25].y = projection?.offset(head: head, look: look) ?? 0
        encoder.setRenderPipelineState(resources.pipeline)
        encoder.setDepthStencilState(resources.depth)
        encoder.setVertexBuffer(resources.buffer, offset: resources.vertexOffset, index: 0)
        uniforms.withUnsafeBytes { data in
            encoder.setVertexBytes(data.baseAddress!, length: data.count, index: 1)
        }
        for part in visibleParts {
            encoder.drawIndexedPrimitives(type: .triangle, indexCount: part.indexCount,
                                          indexType: .uint16, indexBuffer: resources.buffer,
                                          indexBufferOffset: part.indexOffset, instanceCount: 1,
                                          baseVertex: part.baseVertex, baseInstance: 0)
        }
        encoder.endEncoding()
        if let firstFrame {
            self.firstFrame = nil
            command.addCompletedHandler { _ in Task { @MainActor in firstFrame() } }
        }
        command.present(surface)
        command.commit()
        if !isPaused { updateFrameRate(at: now) }
    }
}
