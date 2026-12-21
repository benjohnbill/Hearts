import SwiftUI

struct CharacterLook: Codable, Equatable, Sendable {
    enum Person: Int, Codable, CaseIterable {
        case woman, man
        var name: String { self == .woman ? "여자" : "남자" }
        var cuts: [String] {
            self == .woman ? ["롱 웨이브", "단발 보브", "더블 번", "스트레이트"]
                           : ["가르마 펌", "쉼표 머리", "소프트 컬", "숏 포마드"]
        }
    }

    enum Outfit: String, Codable, CaseIterable {
        case suit, knit
        var name: String { self == .suit ? "정장" : "니트" }
    }

    static let skin: [UInt32] = [0xffeadb, 0xffd6b8, 0xf5c29e, 0xdda579, 0xb67951, 0x83503a]
    static let hair: [UInt32] = [0x262326, 0x49312b, 0x714734, 0xb77749, 0xe1c196, 0xc58481]
    static let suits: [UInt32] = [0x303b50, 0x313035, 0x90796d, 0xdacdc1, 0x637b98, 0xa98286]
    static let knits: [UInt32] = [0x885c40, 0xeee2ce, 0xf9f6f0, 0x849d8c, 0x607f9e, 0xd99393]

    var person = Person.woman
    var outfit = Outfit.suit
    var tone = skin[1]
    var hairColor = hair[2]
    private var suitColor = suits[0]
    private var knitColor = knits[3]
    private var womanCut = 0
    private var manCut = 0

    var cut: Int {
        get { person == .woman ? womanCut : manCut }
        set {
            guard person.cuts.indices.contains(newValue) else { return }
            if person == .woman { womanCut = newValue } else { manCut = newValue }
        }
    }

    var clothColor: UInt32 {
        get { outfit == .suit ? suitColor : knitColor }
        set { if outfit == .suit { suitColor = newValue } else { knitColor = newValue } }
    }

    var hairIndex: Int { person.rawValue * 4 + cut }
    var mask: UInt32 { 1 << (hairIndex * 2 + (outfit == .knit ? 1 : 0)) }

    init() {}

    init(saved: Data) {
        if let value = try? JSONDecoder().decode(Self.self, from: saved),
           Person.woman.cuts.indices.contains(value.womanCut),
           Person.man.cuts.indices.contains(value.manCut), Self.skin.contains(value.tone) {
            self = value
        } else {
            self.init()
        }
    }

    var saved: Data { (try? JSONEncoder().encode(self)) ?? Data() }
}

struct CharacterTools: View {
    @Binding var look: CharacterLook
    @State private var tab = Tab.character
    @Namespace private var underline
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private enum Tab: String, CaseIterable {
        case character, hair, outfit
        var name: String {
            switch self {
            case .character: "캐릭터"
            case .hair: "헤어"
            case .outfit: "의상"
            }
        }
    }

