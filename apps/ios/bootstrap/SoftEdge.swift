import SwiftUI

extension Color {
    init(rgb: UInt32) {
        self.init(red: Double(rgb >> 16 & 255) / 255, green: Double(rgb >> 8 & 255) / 255,
                  blue: Double(rgb & 255) / 255)
    }

    static let ink = Color(red: 0.17, green: 0.15, blue: 0.16)
    static let mutedInk = Color(red: 0.42, green: 0.39, blue: 0.40)
    static let chatSurface = Color(white: 0.89)
}

enum ChatBubbleStyle: String, CaseIterable, Identifiable {
    case graphite, pebble, original

    var id: String { rawValue }

    var title: String {
        switch self {
        case .graphite: "그래파이트"
        case .pebble: "페블"
        case .original: "디폴트"
        }
    }

    func outgoing(contrast: ColorSchemeContrast) -> Color {
        switch self {
        case .graphite: Color(red: 73/255, green: 73/255, blue: 77/255)
        case .pebble:
            contrast == .increased
                ? Color(red: 94/255, green: 86/255, blue: 82/255)
                : Color(red: 155/255, green: 147/255, blue: 143/255)
        case .original: .white
        }
    }

    var incoming: Color {
        switch self {
        case .graphite: Color(red: 245/255, green: 245/255, blue: 246/255)
        case .pebble: Color(red: 247/255, green: 245/255, blue: 243/255)
        case .original: .white
        }
    }

    var outgoingText: Color { self == .original ? .ink : .white }

    var incomingText: Color {
        switch self {
        case .graphite: Color(red: 40/255, green: 39/255, blue: 43/255)
        case .pebble: Color(red: 48/255, green: 45/255, blue: 43/255)
        case .original: .ink
        }
    }
}

/// Resize one texture with the card. Rebuilding the gradient at the target
/// height made the rose edge jump ahead of the keyboard during a transition.
struct SoftEdge: View {
    var pinkGradient = false
    private static let texture: CGImage? = {
        let renderer = ImageRenderer(content: ChatGradient())
        renderer.proposedSize = ProposedViewSize(width: 402, height: 801)
        return renderer.cgImage
    }()

    var body: some View {
        Group {
            if !pinkGradient {
                Color.chatSurface
            } else if let texture = Self.texture {
                Image(decorative: texture, scale: 1).resizable()
            } else {
                ChatGradient()
            }
        }
        .unredacted()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

private struct ChatGradient: View {
    private let rose = Color(red: 0.85, green: 0.70, blue: 0.71)
    private let edgeTint = LinearGradient(colors: [
        Color(red: 0.68, green: 0.53, blue: 0.60).opacity(0.43),
        .clear,
        Color(red: 1, green: 0.82, blue: 0.74).opacity(0.35)
    ], startPoint: .leading, endPoint: .trailing)

    var body: some View {
        LinearGradient(stops: [
            .init(color: .chatSurface, location: 0.48),
            .init(color: Color(red: 0.91, green: 0.89, blue: 0.90), location: 0.65),
            .init(color: Color(red: 0.93, green: 0.91, blue: 0.92), location: 0.71),
            .init(color: Color(red: 0.92, green: 0.86, blue: 0.87), location: 0.80),
            .init(color: Color(red: 0.90, green: 0.78, blue: 0.79), location: 0.90),
            .init(color: rose, location: 1)
        ], startPoint: .top, endPoint: .bottom)
        .overlay {
            edgeTint.mask {
                LinearGradient(colors: [.clear, .white], startPoint: UnitPoint(x: 0.5, y: 0.72),
                               endPoint: .bottom)
            }
        }
    }
}
