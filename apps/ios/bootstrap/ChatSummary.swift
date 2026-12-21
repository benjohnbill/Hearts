import SwiftUI

enum ChatSummaryStyle: String, CaseIterable, Identifiable {
    case focus, day, work, off
    var id: String { rawValue }

    var title: String {
        switch self {
        case .focus: "먼저 할 일"
        case .day: "하루 요약"
        case .work: "맡긴 일"
        case .off: "끄기"
        }
    }

    var symbol: String {
        switch self {
        case .focus: "checkmark.square"
        case .day: "calendar"
        case .work: "chart.pie"
        case .off: "eye.slash"
        }
    }
}

/// Local example shared by the three layouts. It never reads the user's
/// calendar, posts to chat or marks anything in the real world as complete.
struct SampleDay {
    enum Section: String, Identifiable {
        case schedule, tasks, work
        var id: String { rawValue }
        var title: String {
            switch self {
            case .schedule: "12월 21일 월요일"
            case .tasks: "오늘 할 일"
            case .work: "맡긴 일"
            }
        }
        var next: Section {
            switch self {
            case .schedule: .tasks
            case .tasks: .work
            case .work: .schedule
            }
        }
    }

    enum Task: String, CaseIterable {
        case design = "시안 확정"
        case slides = "발표 자료 보내기"
        var deadline: String { self == .design ? "오전 10시 전" : "오후 3시 전" }
    }

    var done: Set<Task> = []
    var remaining: Int { Task.allCases.count - done.count }

    mutating func toggle(_ task: Task) {
        if !done.insert(task).inserted { done.remove(task) }
    }
}

struct ChatSummary: View {
    let style: ChatSummaryStyle
    let bubbleStyle: ChatBubbleStyle
    @Binding var day: SampleDay
    var compact = false
    @State private var details: SampleDay.Section?
    @Environment(\.colorSchemeContrast) private var contrast

    private let muted = Color(white: 0.42)
    private let primary = Color(white: 0.125)

    var body: some View {
        Group {
            if compact && style != .off {
                HStack(spacing: 6) {
                    tag(.schedule, "일정 3개", compact: true)
                    tag(.tasks, "할 일 \(day.remaining)개", compact: true)
                    tag(.work, "맡긴 일 2/3", compact: true)
                }
            } else {
                switch style {
                case .focus: focus
                case .day: overview
                case .work: work
                case .off: EmptyView()
                }
            }
        }
        .foregroundStyle(primary)
        .buttonStyle(.plain)
        .multilineTextAlignment(.center)
        .lineLimit(1)
        .minimumScaleFactor(0.72)
        .font(.system(.title2, weight: .bold))
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .frame(maxWidth: 362)
        .padding(.horizontal, 16)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("summary.\(style.rawValue)")
        .sheet(item: $details) { section in
            SummaryDetails(section: section, day: $day)
        }
    }

    private var focus: some View {
        VStack(spacing: 0) {
            Button { details = .schedule } label: {
                Text("\(Text("19분 뒤").foregroundStyle(muted)) \(Image(systemName: "calendar")) 디자인 리뷰\(Text("가").foregroundStyle(muted))")
                    .frame(minHeight: 38)
            }
            .accessibilityIdentifier("summary.next")
            Button { details = .tasks } label: {
                VStack(spacing: 4) {
                    if day.done.contains(.design) {
                        Text("\(Text("시작돼요.").foregroundStyle(muted)) 시안은 확정됐어요.")
                    } else {
                        Text("\(Text("시작돼요.").foregroundStyle(muted)) 그 전에")
                        Text("\(Image(systemName: "checkmark.square")) 시안을 확정\(Text("해 주세요.").foregroundStyle(muted))")
                    }
                }
            }
            .accessibilityIdentifier("summary.priority")
            HStack(spacing: 8) {
                tag(.work, "맡긴 일 2/3 완료", compact: true)
                tag(.schedule, "오늘 일정 3개", compact: true)
            }
            .padding(.top, 19)
        }
        .font(.system(size: 26, weight: .bold))
        .tracking(-0.85)
    }

