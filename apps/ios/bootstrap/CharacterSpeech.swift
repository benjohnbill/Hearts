import Foundation
import simd

/// CharacterLab's silent articulation track. Build it once for a newly received
/// reply. A render frame only interpolates the two surrounding phoneme targets.
struct CharacterLine {
    static let rate: Float = 0.75
    static let strength: Float = 1.30

    // Opening, stretch, rounding, lip closure, teeth, tongue, emphasis and weight.
    typealias Key = SIMD8<Float>
    private enum Sound {
        case a, ae, eo, e, o, u, eu, i, m, t, s, f, k, ng, h, rest

        var key: Key {
            switch self {
            case .a:    [1, 0.14, 0, 0, 0.55, 0.72, 1, 1]
            case .ae:   [0.75, 0.31, 0, 0, 0.77, 0.55, 1, 1]
            case .eo:   [0.81, 0.016, 0.14, 0, 0.38, 0.66, 1, 1]
            case .e:    [0.54, 0.29, 0, 0, 0.84, 0.41, 1, 1]
            case .o:    [0.67, -0.21, 0.89, 0, 0.13, 0.38, 1, 1]
            case .u:    [0.395, -0.30, 1, 0, 0.04, 0.2, 1, 1]
            case .eu:   [0.28, 0.11, 0.06, 0, 0.49, 0.3, 1, 1]
            case .i:    [0.31, 0.42, 0, 0, 0.93, 0.18, 1, 1]
            case .m:    [0, 0.016, 0, 1, 0, 0, 1, 1]
            case .t:    [0.19, 0.095, 0.03, 0, 0.6, 1, 1, 1]
            case .s:    [0.22, 0.21, 0.05, 0, 1, 0.36, 1, 1]
            case .f:    [0.114, 0.11, 0, 0.14, 0.94, 0.04, 1, 1]
            case .k:    [0.34, 0.012, 0.04, 0, 0.29, 0.26, 1, 1]
            case .ng:   [0.258, 0.01, 0.055, 0, 0.21, 0.31, 1, 1]
            case .h:    [0.45, 0, 0.07, 0, 0.16, 0.24, 1, 1]
            case .rest: .zero
            }
        }
    }

    private struct Unit {
        static let onsets: [Sound?] = [.k,.k,.t,.t,.t,.t,.m,.m,.m,.s,.s,nil,.s,.s,.s,.k,.t,.m,.h]
        static let vowels: [[Sound]] = [
            [.a],[.ae],[.i,.a],[.i,.ae],[.eo],[.e],[.i,.eo],[.i,.e],[.o],[.o,.a],[.o,.ae],
            [.o,.i],[.i,.o],[.u],[.u,.eo],[.u,.e],[.u,.i],[.i,.u],[.eu],[.eu,.i],[.i]
        ]
        static let codas: [Sound?] = [
            nil,.k,.k,.k,.t,.t,.t,.t,.t,.k,.m,.m,.t,.t,.m,.t,.m,.m,.m,.t,.t,.ng,.t,.t,.k,.t,.m,.t
        ]
        var onset: Sound?
        var vowels: [Sound] = []
        var coda: Sound?
        var ms: Float
        var isBreak: Bool { vowels.isEmpty && ms > 85 }

        init(_ scalar: Unicode.Scalar) {
            let code = Int(scalar.value)
            if (0xac00...0xd7a3).contains(code) {
                let syllable = code - 0xac00
                onset = Self.onsets[syllable / 588]
                vowels = Self.vowels[syllable / 28 % 21]
                coda = Self.codas[syllable % 28]
                ms = 146 + (onset == nil ? 0 : 14) + (vowels.count > 1 ? 23 : 0) + (coda == nil ? 0 : 27)
            } else if (0x314f...0x3163).contains(code) {
                vowels = Self.vowels[code - 0x314f]
                ms = 164
            } else {
                ms = scalar.isASCII ? 86 : 153
                switch String(scalar).lowercased() {
                case "ㅁ","ㅂ","ㅃ","ㅍ","b","m","p": vowels = [.m]
                case "ㄴ","ㄷ","ㄹ","l","n","d","t","r": vowels = [.t]
                case "ㅅ","ㅈ","ㅊ","s","z","c","j","x": vowels = [.s]
                case "f","v": vowels = [.f]
                case "o","u","w","q": vowels = [.u]
                case "a": vowels = [.a]
                case "i","y": vowels = [.i]
                case "e": vowels = [.e]
                case "k","g": vowels = [.k]
                case "0"..."9": vowels = [.eo]; ms = 153
                case "ㄱ"..."ㅎ", "h": vowels = [.h]
                case ",",":","，","、",";": ms = 186
                case ".","!","?","…","。","！","？","~","—": ms = 298
                default: ms = 36
                }
            }
        }
    }

    private let keys: [(ms: Float, key: Key)]
    let duration: Float
    /// The last articulated unit ends before punctuation and the closing rest.
    let speechEnd: Float
    let isQuestion: Bool

