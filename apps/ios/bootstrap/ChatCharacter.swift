import AVFoundation
import MetalKit
import SwiftUI

/// Keep the touch target on the visible character while its invitation comes
/// and goes. A completed hold must never also open the conversation on release.
struct CharacterEntry: View {
    let hit: CGRect
    let column: CGFloat
    let active: Bool
    let entryBadge: ChatTranscriptLayout.EntryBadge?
    let talk: () -> Void
    let customize: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var appeared = false

    private var badge: ChatTranscriptLayout.EntryBadge? {
        guard active, appeared, !hit.isNull, hit.width >= 44 else { return nil }
        return entryBadge
    }

    var body: some View {
        ZStack(alignment: .topLeading) {
            if active, !hit.isNull, !hit.isEmpty {
                Color.clear
                    .frame(width: hit.width, height: hit.height)
                    .contentShape(Rectangle())
                    .gesture(LongPressGesture(minimumDuration: 0.48, maximumDistance: 10)
                        .exclusively(before: TapGesture())
                        .onEnded { result in
                            switch result {
                            case .first(true): customize()
                            case .second: talk()
                            default: break
                            }
                        })
                    .accessibilityElement(children: .ignore)
                    .accessibilityAddTraits(.isButton)
                    .accessibilityLabel("캐릭터와 대화하기")
                    .accessibilityHint("길게 누르면 캐릭터를 꾸밀 수 있어요.")
                    .accessibilityAction { talk() }
                    .accessibilityAction(named: "캐릭터 꾸미기") { customize() }
                    .accessibilityIdentifier("chat.character")
                    .position(x: hit.midX, y: hit.midY)
            }
            if !hit.isNull {
                invitation(.hint)
                invitation(.waveform)
            }
        }
        .allowsHitTesting(active)
        .task(id: active) {
            guard active else {
                appeared = false
                return
            }
            if !reduceMotion {
                // On the way back the face passes through the waveform's spot.
                let delay: Duration = .milliseconds(entryBadge == .hint ? 320 : 220)
                do { try await Task.sleep(for: delay) } catch { return }
            }
            appeared = true
        }
    }