    private var overview: some View {
        VStack(spacing: 0) {
            HStack(spacing: 3) {
                Text("오늘은")
                tag(.schedule, "일정 3개")
                Text(day.remaining == 0 ? "가 있고," : "와")
            }
            HStack(spacing: 2) {
                tag(.tasks, "할 일 \(day.remaining == 0 ? 2 : day.remaining)개")
                Text(day.remaining == 0 ? "를 마쳤어요." : "가 있어요.")
            }
            HStack(spacing: 2) {
                Text("맡긴 일은")
                tag(.work, "2개 완료")
                Text(",")
            }
            Text("1개는 진행 중이에요.").frame(minHeight: 40)
            Button { details = .schedule } label: {
                HStack(spacing: 5) {
                    Image(systemName: "clock")
                    Text("오후 4시부터는 비어 있어요.")
                    Image(systemName: "chevron.right").font(.caption.bold())
                }
                .font(.callout.weight(.semibold))
                .foregroundStyle(muted)
                .frame(minHeight: 44)
            }
            .padding(.top, 5)
        }
        .font(.system(size: 26, weight: .bold))
        .tracking(-0.85)
    }

    private var work: some View {
        let base = bubbleStyle.outgoingText
        let secondary = base.opacity(contrast == .increased ? 1 : 0.8)
        return VStack(spacing: 3) {
            Button { details = .work } label: {
                VStack(spacing: 3) {
                    Text("\(Text("맡긴 일").foregroundStyle(secondary)) 3개 중 2개\(Text("를 마쳤어요.").foregroundStyle(secondary))")
                    Text("\(Image(systemName: "doc.text")) 시안 비교표\(Text("를").foregroundStyle(secondary))")
                    Text("만들고 있어요.").foregroundStyle(secondary)
                    ZStack {
                        Circle().stroke(base.opacity(0.2), lineWidth: 1.5)
                        Circle().trim(from: 0, to: 2/3)
                            .stroke(base, style: StrokeStyle(lineWidth: 1.7, lineCap: .round))
                            .rotationEffect(.degrees(-90))
                        Image(systemName: "arrow.right").font(.callout.weight(.semibold))
                    }
                    .frame(width: 32, height: 32)
                    .padding(.top, 9)
                }
                .font(.system(size: 23, weight: .bold))
                .tracking(-0.8)
                .foregroundStyle(base)
                .padding(.horizontal, 10)
                .padding(.vertical, 21)
                .frame(maxWidth: .infinity)
                .background(bubbleStyle.outgoing(contrast: contrast),
                            in: RoundedRectangle(cornerRadius: 31, style: .continuous))
            }
            .accessibilityIdentifier("summary.progress")
            HStack(spacing: 5) {
                Button { details = .schedule } label: {
                    Text("\(Image(systemName: "calendar")) 오전 10시 디자인 리뷰")
                }
                Text("·").foregroundStyle(muted)
                Button { details = .tasks } label: {
                    Text("\(Image(systemName: "checkmark.square")) 시안 확정 \(day.done.contains(.design) ? "완료" : "필요")")
                }
            }
            .font(.callout.weight(.semibold))
            .frame(minHeight: 44)
        }
    }

    private func tag(_ section: SampleDay.Section, _ label: String, compact: Bool = false) -> some View {
        let accent: (symbol: String, ink: Color, tile: Color, surface: Color)
        switch section {
        case .schedule:
            accent = (compact ? "clock" : "calendar", Color(rgb: 0x2159bc), Color(rgb: 0x357af4), Color(rgb: 0xf3f7ff))
        case .tasks:
            accent = ("checkmark.square", Color(rgb: 0xad4517), Color(rgb: 0xf28339), Color(rgb: 0xfff5e9))
        case .work:
            accent = ("chart.pie.fill", Color(rgb: 0x21715b), Color(rgb: 0x30a985), Color(rgb: 0xedf9f3))
        }
        return Button { details = section } label: {
            HStack(spacing: 6) {
                Image(systemName: accent.symbol)
                    .font(.system(size: compact ? 14 : 16, weight: .bold))
                    .foregroundStyle(.white)
                    .frame(width: compact ? 22 : 24, height: compact ? 22 : 24)
                    .background(accent.tile, in: RoundedRectangle(cornerRadius: 6.5))
                Text(label)
                    .font(.system(size: compact ? 16 : 24, weight: .bold))
                    .tracking(compact ? -0.55 : -0.85)
                    .foregroundStyle(accent.ink)
            }
            .padding(.leading, compact ? 9 : 5)
            .padding(.trailing, compact ? 14 : 8)
            .frame(height: compact ? 40 : 35)
            .background(accent.surface, in: RoundedRectangle(cornerRadius: compact ? 20 : 11, style: .circular))
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .accessibilityLabel(label)
        .accessibilityIdentifier("summary.open.\(section.rawValue)")
    }
}

private struct SummaryDetails: View {
    @State var section: SampleDay.Section
    @Binding var day: SampleDay
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var listHeight: CGFloat?
    @State private var footerHeight: CGFloat = 74

