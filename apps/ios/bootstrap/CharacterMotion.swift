import Foundation
import simd

private func smooth(_ x: Float) -> Float {
    let t = min(1, max(x, 0))
    return t * t * (3 - 2 * t)
}

/// One short accent between groups of calm 6.4-second poses. Reserve nods
/// and listening tilts for the idle home screen when there is no conversation.
struct CharacterIdle {
    enum Accent: CaseIterable {
        case nod, listen, tidy
        var duration: Float {
            switch self {
            case .nod: 1.73
            case .listen: 2.55
            case .tidy: 2.68
            }
        }
    }

    private(set) var accent: Accent?
    private(set) var elapsed: Float = 0
    private var remaining: [Accent] = []
    private var calmLeft = 2
    private var thoughtIndex = 0
    private var duration: Float = 0
    private var strength: Float = 1
    private var side: Float = 1
    private var twice = false

    var isAcknowledging: Bool { accent == .nod || accent == .listen }

    mutating func advance(dt: Float, speaking: Bool, inConversation: Bool = false) {
        if speaking || (inConversation && isAcknowledging) {
            // Interrupt gently and leave breathing room after a reply.
            if accent != nil { finishAccent() }
            elapsed = 0
            return
        }
        elapsed += dt
        if accent != nil {
            if elapsed >= duration + 1.8 { finishAccent() }
        } else if elapsed >= 6.4 {
            elapsed -= 6.4
            thoughtIndex = (thoughtIndex + 1) % 3
            calmLeft -= 1
            if calmLeft == 0 {
                let next: Accent = inConversation ? .tidy : nextAccent()
                accent = next
                duration = next.duration * Float.random(in: 0.88...1.16)
                strength = Float.random(in: 0.90...1.04)
                if Float.random(in: 0...1) < 0.65 { side *= -1 }
                twice = Bool.random()
            }
        }
    }

    private mutating func nextAccent() -> Accent {
        if remaining.isEmpty { remaining = Accent.allCases.shuffled() }
        let next = remaining.removeLast()
        if remaining.isEmpty {
            remaining = Accent.allCases.shuffled()
            if remaining.last == next { remaining.swapAt(0, remaining.count - 1) }
        }
        return next
    }

    private mutating func finishAccent() {
        elapsed = 0
        accent = nil
        calmLeft = Int.random(in: 2...3)
    }

    private static let glanceIn: ClosedRange<Float> = 1.85...2.77
    private static let glanceOut: ClosedRange<Float> = 4.30...5.44

    var thought: SIMD3<Float> {
        var target = SIMD3<Float>.zero
        if accent == nil {
            let enter = Self.glanceIn, leave = Self.glanceOut
            target[thoughtIndex] = smooth((elapsed - enter.lowerBound) / (enter.upperBound - enter.lowerBound))
                * smooth((leave.upperBound - elapsed) / (leave.upperBound - leave.lowerBound))
        }
        return target
    }

    var gesture: CharacterGesture {
        guard let accent else { return CharacterGesture() }
        return CharacterGesture.sample(accent, at: elapsed / duration, side: side, twice: twice, strength: strength)
    }

    var frameRate: Int {
        if let accent {
            guard elapsed < duration + 0.25 else { return 15 }
            // The small listening tilt is slow. A nod or sleeve brush is fast.
            return accent == .listen ? 30 : 60
        }
        // Speed up before a glance and keep drawing until the head settles.
        func moving(_ phase: ClosedRange<Float>) -> Bool {
            elapsed >= phase.lowerBound - 0.09 && elapsed < phase.upperBound + 0.31
        }
        return moving(Self.glanceIn) || moving(Self.glanceOut) ? 30 : 15
    }
}

/// Conversational accents and CharacterLab's idle gestures share one rig.
struct CharacterGesture {
    var angles = SIMD3<Float>.zero // pitch, yaw, roll
    var shift = SIMD3<Float>.zero
    var gaze = SIMD2<Float>.zero
    var expression = SIMD4<Float>.zero // smile, brow, arch, blink
    var arms = SIMD3<Float>.zero // reach, sleeve lift, brush
    var hand: Float = 1
    private var shoulderLift: Float = 0
    private var forearmLift: Float = 0
    private var wristLift: Float = 0
    static let waitingDuration: Float = 1.74
    static let questionTail: Float = 1.36