    private func invitation(_ kind: ChatTranscriptLayout.EntryBadge) -> some View {
        let hint = kind == .hint
        let width = hint ? min(102, column) : 39
        // Animate inside a fixed button-sized frame so the tail stays put.
        // A transition on a positioned view would scale the entire viewport.
        return ZStack {
            if badge == kind {
                Button(action: talk) {
                    HStack(spacing: 5) {
                        if !hint || column >= 80 {
                            Image(systemName: "waveform")
                                .font(.system(size: hint ? 16 : 18, weight: .semibold))
                        }
                        if hint {
                            Text("대화하기").font(.system(size: 14, weight: .semibold))
                                .lineLimit(1).minimumScaleFactor(0.85)
                        }
                    }
                    .foregroundStyle(Color.ink)
                    .frame(width: width, height: 39)
                    .background(.white, in: Capsule())
                    .background(alignment: .bottom) {
                        if hint {
                            RoundedRectangle(cornerRadius: 2).fill(.white)
                                .frame(width: 12, height: 12).rotationEffect(.degrees(45))
                                .offset(y: 4)
                        }
                    }
                    .compositingGroup()
                    .shadow(color: .black.opacity(0.10), radius: 6, y: 2)
                    .frame(minWidth: 44, minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("대화하기")
                .accessibilityIdentifier(hint ? "chat.talkHint" : "chat.talkWave")
                .transition(transition)
            }
        }
        .frame(width: max(44, width), height: 44)
        .animation(motion, value: badge == kind)
        .position(x: hint ? max(width / 2 + 3, hit.midX) : min(column - 16, hit.maxX - 15),
                  y: hint ? hit.minY - 32 : hit.minY + 20)
    }

    private var motion: Animation {
        if reduceMotion { return .easeOut(duration: 0.15) }
        return badge == nil ? .easeOut(duration: 0.2) : .spring(duration: 0.46, bounce: 0.17)
    }

    private var transition: AnyTransition {
        guard !reduceMotion else { return .opacity }
        return .asymmetric(
            insertion: .scale(scale: 0.76, anchor: .bottom).combined(with: .offset(y: 7)).combined(with: .opacity),
            removal: .scale(scale: 0.86, anchor: .bottom).combined(with: .offset(y: 5)).combined(with: .opacity)
        )
    }
}

struct ChatCharacter: View, Animatable {
    var look = CharacterLook()
    let turn: CharacterTurn
    let editing: Bool
    var paused = false
    nonisolated var placement: CGRect
    let viewportWidth: CGFloat
    let renderWidth: CGFloat

    // Track the available space throughout a zoom, including a collapse
    // that begins while the character is already leaning to one side.
    nonisolated var animatableData: AnimatablePair<CGFloat, CGFloat> {
        get { AnimatablePair(placement.origin.x, placement.width) }
        set {
            placement.origin.x = newValue.first
            placement.size.width = newValue.second
        }
    }

    @Environment(\.scenePhase) private var phase
    @Environment(\.displayScale) private var displayScale
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var resources: CharacterResources?
    @State private var queue: (any MTLCommandQueue)?
    @State private var failed = false
    @State private var ready = false

    private static let preparation = Task.detached(priority: .userInitiated) {
        guard let device = MTLCreateSystemDefaultDevice(),
              let asset = NSDataAsset(name: "CharacterMesh") else {
            throw CocoaError(.fileNoSuchFile)
        }
        return try CharacterResources(device: device, compressed: asset.data)
    }

    static func prepare() { _ = preparation }

    var body: some View {
        let still = editing || reduceMotion
        ZStack {
            if !ready && !failed && look == CharacterLook() {
                Image("CharacterPoster").resizable().scaledToFit()
            }
            if let resources, let queue {
                GeometryReader { bounds in
                    Ellipse()
                        .fill(.black.opacity(0.12))
                        .frame(width: bounds.size.width * 0.61, height: bounds.size.height * 0.009)
                        .blur(radius: bounds.size.width * 0.011)
                        .position(x: bounds.size.width * 0.5, y: bounds.size.height * 0.978)
                }
                LiveCharacter(resources: resources, queue: queue, look: look,
                              projection: CharacterProjection(frame: placement, viewportWidth: viewportWidth),
                              surfaceSize: CharacterProjection.surfaceSize(width: renderWidth, displayScale: displayScale),
                              turn: turn, playing: phase == .active && !paused && !still,
                              still: still,
                              ready: { ready = true })
                    .scaleEffect(CharacterProjection.scale)
            } else if failed {
                RecordedCharacter(reply: turn.reply, paused: paused, still: still)
            }
        }
        .task {
            guard resources == nil else { return }
            do {
                let ready = try await Self.preparation.value
                guard !Task.isCancelled else { return }
                queue = ready.pipeline.device.makeCommandQueue()
                resources = ready
                failed = queue == nil
            } catch {
                failed = true
            }
        }
    }
}

private struct LiveCharacter: UIViewRepresentable {
    let resources: CharacterResources
    let queue: any MTLCommandQueue
    let look: CharacterLook
    let projection: CharacterProjection
    let surfaceSize: CGSize
    let turn: CharacterTurn
    let playing: Bool
    let still: Bool
    let ready: @MainActor @Sendable () -> Void

    func makeUIView(context: Context) -> CharacterCanvas {
        let canvas = CharacterCanvas(resources: resources, queue: queue)
        canvas.firstFrame = ready
        return canvas
    }

    func updateUIView(_ view: CharacterCanvas, context: Context) {
        view.update(look, projection: projection, surfaceSize: surfaceSize, turn: turn,
                    playing: playing, still: still)
    }

    static func dismantleUIView(_ view: CharacterCanvas, coordinator: ()) {
        view.isPaused = true
        view.releaseDrawables()
    }
}

/// Use the original bundled alpha clips if a render device is unavailable.
private struct RecordedCharacter: View {
    let reply: ChatMessage?
    @State private var clipID: ChatMessage.ID?
    @State private var remaining: Duration = .zero
    var paused = false
    let still: Bool
    @Environment(\.scenePhase) private var phase
    @State private var facingForward = true
    @State private var talkReady = false

    var body: some View {
        let active = phase == .active && !still && !paused
        let wantsTalk = remaining > .zero && facingForward && !still
        let speaking = wantsTalk && talkReady
        ZStack {
            CharacterLoop(name: "CharacterIdle", playing: active && !speaking,
                          poseChanged: { facingForward = $0 })
                .opacity(speaking ? 0 : 1)
            CharacterLoop(name: "CharacterTalk", playing: active && wantsTalk,
                          frameReady: { talkReady = $0 })
                .opacity(speaking ? 1 : 0)
        }
        // The clips already have alpha. A crossfade exposes the background
        // through the character and superimposes two sets of facial features.
        .animation(nil, value: speaking)
        .onChange(of: reply?.id, initial: true) { _, id in
            clipID = id
            remaining = .zero
            if let reply, !still {
                remaining = .seconds(Double(CharacterLine(reply.text).duration))
            }
        }
        .onChange(of: still) { _, stopped in
            if stopped { remaining = .zero }
        }
        // Count only time when the clip is actually visible and playing.
        .task(id: active && speaking ? clipID : nil) {
            guard active, speaking, let id = clipID else { return }
            let start = ContinuousClock.now
            try? await Task.sleep(for: remaining)
            if id == clipID { remaining = max(.zero, remaining - start.duration(to: .now)) }
        }
    }
}

private struct CharacterLoop: UIViewRepresentable {
    let name: String
    let playing: Bool
    var poseChanged: (@MainActor (Bool) -> Void)?
    var frameReady: (@MainActor (Bool) -> Void)?

    func makeUIView(context: Context) -> LoopView {
        LoopView(name: name, poseChanged: poseChanged, frameReady: frameReady)
    }

    func updateUIView(_ view: LoopView, context: Context) {
        view.setPlaying(playing)
    }

    static func dismantleUIView(_ view: LoopView, coordinator: ()) {
        view.stop()
    }

    final class LoopView: UIView {
        override class var layerClass: AnyClass { AVPlayerLayer.self }
        private let player = AVQueuePlayer()
        private let playbackRate: Float
        private var loop: AVPlayerLooper?
        private var preparation: Task<Void, Never>?
        private var wantsPlayback = false
        private var displayObservation: NSKeyValueObservation?
        private var poseObserver: Any?

        init(name: String, poseChanged: (@MainActor (Bool) -> Void)?, frameReady: (@MainActor (Bool) -> Void)?) {
            playbackRate = name == "CharacterTalk" ? CharacterLine.rate : 1
            super.init(frame: .zero)
            guard let url = Bundle.main.url(forResource: name, withExtension: "mov") else {
                assertionFailure("Missing \(name).mov")
                return
            }
            isOpaque = false
            backgroundColor = .clear
            player.isMuted = true
            player.preventsDisplaySleepDuringVideoPlayback = false
            player.automaticallyWaitsToMinimizeStalling = false
            guard let video = layer as? AVPlayerLayer else { return }
            video.player = player
            if let frameReady {
                displayObservation = video.observe(\.isReadyForDisplay, options: [.initial, .new]) { _, change in
                    let ready = change.newValue == true
                    Task { @MainActor in frameReady(ready) }
                }
            }
            if let poseChanged {
                // The 19.2 s CharacterIdle loop returns from its left, right
                // and forward tilts at these clip times. Observe only the cuts.
                let times = Self.tilts.flatMap { [$0.lowerBound, $0.upperBound] }
                    .map { NSValue(time: CMTime(seconds: $0, preferredTimescale: 600)) }
                poseObserver = player.addBoundaryTimeObserver(forTimes: times, queue: .main) { [weak self] in
                    MainActor.assumeIsolated {
                        guard let self else { return }
                        let time = self.player.currentTime().seconds
                        poseChanged(!Self.tilts.contains { $0.contains(time) })
                    }
                }
            }
            // AVPlayerLooper needs the duration. Load it off the initial layout
            // path for both bundled movies, including the paused talking pose.
            preparation = Task { [weak self] in
                let asset = AVURLAsset(url: url)
                guard let duration = try? await asset.load(.duration), duration.seconds > 0,
                      !Task.isCancelled, let self else { return }
                loop = AVPlayerLooper(player: player, templateItem: AVPlayerItem(asset: asset))
                if wantsPlayback { player.playImmediately(atRate: playbackRate) }
            }
        }

        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError() }

        private static let tilts: [Range<Double>] = [1.9..<5.6, 8.3..<12.0, 14.7..<18.5]

        func setPlaying(_ playing: Bool) {
            guard wantsPlayback != playing else { return }
            wantsPlayback = playing
            guard loop != nil else { return }
            if playing {
                player.playImmediately(atRate: playbackRate)
            } else {
                player.pause()
            }
        }

        func stop() {
            preparation?.cancel()
            displayObservation?.invalidate()
            if let poseObserver {
                player.removeTimeObserver(poseObserver)
                self.poseObserver = nil
            }
            setPlaying(false)
            loop?.disableLooping()
            (layer as? AVPlayerLayer)?.player = nil
        }
    }
}