    init(_ text: String) {
        var keys: [(ms: Float, key: Key)] = [(-58, .zero)]
        let units = text.precomposedStringWithCanonicalMapping.unicodeScalars.map(Unit.init)
        var cursor: Float = 0
        var lastSound: Float = 0
        var beat = 0
        for (index, unit) in units.enumerated() {
            guard let nucleus = unit.vowels.last else {
                if unit.isBreak {
                    keys.append((cursor + min(68, unit.ms * 0.34), .zero))
                    keys.append((cursor + unit.ms - 22, .zero))
                    beat = 0
                }
                cursor += unit.ms
                continue
            }
            let next = index + 1 < units.count ? units[index + 1] : nil
            let end = next?.isBreak ?? true
            let length = unit.ms * (end ? 1.19 : next?.vowels.isEmpty == true ? 1.055 : 1)
            let stress: Float = (beat == 0 ? 1.035 : [0.95, 0.875, 1, 0.92][beat % 4]) * (end ? 0.91 : 1)
            func mark(_ fraction: Float, _ sound: Sound, _ gain: Float = 1) {
                var key = sound.key
                key[6] = stress * gain
                keys.append((cursor + length * fraction, key))
            }
            if unit.onset == .m {
                mark(0.015, .m)
                mark(0.236, .m)
            } else if let onset = unit.onset {
                mark(0.087, onset)
            } else if index == 0 || units[index - 1].isBreak {
                mark(0.005, .rest, 0)
            }
            if unit.vowels.count == 2 {
                mark(unit.onset == .m ? 0.343 : 0.246, unit.vowels[0], 0.88)
                mark(0.577, nucleus)
            } else {
                mark(unit.onset == .m ? 0.54 : unit.onset != nil ? 0.486 : 0.376, nucleus)
            }
            if unit.coda == .m {
                mark(0.843, .m)
                mark(0.984, .m)
            } else if let coda = unit.coda {
                mark(0.892, coda, 0.93)
            } else if nucleus == .m {
                mark(0.765, .m)
            } else if end {
                mark(0.726, nucleus, 0.84)
            } else if next?.onset != .m {
                mark(0.765, nucleus, next?.onset == nil ? 0.94 : 0.865)
            }
            cursor += length
            lastSound = cursor
            beat += 1
        }
        keys.append((cursor + 25, .zero))
        keys.append((cursor + 110, .zero))
        self.keys = keys
        duration = (cursor + 110) / (1_000 * Self.rate)
        speechEnd = lastSound / (1_000 * Self.rate)
        isQuestion = lastSound > 0 && Self.directQuestion(text)
    }

    /// Only a single, unquoted question can invite a response. Text never
    /// authorizes a success gesture, even if it claims a task was completed.
    private static func directQuestion(_ text: String) -> Bool {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.last == "?" || trimmed.last == "？" else { return false }
        let body = trimmed.dropLast()
        return body.contains { $0.isLetter || $0.isNumber }
            && !body.contains { $0.isNewline || ".!?…。！？“”‘’「」『』\"'`>".contains($0) }
    }

    func sample(at elapsed: Float) -> Key {
        let ms = elapsed * (1_000 * Self.rate) + 18
        var lo = 0, hi = keys.count - 1
        guard ms > keys[lo].ms, ms < keys[hi].ms else { return .zero }
        while hi - lo > 1 {
            let mid = (hi + lo) / 2
            if keys[mid].ms <= ms { lo = mid } else { hi = mid }
        }
        let a = keys[lo], b = keys[hi]
        let t = (ms - a.ms) / (b.ms - a.ms)
        var f = Key(repeating: t)
        if b.key[2] > 0.48 {
            // The lips round just ahead of the vowel unless they are closed.
            f[1] += (1 - a.key[3]) * 0.51 * t * (1 - t)
            f[2] = f[1]
        }
        return a.key + (b.key - a.key) * f * f * (3 - 2 * f)
    }
}

/// The Lab's 자연스럽게 profile. Keep lip corners, teeth and tongue continuous
/// across syllables, except for a complete closure on ㅁ, ㅂ and ㅍ.
struct CharacterMouth {
    private(set) var shape = SIMD4<Float>(0.099, 0, 0, 0)   // half width, gap, round, seal
    private(set) var detail = SIMD4<Float>(0.002, 0.00066, 0, 0) // curve, slant, teeth, tongue
    private(set) var weight: Float = 0
    private(set) var cheek: Float = 0
    private(set) var pulse: Float = 0

    mutating func advance(_ key: CharacterLine.Key?, dt: Float) {
        let k = key ?? .zero
        let stretch = k[1], round = k[2], seal = k[3], stress = k[6]
        let accent = min(1.18, max(0.68, stress + 0.059))
        let aperture = min(1.19, k[0] * CharacterLine.strength * accent) * (1 - seal * 0.79)
        let widen = stretch * CharacterLine.strength * 1.13 - 0.163 * round
        let half = min(0.168, max(0.044, 0.099 * (1 + widen)))
        let curve = (0.002 * (1 - 0.88 * round) + 0.024 * max(0, stretch) - 0.01 * round) * (1 - 0.63 * seal)
        let slant = 0.002 * (1 - 0.54 * round) * (0.33 + 0.83 * aperture)
        let teeth = k[4] * 0.82 * (1 - 0.82 * round)
        let ease = 1 - exp(-dt * (key == nil ? 26 : 49))
        shape += (SIMD4(half, 0.108 * aperture, round, seal) - shape) * ease
        detail += (SIMD4(curve, slant, teeth, k[5] * 0.94) - detail) * ease
        if seal > 0.97 { shape.y = 0 }
        weight += (k[7] - weight) * ease
        cheek += ((0.0098 + max(0, stretch) * 0.23) * k[7] - cheek) * ease
        pulse += (aperture * max(0, stress - 0.71) - pulse) * (1 - exp(-dt * 7))
    }
}