    /// Eyes find the new bubble before the head turns. After one brief
    /// thinking glance, a long wait only has breathing and blinking.
    static func waiting(at t: Float, toward target: SIMD2<Float>) -> Self {
        guard t < waitingDuration else { return Self() }
        let glance = smooth(t / 0.09) * smooth((0.64 - t) / 0.28)
        let read = smooth(t / 0.17) * smooth((0.78 - t) / 0.36)
        let attend = smooth(t / 0.19) * smooth((1.36 - t) / 0.72)
        let think = smooth((t - 0.50) / 0.34) * smooth((waitingDuration - t) / 0.60)
        var g = Self()
        g.gaze = target * glance + SIMD2(-0.52, -0.79) * think
        g.angles = SIMD3(0.125 * target.y, 0.19 * target.x, -0.05 * target.x) * read
            + SIMD3(-0.073, -0.081, 0.041) * think
        g.shift.z = 0.066 * attend
        g.expression.y = 0.03 * glance + 0.017 * think
        g.expression.z = 0.02 * think
        g.arms.x = 0.70 * attend
        return g
    }

    /// One small accent as the reply starts. A question tilts into its last
    /// syllables, then holds for the user after the lips have closed.
    static func reply(at t: Float, line: CharacterLine, side: Float) -> Self {
        let end = line.speechEnd
        let opening = min(0.82, end * 0.54)
        let beat = opening > 0 ? smooth(t / (opening * 0.38)) * smooth((opening - t) / (opening * 0.52)) : 0
        var g = Self()
        g.angles = SIMD3(-0.027, -0.053 * side, 0.035 * side) * beat
        g.shift.y = 0.014 * beat
        g.expression.y = 0.03 * beat
        g.arms.x = 0.56 * beat
        if line.isQuestion {
            let lead = min(0.62, max(0.18, end * 0.4))
            let ask = smooth((t - end + lead) / (lead * 0.65)) * smooth((end + questionTail - t) / 0.75)
            g.angles += SIMD3(-0.029, 0.066 * side, -0.185 * side) * ask
            g.shift += SIMD3(0.041 * side, 0, 0.064) * ask
            g.gaze = SIMD2(-0.30 * side, -0.29) * ask
            g.expression += SIMD4(0.09, 0.039, 0.039 * side, 0) * ask
            g.arms.x += 0.87 * ask
        }
        return g
    }

    static func sample(_ accent: CharacterIdle.Accent, at u: Float, side: Float,
                       twice: Bool, strength: Float) -> Self {
        func window(_ a: Float, _ b: Float, _ c: Float, _ d: Float) -> Float {
            smooth((u - a) / (b - a)) * smooth((d - u) / (d - c))
        }
        func bump(_ a: Float, _ b: Float, _ c: Float) -> Float { window(a, b, b, c) }
        let hold = window(0, 0.26, 0.66, 1)
        let energy = hold * strength
        var g = Self()
        switch accent {
        case .nod:
            let dip = bump(0.1, 0.273, 0.5) + (twice ? 0.64 * bump(0.45, 0.593, 0.805) : 0)
            let lift = 0.057 * bump(0, 0.096, 0.225) + 0.05 * bump(0.335, 0.465, 0.635)
            g.angles.x = strength * (0.248 * dip - lift)
            g.shift.y = -0.038 * dip
            g.gaze.y = 0.42 * dip
            g.expression = [0.41 * window(0.07, 0.3, 0.66, 0.998), 0.032 * bump(0.36, 0.61, 0.91),
                            0, window(0.142, 0.216, 0.272, 0.345)]
        case .listen:
            let focus = window(0.01, 0.13, 0.55, 0.8)
            g.angles = [0.076 * energy, side * 0.102 * hold, -side * 0.238 * energy]
            g.shift = [0.053 * side * energy, 0, 0.082 * energy]
            g.gaze = [side * (0.65 * focus - 0.62 * hold), -0.3 * hold]
            g.expression = [0.26 * bump(0.31, 0.69, 1), 0.022 * focus, 0.036 * side * focus, 0]
            g.arms.x = energy
        case .tidy:
            let glance = window(0.005, 0.178, 0.613, 0.827)
            g.angles = [0.163 * glance, side * 0.072 * glance, side * 0.058 * hold]
            g.gaze = [side * 0.42 * glance, 1.12 * glance]
            g.expression = [0.25 * bump(0.594, 0.816, 0.994), -0.018 * glance, 0, 0]
            g.hand = side
            g.arms.y = window(0.094, 0.363, 0.653, 0.973)
            g.arms.z = bump(0.36, 0.515, 0.765) + (twice ? 0.28 * bump(0.506, 0.622, 0.742) : 0)
        }
        return g
    }