    private var detents: Set<PresentationDetent> {
        if typeSize.isAccessibilitySize { return [.large] }
        // Use the expected row count until the first layout pass. iOS adds
        // the bottom safe area to a height detent automatically.
        let initial: CGFloat = section == .tasks ? 181 : 236
        return [.height((listHeight ?? initial) + footerHeight), .large]
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                rows
                    .padding(.horizontal, 22)
                    .padding(.top, 20)
                    .onGeometryChange(for: CGFloat.self) { $0.size.height.rounded(.up) } action: {
                        listHeight = $0
                    }
            }
            .scrollBounceBehavior(.basedOnSize)

            Button { section = section.next } label: {
                Text(section == .work ? "오늘 일정 보기" : section == .tasks ? "맡긴 일 확인하기" : "오늘 할 일 보기")
                    .font(.body.bold())
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .frame(maxWidth: .infinity, minHeight: 48)
                    .foregroundStyle(.white)
                    .background(Color.ink, in: Capsule())
            }
            .accessibilityIdentifier("summary.nextSection")
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 22)
            .padding(.top, 16)
            .padding(.bottom, 10)
            .onGeometryChange(for: CGFloat.self) { $0.size.height.rounded(.up) } action: {
                footerHeight = $0
            }
        }
        .buttonStyle(.plain)
        .foregroundStyle(Color.ink)
        .presentationBackground(Color.white)
        .presentationDetents(detents)
        .presentationDragIndicator(.visible)
    }

    private var rows: some View {
        VStack(spacing: 0) {
            HStack {
                Text(section.title).font(.title2.bold()).accessibilityAddTraits(.isHeader)
                Spacer()
                Button { dismiss() } label: {
                    Image(systemName: "xmark")
                        .font(.subheadline.bold())
                        .frame(width: 34, height: 34)
                        .background(.quaternary, in: Circle())
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .accessibilityLabel("닫기")
                .accessibilityIdentifier("summary.close")
            }
            .padding(.bottom, 6)
            switch section {
            case .schedule:
                row("디자인 리뷰", "10:00 – 10:30", "calendar")
                row("팀 점심", "12:00 – 13:00", "calendar")
                row("개발팀 미팅", "15:00 – 16:00", "calendar")
            case .tasks:
                ForEach(SampleDay.Task.allCases, id: \.self) { task in
                    let done = day.done.contains(task)
                    Button { day.toggle(task) } label: {
                        row(task.rawValue, done ? "완료" : task.deadline,
                            done ? "checkmark.circle.fill" : "circle", done: done)
                    }
                    .accessibilityAddTraits(done ? .isSelected : [])
                    .accessibilityIdentifier(task == .design ? "summary.design" : "summary.slides")
                }
            case .work:
                row("시안 비교표 만들기", "진행 중", "chart.pie.fill")
                row("회의록 요약", "완료", "checkmark.circle.fill")
                row("피드백 분류", "완료", "checkmark.circle.fill")
            }
        }
    }

    private func row(_ title: String, _ status: String, _ symbol: String, done: Bool = false) -> some View {
        VStack(spacing: 0) {
            Divider()
            HStack(spacing: 10) {
                Image(systemName: symbol)
                    .foregroundStyle(symbol.contains("fill") ? Color(rgb: 0x21715b) : .ink)
                Text(title).fontWeight(.semibold).strikethrough(done)
                Spacer(minLength: 2)
                Text(status).font(.subheadline).foregroundStyle(.secondary)
            }
            .frame(minHeight: 55)
            .contentShape(Rectangle())
        }
    }
}

#Preview("오늘의 요약") {
    VStack(spacing: 34) {
        ForEach(ChatSummaryStyle.allCases) { style in
            ChatSummary(style: style, bubbleStyle: .graphite, day: .constant(SampleDay()))
        }
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity)
    .background(Color.chatSurface)
}