    var body: some View {
        VStack(spacing: 13) {
            HStack(spacing: 0) {
                ForEach(Tab.allCases, id: \.self) { item in
                    let selected = item == tab
                    Button {
                        withAnimation(reduceMotion ? nil : .snappy(duration: 0.23)) { tab = item }
                    } label: {
                        Text(item.name)
                            .font(.callout.bold())
                            .foregroundStyle(.white.opacity(selected ? 1 : 0.53))
                            .frame(height: 44)
                            .overlay(alignment: .bottom) {
                                if selected {
                                    Capsule().frame(height: 2.5)
                                        .matchedGeometryEffect(id: "underline", in: underline)
                                }
                            }
                            .frame(maxWidth: .infinity)
                            .contentShape(Rectangle())
                    }
                    .accessibilityAddTraits(selected ? .isSelected : [])
                    .accessibilityIdentifier("character.tab.\(item.rawValue)")
                }
            }
            VStack(spacing: 13) {
                switch tab {
                case .character:
                    HStack(spacing: 10) {
                        ForEach(CharacterLook.Person.allCases, id: \.self) { type in
                            choice(type.name, artwork: "Hair\(type.rawValue * 4)",
                                   selected: type == look.person, id: "person.\(type.rawValue)") {
                                look.person = type
                            }
                        }
                    }
                    swatches(CharacterLook.skin, names: (1...6).map { "피부 톤 \($0)" }, selection: $look.tone)
                case .hair:
                    HStack(spacing: 10) {
                        ForEach(0..<4) { index in
                            choice(look.person.cuts[index], artwork: "Hair\(look.person.rawValue * 4 + index)",
                                   selected: look.cut == index, id: "hair.\(index)", imageOnly: true) {
                                look.cut = index
                            }
                        }
                    }
                    swatches(CharacterLook.hair, names: ["블랙", "다크 브라운", "체스트넛", "캐러멜", "블론드", "로즈 브라운"],
                             selection: $look.hairColor)
                case .outfit:
                    HStack(spacing: 10) {
                        ForEach(CharacterLook.Outfit.allCases, id: \.self) { outfit in
                            choice(outfit.name, artwork: "Outfit\(look.person.rawValue)\(outfit.rawValue)",
                                   selected: look.outfit == outfit, id: "outfit.\(outfit.rawValue)") {
                                look.outfit = outfit
                            }
                        }
                    }
                    let suit = look.outfit == .suit
                    swatches(suit ? CharacterLook.suits : CharacterLook.knits,
                             names: suit ? ["미드나이트 네이비", "차콜", "토프", "샌드", "슬레이트 블루", "로즈"]
                                         : ["모카", "오트밀", "아이보리", "세이지", "데님 블루", "더스티 로즈"],
                             selection: $look.clothColor)
                }
            }
            .frame(maxHeight: .infinity)
            .transition(.opacity)
        }
        .sensoryFeedback(.selection, trigger: look)
        .dynamicTypeSize(...DynamicTypeSize.xLarge)
        .buttonStyle(.plain)
        .foregroundStyle(.white)
        .padding(.horizontal, 20)
        .frame(maxWidth: 460)
        .environment(\.colorScheme, .dark)
    }

    private func choice(_ name: String, artwork: String, selected: Bool, id: String,
                        imageOnly: Bool = false, action: @escaping () -> Void) -> some View {
        let shape = RoundedRectangle(cornerRadius: 22, style: .continuous)
        let height: CGFloat = 82
        return Button(action: action) {
            HStack(spacing: 6) {
                Image(artwork).resizable().scaledToFit()
                    .frame(maxWidth: height - 6, maxHeight: height - 6)
                if !imageOnly {
                    Text(name).lineLimit(1).minimumScaleFactor(0.75)
                }
            }
            .frame(height: height)
            .font(.subheadline.bold())
            .frame(maxWidth: .infinity)
            .background(Color(white: selected ? 0.22 : 0.115), in: shape)
            .clipShape(shape)
            .overlay(shape.strokeBorder(.white.opacity(selected ? 1 : 0), lineWidth: 2))
            .contentShape(shape)
        }
        .accessibilityLabel(name)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier("character.\(id)")
    }

    private func swatches(_ colors: [UInt32], names: [String], selection: Binding<UInt32>) -> some View {
        HStack(spacing: 0) {
            ForEach(colors.indices, id: \.self) { index in
                let color = colors[index]
                let selected = selection.wrappedValue == color
                Button { selection.wrappedValue = color } label: {
                    Circle().fill(Color(rgb: color))
                        .overlay(Circle().strokeBorder(.white.opacity(0.2), lineWidth: 1))
                        .frame(width: 32, height: 32)
                        .padding(4)
                        .overlay {
                            if selected { Circle().strokeBorder(.white, lineWidth: 2) }
                        }
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .contentShape(Rectangle())
                }
                .accessibilityLabel(names[index])
                .accessibilityIdentifier("character.color.\(index)")
                .accessibilityAddTraits(selected ? .isSelected : [])
            }
        }
    }
}

#Preview("캐릭터 꾸미기") {
    CharacterTools(look: .constant(.init()))
        .frame(height: 214)
        .background(.black)
}