    mutating func follow(_ goal: Self, dt: Float) {
        let ease = 1 - exp(-dt * 19)
        angles += (goal.angles - angles) * ease
        shift += (goal.shift - shift) * ease
        gaze += (goal.gaze - gaze) * ease
        expression += (goal.expression - expression) * ease
        // Each joint trails its parent. The sleeve-brushing pose keeps its
        // original synchronized bends so the hand still reaches the lapel.
        let follow = 1 - exp(-dt * 15)
        wristLift += (forearmLift - wristLift) * follow
        forearmLift += (shoulderLift - forearmLift) * follow
        shoulderLift += (arms.x - shoulderLift) * (1 - exp(-dt * 6))
        arms += (goal.arms - arms) * ease
        if goal.arms.y > 0 { hand = goal.hand }
    }

    var movesArms: Bool {
        simd_length_squared(arms) > 0.000001 || max(shoulderLift, forearmLift, wristLift) > 0.001
    }

    /// Bone transforms in bind space. The two sleeve spans share a half-bent
    /// elbow. Keep the wrist attached even as the hand brushes the other lapel.
    func writeArms(to uniform: inout [SIMD4<Float>], spine: simd_float4x4) {
        for i in 0..<2 {
            let side: Float = i == 0 ? -1 : 1
            let tidy = hand == side ? arms.y : 0
            let brush = hand == side ? arms.z : 0
            let shoulder = SIMD3<Float>(side * 0.464, 3.31, 0)
            let elbow = SIMD3<Float>(side * 0.686, 2.766, 0.043)
            let wrist = SIMD3<Float>(side * 0.814, 2.18, 0.141)
            func bend(_ pitch: Float, _ roll: Float) -> simd_quatf {
                simd_quatf(angle: side * roll, axis: [0, 0, 1]) * simd_quatf(angle: -pitch, axis: [1, 0, 0])
            }
            let gain: Float = side < 0 ? 0.84 : 1
            let upper = bend(0.34 * tidy + 0.135 * shoulderLift * gain,
                             -0.026 * tidy + 0.109 * shoulderLift * gain)
            let lower = bend(2.49 * tidy + 0.285 * forearmLift * gain,
                             1.05 * tidy + 0.41 * brush + 0.06 * forearmLift * gain)
            let shift = shoulder + upper.act(elbow - shoulder) - elbow
            let sleeve = spine * transform(upper, pivot: shoulder)
            let crease = spine * transform(simd_slerp(upper, lower, 0.5), pivot: elbow, offset: shift)
            let forearm = spine * transform(lower, pivot: elbow, offset: shift)
            let hand = forearm * transform(bend(0, -0.21 * tidy - 0.068 * wristLift * gain), pivot: wrist)
            let start = 26 + i * 16
            for j in 0..<4 {
                uniform[start + j] = sleeve[j]
                uniform[start + 4 + j] = crease[j]
                uniform[start + 8 + j] = forearm[j]
                uniform[start + 12 + j] = hand[j]
            }
        }
    }
}

private func transform(_ q: simd_quatf, pivot: SIMD3<Float>, offset: SIMD3<Float> = .zero) -> simd_float4x4 {
    var matrix = simd_float4x4(q)
    matrix.columns.3 = SIMD4(pivot - q.act(pivot) + offset, 1)
    return matrix
}

struct CharacterPose {
    static let uniformCount = 26 + 8 * 4
    private var clock: TimeInterval = 0
    var time: Float { Float(clock) }
    private(set) var speech: Float = 0
    private(set) var idle = CharacterIdle()
    private var action = CharacterGesture()
    private var thought = SIMD3<Float>.zero
    private var spineAngles = SIMD3<Float>.zero
    private var spineVelocity = SIMD3<Float>.zero
    private var headAngles = SIMD3<Float>.zero
    private var gaze = SIMD2<Float>.zero
    private var smile: Float = 0
    private var blinkAt: Float = 2.8
    private var mouth = CharacterMouth()
    private var outgoing = CharacterGesture()
    private var transition: Float = 1

    var frameRate: Int {
        if transition < 0.55 || time >= blinkAt - 0.10 { return 60 }
        return idle.frameRate
    }

    mutating func beginTurn() {
        outgoing = action
        outgoing.gaze = gaze
        transition = 0
    }

    // A new message replaces speech immediately. Let the eyes redirect first,
    // the head follow, and a raised hand finish coming down at its own pace.
    private mutating func blend(_ goal: inout CharacterGesture, dt: Float) {
        guard transition < 0.55 else { return }
        transition += dt
        if simd_length_squared(outgoing.gaze) > 0.001 {
            goal.gaze += (outgoing.gaze - goal.gaze) * smooth(1 - transition / 0.10)
        }
        if simd_length_squared(outgoing.angles) > 0.00001 {
            goal.angles += (outgoing.angles - goal.angles) * smooth(1 - transition / 0.18)
        }
        let release = smooth(1 - transition / 0.44)
        goal.arms.y = outgoing.arms.y * release
        goal.arms.z = outgoing.arms.z * release
        goal.hand = outgoing.hand
    }

    mutating func advance(dt: Float, speaking: Bool, key: CharacterLine.Key? = nil,
                          reaction: CharacterGesture? = nil, inConversation: Bool = false) {
        clock += TimeInterval(dt)
        speech += ((speaking ? 1 : 0) - speech) * (1 - exp(-dt * 14))
        idle.advance(dt: dt, speaking: speaking || reaction != nil, inConversation: inConversation)
        var goal = reaction ?? idle.gesture
        blend(&goal, dt: dt)
        action.follow(goal, dt: dt)
        mouth.advance(key, dt: dt)
        let expression = 1 - exp(-dt * 9)
        thought += (idle.thought * (1 - speech) - thought) * expression
        smile += (action.expression.x - smile) * expression
        let up = thought.x, side = thought.y, down = thought.z
        let x = -0.86 * up + 0.92 * side + 0.15 * down
        let y = -0.9 * up + 0.16 * side + 1.05 * down
        let eyes = reaction == nil ? SIMD2(x, y) + action.gaze : goal.gaze
        gaze += (eyes - gaze) * (1 - exp(-dt * (reaction == nil ? 22 : 38)))
        let breath = sin(1.79 * time + 0.16 * sin(time * 0.86))
        let turn = 0.144 * x + 0.092 * side + 0.012 * sin(0.84 * time)
        let lean = 0.118 * up - 0.105 * side + 0.048 * down - 0.039 * smile + 0.006 * sin(0.81 * time)
        let tilt = 0.081 * y + 0.085 * down + 0.039 * smile + 0.012 * breath + 0.077 * mouth.pulse
        let target = SIMD3(tilt, turn, lean) + (reaction == nil ? action.angles : goal.angles)
        // Aim the torso's damped spring at the midpoint of this head movement
        // so a dropped frame doesn't add a full frame of artificial lag.
        let previous = headAngles
        headAngles += (target - headAngles) * (1 - exp(-dt * (reaction == nil ? 11 : 22)))
        let spineTarget = (previous + headAngles) * 0.5 * SIMD3(0.34, 0.40, 0.34)
        let delta = spineAngles - spineTarget
        let response: Float = 23
        let velocity = spineVelocity + response * delta
        let decay = exp(-response * dt)
        spineAngles = spineTarget + (delta + velocity * dt) * decay
        spineVelocity = (spineVelocity - response * velocity * dt) * decay
        if time > blinkAt + 0.182 { blinkAt = time + Float.random(in: 2.7...5) }
    }

    private func rotation(_ angles: SIMD3<Float>) -> simd_quatf {
        let pitch = simd_quatf(angle: angles.x, axis: [1, 0, 0])
        let yaw = simd_quatf(angle: angles.y, axis: [0, 1, 0])
        let roll = simd_quatf(angle: angles.z, axis: [0, 0, 1])
        return yaw * pitch * roll
    }

    func write(to uniform: inout [SIMD4<Float>], male: Bool) {
        let torso = rotation(spineAngles)
        let spine = transform(torso, pivot: [0, 2.11, 0], offset: action.shift)
        // The target is in world space. Remove the parent's rotation once.
        let head = spine * transform(torso.inverse * rotation(headAngles), pivot: [0, 3.66, 0])
        for i in 0..<4 {
            uniform[i] = spine[i]
            uniform[i + 4] = head[i]
        }
        let blink = sin(.pi * min(1, max(0, (time - blinkAt) / 0.174)))
        uniform[8] = SIMD4(thought, max(0.28 * thought.z, blink, action.expression.w))
        uniform[9] = SIMD4(gaze.x, gaze.y, mouth.weight, male ? 1 : 0)
        // Slots 10...21 are the material palette. See CharacterShader.Pose.
        uniform[22] = mouth.shape
        uniform[23] = mouth.detail
        let brow = action.expression.y + 0.064 * mouth.pulse + 0.013 * mouth.cheek
        uniform[24] = SIMD4(smile, brow, action.expression.z, smile * 0.056 + mouth.cheek * 0.05)
        let moving = action.movesArms
        uniform[25] = SIMD4(moving ? 1 : 0, 0, 0, 0)
        if moving { action.writeArms(to: &uniform, spine: spine) }
    }
}
